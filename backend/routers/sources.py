"""Read-only data sources router (/api/sources)."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.connectors.github_ro import (
    clear_stored_github_token,
    verify_and_connect_github,
)
from backend.connectors.local_ro import discover_local_repos
from backend.db.database import get_conn
from backend.models.common import new_id, utc_now_iso
from backend.models.profile import (
    DEFAULT_IGNORE_GLOBS,
    DataSourcesConfig,
    GitHubSourceConfig,
    LocalDirectoryEntry,
)
from backend.security.path_guard import PathSecurityError, validate_allowlist_root

router = APIRouter(prefix="/api/sources", tags=["sources"])


class ConnectGitHubRequest(BaseModel):
    auth_mode: str = "fine_grained_pat"
    token: Optional[str] = None
    include_private: bool = False
    include_forks: bool = False


class AddLocalDirectoryRequest(BaseModel):
    path: str
    label: Optional[str] = None
    ignore_globs: list[str] = Field(default_factory=lambda: list(DEFAULT_IGNORE_GLOBS))


@router.get("", response_model=DataSourcesConfig)
def get_sources() -> DataSourcesConfig:
    with get_conn() as conn:
        rows = conn.execute("SELECT source_id, source_type, config_json FROM data_sources ORDER BY created_at ASC").fetchall()

    gh = GitHubSourceConfig()
    locals_list: list[LocalDirectoryEntry] = []
    for r in rows:
        if r["source_type"] == "github":
            gh = GitHubSourceConfig.model_validate_json(r["config_json"])
        elif r["source_type"] == "local_directory":
            locals_list.append(LocalDirectoryEntry.model_validate_json(r["config_json"]))
    return DataSourcesConfig(github=gh, local_directories=locals_list)


@router.post("/github/connect", response_model=GitHubSourceConfig)
async def connect_github(req: ConnectGitHubRequest) -> GitHubSourceConfig:
    try:
        cfg = await verify_and_connect_github(
            auth_mode=req.auth_mode,
            token=req.token,
            include_private=req.include_private,
            include_forks=req.include_forks,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute("DELETE FROM data_sources WHERE source_type = 'github'")
        conn.execute(
            """
            INSERT INTO data_sources (source_id, source_type, label, config_json, read_only_enforced, last_verified_at, created_at)
            VALUES (?, 'github', ?, ?, 1, ?, ?)
            """,
            (new_id("src"), f"github.com/{cfg.username}", cfg.model_dump_json(), now, now),
        )
    return cfg


@router.delete("/github")
def disconnect_github() -> dict[str, bool]:
    clear_stored_github_token()
    with get_conn() as conn:
        conn.execute("DELETE FROM data_sources WHERE source_type = 'github'")
    return {"ok": True}


@router.post("/local", response_model=LocalDirectoryEntry)
def add_local_directory(req: AddLocalDirectoryRequest) -> LocalDirectoryEntry:
    try:
        canonical = validate_allowlist_root(req.path)
    except PathSecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with get_conn() as conn:
        existing = conn.execute("SELECT config_json FROM data_sources WHERE source_type = 'local_directory'").fetchall()
        for r in existing:
            item = json.loads(r["config_json"])
            if item.get("canonical_path") == canonical:
                raise HTTPException(status_code=409, detail="This local directory is already registered.")

    discovery_mode, repos = discover_local_repos(canonical, req.ignore_globs)
    from pathlib import Path

    entry = LocalDirectoryEntry(
        id=new_id("src"),
        label=(req.label or "").strip() or Path(canonical).name,
        path=req.path.strip(),
        canonical_path=canonical,
        discovery_mode=discovery_mode,  # type: ignore[arg-type]
        read_only_enforced=True,
        ignore_globs=req.ignore_globs or list(DEFAULT_IGNORE_GLOBS),
        discovered_repo_count=len(repos),
        last_scanned_at=None,
    )
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO data_sources (source_id, source_type, label, config_json, read_only_enforced, last_verified_at, created_at)
            VALUES (?, 'local_directory', ?, ?, 1, ?, ?)
            """,
            (entry.id, entry.label, entry.model_dump_json(), now, now),
        )
    return entry


@router.delete("/local/{source_id}")
def remove_local_directory(source_id: str) -> dict[str, bool]:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM data_sources WHERE source_id = ? AND source_type = 'local_directory'", (source_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Local directory source not found.")
    return {"ok": True}
