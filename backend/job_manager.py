"""In-process async background job runner with SSE subscriber queues."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable, Optional

from backend.db.database import get_conn
from backend.models.common import JobProgressEvent, new_id, utc_now_iso


class JobManager:
    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue[JobProgressEvent]]] = {}
        self._history: dict[str, list[JobProgressEvent]] = {}

    def create_job(self, job_type: str, detail: str = "Queued") -> str:
        job_id = new_id("job")
        now = utc_now_iso()
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO background_jobs (job_id, job_type, status, stage, progress_pct, detail, created_at, updated_at)
                VALUES (?, ?, 'queued', 'queued', 0, ?, ?, ?)
                """,
                (job_id, job_type, detail, now, now),
            )
        self._history[job_id] = []
        return job_id

    async def emit(self, event: JobProgressEvent) -> None:
        self._history.setdefault(event.job_id, []).append(event)
        db_status = "done" if event.event == "done" else ("failed" if event.event == "failed" else "running")
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE background_jobs
                SET status = ?, stage = ?, progress_pct = ?, detail = ?,
                    result_ref_json = ?, error_json = ?, updated_at = ?
                WHERE job_id = ?
                """,
                (
                    db_status,
                    event.stage,
                    event.progress_pct,
                    event.detail,
                    json.dumps(event.result_ref) if event.result_ref else None,
                    json.dumps({"message": event.error}) if event.error else None,
                    utc_now_iso(),
                    event.job_id,
                ),
            )
        for q in list(self._subscribers.get(event.job_id, [])):
            await q.put(event)

    def spawn(
        self,
        job_id: str,
        job_type: str,
        coro_fn: Callable[[Callable[..., Awaitable[None]]], Awaitable[dict[str, Any] | None]],
    ) -> None:
        async def _progress(
            stage: str,
            progress_pct: int,
            detail: str = "",
            current_item: Optional[str] = None,
        ) -> None:
            await self.emit(
                JobProgressEvent(
                    event="progress",
                    job_id=job_id,
                    job_type=job_type,
                    stage=stage,
                    progress_pct=max(0, min(100, progress_pct)),
                    current_item=current_item,
                    detail=detail,
                )
            )

        async def _runner() -> None:
            await self.emit(
                JobProgressEvent(
                    event="started",
                    job_id=job_id,
                    job_type=job_type,
                    stage="started",
                    progress_pct=2,
                    detail="Job started",
                )
            )
            try:
                result_ref = await coro_fn(_progress)
                await self.emit(
                    JobProgressEvent(
                        event="done",
                        job_id=job_id,
                        job_type=job_type,
                        stage="done",
                        progress_pct=100,
                        detail="Completed",
                        result_ref=result_ref,
                    )
                )
            except Exception as exc:
                await self.emit(
                    JobProgressEvent(
                        event="failed",
                        job_id=job_id,
                        job_type=job_type,
                        stage="failed",
                        progress_pct=100,
                        detail=str(exc),
                        error=str(exc),
                    )
                )

        asyncio.create_task(_runner())

    def subscribe(self, job_id: str) -> tuple[list[JobProgressEvent], asyncio.Queue[JobProgressEvent]]:
        q: asyncio.Queue[JobProgressEvent] = asyncio.Queue()
        self._subscribers.setdefault(job_id, []).append(q)
        return list(self._history.get(job_id, [])), q

    def unsubscribe(self, job_id: str, q: asyncio.Queue[JobProgressEvent]) -> None:
        subs = self._subscribers.get(job_id)
        if subs and q in subs:
            subs.remove(q)


job_manager = JobManager()
