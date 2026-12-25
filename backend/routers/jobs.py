"""SSE job progress streaming and system LLM status routers."""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.config import BRAVE_SEARCH_API_KEY, TAVILY_API_KEY, is_real_key
from backend.job_manager import job_manager
from backend.llm.router import llm_router

jobs_router = APIRouter(prefix="/api/jobs", tags=["jobs"])
system_router = APIRouter(prefix="/api/system", tags=["system"])


@jobs_router.get("/{job_id}/events")
async def stream_job_events(job_id: str) -> StreamingResponse:
    history, queue = job_manager.subscribe(job_id)

    async def event_gen():
        try:
            for ev in history:
                yield f"data: {ev.model_dump_json()}\n\n"
                if ev.event in ("done", "failed"):
                    return
            while True:
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield f"data: {ev.model_dump_json()}\n\n"
                    if ev.event in ("done", "failed"):
                        return
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            job_manager.unsubscribe(job_id, queue)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


class LlmConfigRequest(BaseModel):
    provider: str
    model: Optional[str] = None


@system_router.get("/llm-status")
async def get_llm_status() -> dict[str, Any]:
    status = await llm_router.check_status()
    status["search_providers"] = {
        "gemini_grounding": bool(llm_router.gemini_key),
        "tavily": is_real_key(TAVILY_API_KEY),
        "brave_search": is_real_key(BRAVE_SEARCH_API_KEY),
    }
    return status


@system_router.put("/llm-config")
async def set_llm_config(req: LlmConfigRequest) -> dict[str, Any]:
    try:
        llm_router.set_config(req.provider, req.model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await get_llm_status()
