"""Unified multi-provider LLMRouter (Gemini -> NVIDIA NIM -> Ollama) with structured JSON repair."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from backend.config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    NVIDIA_API_KEY,
    NVIDIA_BASE_URL,
    NVIDIA_MODEL,
    OLLAMA_HOST,
    OLLAMA_MODEL,
    is_real_key,
)

logger = logging.getLogger("resumeit.llm")
T = TypeVar("T", bound=BaseModel)


class LLMUnavailableError(RuntimeError):
    """Raised when no LLM provider is configured or reachable."""


def clean_and_parse_json(text: str) -> Any:
    """Strip markdown code fences and extract a JSON object or array."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    cleaned = cleaned.strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", cleaned)
        if match:
            return json.loads(match.group(1))
        raise


class LLMRouter:
    """Routes text and structured JSON generation across Gemini, NVIDIA NIM, and Ollama."""

    def __init__(self) -> None:
        self.gemini_key = GEMINI_API_KEY if is_real_key(GEMINI_API_KEY) else ""
        self.gemini_model = GEMINI_MODEL
        self.nvidia_key = NVIDIA_API_KEY if is_real_key(NVIDIA_API_KEY) else ""
        self.nvidia_model = NVIDIA_MODEL
        self.nvidia_base_url = NVIDIA_BASE_URL
        self.ollama_host = OLLAMA_HOST
        self.ollama_model = OLLAMA_MODEL
        self.active_provider: str = "auto"  # auto | gemini | nvidia_nim | ollama
        self.active_model: Optional[str] = None
        self._semaphore = asyncio.Semaphore(2)

    async def check_status(self) -> dict[str, Any]:
        ollama_models: list[str] = []
        ollama_ok = False
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                res = await client.get(f"{self.ollama_host}/api/tags")
                if res.status_code == 200:
                    ollama_ok = True
                    ollama_models = [m.get("name", "") for m in res.json().get("models", []) if m.get("name")]
        except Exception:
            pass

        resolved = self._resolve_provider(ollama_ok=ollama_ok)
        return {
            "gemini": bool(self.gemini_key),
            "gemini_model": self.gemini_model,
            "nvidia_nim": bool(self.nvidia_key),
            "nvidia_model": self.nvidia_model,
            "ollama": ollama_ok,
            "ollama_host": self.ollama_host,
            "ollama_models": ollama_models,
            "active_provider": self.active_provider,
            "active_model": self.active_model,
            "resolved_provider": resolved,
        }

    def set_config(self, provider: str, model: Optional[str] = None) -> None:
        if provider not in ("auto", "gemini", "nvidia_nim", "ollama"):
            raise ValueError(f"Unsupported provider: {provider}")
        self.active_provider = provider
        self.active_model = model.strip() if model else None

    def _resolve_provider(self, ollama_ok: Optional[bool] = None) -> Optional[str]:
        if self.active_provider == "gemini" and self.gemini_key:
            return "gemini"
        if self.active_provider == "nvidia_nim" and self.nvidia_key:
            return "nvidia_nim"
        if self.active_provider == "ollama":
            return "ollama"
        if self.active_provider == "auto":
            if self.gemini_key:
                return "gemini"
            if self.nvidia_key:
                return "nvidia_nim"
            if ollama_ok:
                return "ollama"
        return None

    async def has_any_provider(self) -> bool:
        status = await self.check_status()
        return status["resolved_provider"] is not None

    async def _get_ollama_model(self) -> str:
        if self.active_provider == "ollama" and self.active_model:
            return self.active_model
        if self.ollama_model:
            return self.ollama_model
        async with httpx.AsyncClient(timeout=3.0) as client:
            res = await client.get(f"{self.ollama_host}/api/tags")
            res.raise_for_status()
            models = [m.get("name", "") for m in res.json().get("models", []) if m.get("name")]
            if not models:
                raise LLMUnavailableError("Ollama is running but no models are installed.")
            return models[0]

    async def _call_gemini(
        self,
        prompt: str,
        system_prompt: str,
        json_mode: bool = False,
        enable_google_search: bool = False,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        model = self.active_model if (self.active_provider == "gemini" and self.active_model) else self.gemini_model
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature},
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if json_mode and not enable_google_search:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        if enable_google_search:
            payload["tools"] = [{"google_search": {}}]

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, params={"key": self.gemini_key}, json=payload)
            resp.raise_for_status()
            data = resp.json()

        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini returned empty candidates.")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts)
        grounding = candidates[0].get("groundingMetadata") or {}
        return {"text": text, "grounding_metadata": grounding, "provider": "gemini", "model": model}

    async def _call_nvidia_nim(self, prompt: str, system_prompt: str, temperature: float = 0.2) -> dict[str, Any]:
        model = self.active_model if (self.active_provider == "nvidia_nim" and self.active_model) else self.nvidia_model
        url = f"{self.nvidia_base_url}/chat/completions"
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {self.nvidia_key}"},
                json={"model": model, "messages": messages, "temperature": temperature, "max_tokens": 4096},
            )
            resp.raise_for_status()
            data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return {"text": text, "grounding_metadata": {}, "provider": "nvidia_nim", "model": model}

    async def _call_ollama(self, prompt: str, system_prompt: str, json_mode: bool = False, temperature: float = 0.2) -> dict[str, Any]:
        model = await self._get_ollama_model()
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if json_mode:
            body["format"] = "json"
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(f"{self.ollama_host}/api/chat", json=body)
            resp.raise_for_status()
            data = resp.json()
        text = (data.get("message") or {}).get("content", "")
        return {"text": text, "grounding_metadata": {}, "provider": "ollama", "model": model}

    async def generate_text(
        self,
        prompt: str,
        system_prompt: str = "",
        json_mode: bool = False,
        enable_google_search: bool = False,
        temperature: float = 0.2,
    ) -> dict[str, Any]:
        """Generate text with automatic retry/backoff and provider fallback."""
        async with self._semaphore:
            providers_to_try: list[str] = []
            if self.active_provider != "auto":
                providers_to_try = [self.active_provider]
            else:
                if self.gemini_key:
                    providers_to_try.append("gemini")
                if self.nvidia_key:
                    providers_to_try.append("nvidia_nim")
                providers_to_try.append("ollama")

            last_err: Optional[Exception] = None
            for provider in providers_to_try:
                for attempt in range(2):
                    try:
                        if provider == "gemini" and self.gemini_key:
                            return await self._call_gemini(
                                prompt, system_prompt, json_mode=json_mode,
                                enable_google_search=enable_google_search, temperature=temperature,
                            )
                        if provider == "nvidia_nim" and self.nvidia_key:
                            return await self._call_nvidia_nim(prompt, system_prompt, temperature=temperature)
                        if provider == "ollama":
                            return await self._call_ollama(prompt, system_prompt, json_mode=json_mode, temperature=temperature)
                    except httpx.HTTPStatusError as exc:
                        last_err = exc
                        if exc.response.status_code in (429, 500, 502, 503) and attempt == 0:
                            await asyncio.sleep(1.2)
                            continue
                        break
                    except Exception as exc:
                        last_err = exc
                        break

            raise LLMUnavailableError(f"No reachable LLM provider succeeded. Last error: {last_err}")

    async def generate_structured(
        self,
        prompt: str,
        system_prompt: str,
        schema_cls: Type[T],
        max_retries: int = 2,
        temperature: float = 0.1,
    ) -> T:
        """Generate and validate output strictly against a Pydantic model with bounded repair."""
        schema_json = json.dumps(schema_cls.model_json_schema(), indent=2)
        full_system = (
            f"{system_prompt}\n\n"
            "Respond with ONLY valid JSON matching this JSON Schema (no prose, no markdown fences):\n"
            f"{schema_json}"
        )
        current_prompt = prompt
        last_error: Optional[str] = None

        for attempt in range(max_retries + 1):
            res = await self.generate_text(
                current_prompt,
                system_prompt=full_system,
                json_mode=True,
                temperature=temperature,
            )
            raw_text = res["text"]
            try:
                parsed = clean_and_parse_json(raw_text)
                return schema_cls.model_validate(parsed)
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_error = str(exc)
                logger.warning("Structured output validation failed (attempt %d): %s", attempt + 1, last_error[:300])
                current_prompt = (
                    f"{prompt}\n\n"
                    f"PREVIOUS OUTPUT FAILED VALIDATION:\n{last_error[:1200]}\n\n"
                    "Fix every validation error and return ONLY valid JSON matching the schema."
                )

        raise RuntimeError(f"LLM failed to produce valid {schema_cls.__name__} JSON: {last_error}")


llm_router = LLMRouter()
