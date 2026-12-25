"""Pluggable SearchProvider hierarchy (Gemini Grounding -> Tavily -> Brave -> offline)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

import httpx

from backend.config import BRAVE_SEARCH_API_KEY, TAVILY_API_KEY, is_real_key
from backend.llm.router import llm_router

logger = logging.getLogger("resumeit.search")


@dataclass
class SearchHit:
    url: str
    title: str
    snippet: str = ""
    provider: str = ""


@dataclass
class SearchOutcome:
    provider_used: str
    hits: list[SearchHit] = field(default_factory=list)
    notes: Optional[str] = None


async def _search_gemini_grounding(queries: list[str]) -> Optional[SearchOutcome]:
    if not llm_router.gemini_key:
        return None
    joined = "\n".join(f"- {q}" for q in queries[:4])
    prompt = (
        "Search the public web for authoritative engineering blogs, official documentation, "
        "and hiring/careers guides matching these queries. Summarize strictly factual excerpts with URLs:\n"
        f"{joined}"
    )
    try:
        res = await llm_router.generate_text(
            prompt,
            system_prompt="Return concise, factual search findings strictly grounded in retrieved web pages.",
            enable_google_search=True,
            temperature=0.0,
        )
        metadata = res.get("grounding_metadata") or {}
        chunks = metadata.get("groundingChunks") or []
        hits: list[SearchHit] = []
        seen: set[str] = set()
        for ch in chunks:
            web = ch.get("web") or {}
            uri = web.get("uri", "").strip()
            title = web.get("title", "").strip()
            if uri and uri not in seen:
                seen.add(uri)
                hits.append(SearchHit(url=uri, title=title or uri, snippet="", provider="gemini_google_search_grounding"))
        if hits:
            return SearchOutcome(provider_used="gemini_google_search_grounding", hits=hits)
    except Exception as exc:
        logger.warning("Gemini Search Grounding unavailable: %s", exc)
    return None


async def _search_tavily(queries: list[str], api_key: str) -> Optional[SearchOutcome]:
    hits: list[SearchHit] = []
    seen: set[str] = set()
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            for q in queries[:4]:
                resp = await client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": api_key,
                        "query": q,
                        "search_depth": "basic",
                        "max_results": 4,
                        "include_raw_content": False,
                    },
                )
                if resp.status_code != 200:
                    continue
                for r in resp.json().get("results", []):
                    url = r.get("url", "").strip()
                    if url and url not in seen:
                        seen.add(url)
                        hits.append(
                            SearchHit(
                                url=url,
                                title=r.get("title", url),
                                snippet=r.get("content", ""),
                                provider="tavily",
                            )
                        )
        if hits:
            return SearchOutcome(provider_used="tavily", hits=hits)
    except Exception as exc:
        logger.warning("Tavily search failed: %s", exc)
    return None


async def _search_brave(queries: list[str], api_key: str) -> Optional[SearchOutcome]:
    hits: list[SearchHit] = []
    seen: set[str] = set()
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            for q in queries[:4]:
                resp = await client.get(
                    "https://api.search.brave.com/res/v1/web/search",
                    params={"q": q, "count": 4},
                    headers={"X-Subscription-Token": api_key, "Accept": "application/json"},
                )
                if resp.status_code != 200:
                    continue
                for r in (resp.json().get("web") or {}).get("results", []):
                    url = r.get("url", "").strip()
                    if url and url not in seen:
                        seen.add(url)
                        hits.append(
                            SearchHit(
                                url=url,
                                title=r.get("title", url),
                                snippet=r.get("description", ""),
                                provider="brave_search",
                            )
                        )
        if hits:
            return SearchOutcome(provider_used="brave_search", hits=hits)
    except Exception as exc:
        logger.warning("Brave search failed: %s", exc)
    return None


async def run_tiered_web_search(queries: list[str]) -> SearchOutcome:
    """Execute tiered web search, degrading cleanly to offline mode without fabricating."""
    if llm_router.gemini_key:
        outcome = await _search_gemini_grounding(queries)
        if outcome and outcome.hits:
            return outcome

    if is_real_key(TAVILY_API_KEY):
        outcome = await _search_tavily(queries, TAVILY_API_KEY)
        if outcome and outcome.hits:
            return outcome

    if is_real_key(BRAVE_SEARCH_API_KEY):
        outcome = await _search_brave(queries, BRAVE_SEARCH_API_KEY)
        if outcome and outcome.hits:
            return outcome

    return SearchOutcome(
        provider_used="none",
        hits=[],
        notes=(
            "No live web search provider configured or reachable (set GEMINI_API_KEY, "
            "TAVILY_API_KEY, or BRAVE_SEARCH_API_KEY). Company preferences were NOT fabricated; "
            "requirements.md relies strictly on the parsed JD."
        ),
    )
