"""Common helpers, ID generation, error envelopes, and SSE event models."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field
from ulid import ULID

SCHEMA_VERSION = "1.0"


def new_id(prefix: str) -> str:
    """Generate a prefixed sortable ULID identifier."""
    return f"{prefix}_{ULID()}"


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ErrorDetail(BaseModel):
    code: str
    message: str
    field: Optional[str] = None
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str = Field(default_factory=lambda: new_id("req"))


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


class JobProgressEvent(BaseModel):
    event: Literal["started", "progress", "warning", "done", "failed"]
    job_id: str
    job_type: str
    stage: Optional[str] = None
    progress_pct: int = Field(default=0, ge=0, le=100)
    current_item: Optional[str] = None
    detail: Optional[str] = None
    result_ref: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    timestamp: str = Field(default_factory=utc_now_iso)
