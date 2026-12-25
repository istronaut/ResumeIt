"""Module 2 router — Projects DB / Knowledge Base (/api/projects)."""

from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.db.database import get_conn, sync_project_fts
from backend.job_manager import job_manager
from backend.models.common import utc_now_iso
from backend.models.projects import (
    ClaimLedgerEntry,
    CodeEvidenceRef,
    ProjectBullet,
    ProjectFingerprint,
    ProjectIndexRecord,
    ProjectSource,
    Stage1Readme,
    Stage2Verification,
)
from backend.modules.m2_project_index.pipeline import deep_verify_single_project, scan_all_sources

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ScanRequest(BaseModel):
    force_full: bool = False
    deep_verify: bool = True


class UpdateBulletRequest(BaseModel):
    text: Optional[str] = None
    domain_tags: Optional[list[str]] = None
    pinned: Optional[bool] = None


def load_project_record(project_id: str) -> Optional[ProjectIndexRecord]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM projects WHERE project_id = ?", (project_id,)).fetchone()
        if not row:
            return None
        b_rows = conn.execute("SELECT * FROM project_bullets WHERE project_id = ? ORDER BY pinned DESC, updated_at ASC", (project_id,)).fetchall()
        c_rows = conn.execute("SELECT * FROM project_claims WHERE project_id = ?", (project_id,)).fetchall()

    bullets = [
        ProjectBullet(
            bullet_id=b["bullet_id"],
            domain_tags=json.loads(b["domain_tags_json"] or "[]"),
            text=b["text"],
            metrics_mentioned=json.loads(b["metrics_json"] or "[]"),
            tech_keywords=json.loads(b["tech_keywords_json"] or "[]"),
            evidence_claim_ids=json.loads(b["evidence_claim_ids_json"] or "[]"),
            verification_tier=b["verification_tier"],
            pinned=bool(b["pinned"]),
            updated_at=b["updated_at"],
        )
        for b in b_rows
    ]
    stage2 = Stage2Verification.model_validate_json(row["stage2_verification_json"]) if row["stage2_verification_json"] else None
    if stage2 and c_rows:
        stage2.claims_ledger = [
            ClaimLedgerEntry(
                claim_id=c["claim_id"],
                claim_text=c["claim_text"],
                claim_kind=c["claim_kind"],
                origin=c["origin"],
                status=c["status"],
                evidence=[CodeEvidenceRef.model_validate(e) for e in json.loads(c["evidence_json"] or "[]")],
                notes=c["notes"] or "",
            )
            for c in c_rows
        ]
    return ProjectIndexRecord(
        project_id=row["project_id"],
        source_id=row["source_id"],
        name=row["name"],
        display_locator=row["display_locator"],
        source=ProjectSource.model_validate_json(row["source_json"]),
        fingerprint=ProjectFingerprint.model_validate_json(row["fingerprint_json"]),
        index_status=row["index_status"],
        primary_language=row["primary_language"],
        tech_stack=json.loads(row["tech_stack_json"] or "[]"),
        domains=json.loads(row["domains_json"] or "[]"),
        stage1_readme=Stage1Readme.model_validate_json(row["stage1_readme_json"]) if row["stage1_readme_json"] else None,
        stage2_verification=stage2,
        stage3_bullets=bullets,
        updated_at=row["updated_at"],
    )


def load_all_project_records() -> list[ProjectIndexRecord]:
    with get_conn() as conn:
        ids = [r["project_id"] for r in conn.execute("SELECT project_id FROM projects ORDER BY updated_at DESC").fetchall()]
    out = []
    for pid in ids:
        rec = load_project_record(pid)
        if rec:
            out.append(rec)
    return out


@router.get("")
def list_projects(q: str = "", domain: str = "All") -> dict[str, Any]:
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) AS c FROM projects").fetchone()["c"]
        indexed = conn.execute(
            "SELECT COUNT(*) AS c FROM projects WHERE index_status IN ('readme_scanned', 'code_verified')"
        ).fetchone()["c"]

        if q.strip():
            safe_q = q.strip().replace('"', "")
            try:
                matched = conn.execute(
                    "SELECT project_id FROM projects_fts WHERE projects_fts MATCH ?",
                    (f"{safe_q}*",),
                ).fetchall()
                pids = [r["project_id"] for r in matched]
            except Exception:
                matched = conn.execute(
                    "SELECT project_id FROM projects WHERE name LIKE ? OR display_locator LIKE ?",
                    (f"%{safe_q}%", f"%{safe_q}%"),
                ).fetchall()
                pids = [r["project_id"] for r in matched]
        else:
            pids = [r["project_id"] for r in conn.execute("SELECT project_id FROM projects ORDER BY updated_at DESC").fetchall()]

    items: list[dict[str, Any]] = []
    for pid in pids:
        rec = load_project_record(pid)
        if not rec:
            continue
        if domain and domain != "All":
            all_doms = {d.lower() for d in rec.domains}
            for b in rec.stage3_bullets:
                all_doms |= {d.lower() for d in b.domain_tags}
            if domain.lower() not in all_doms:
                continue
        items.append(rec.model_dump())

    return {"counts": {"indexed": indexed, "total": total}, "items": items}


@router.post("/scan", status_code=202)
async def scan_projects_endpoint(req: ScanRequest) -> dict[str, str]:
    job_id = job_manager.create_job("project_scan", "Scanning read-only sources for changes")

    async def _run(progress_cb):
        async def _inner_progress(stage: str, pct: int, item: str, detail: str):
            await progress_cb(stage, pct, detail=detail, current_item=item)

        stats = await scan_all_sources(
            force_full=req.force_full,
            deep_verify=req.deep_verify,
            on_progress=_inner_progress,
        )
        return {"entity": "project_scan", **stats}

    job_manager.spawn(job_id, "project_scan", _run)
    return {"job_id": job_id}


@router.get("/{project_id}", response_model=ProjectIndexRecord)
def get_project(project_id: str) -> ProjectIndexRecord:
    rec = load_project_record(project_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Project not found.")
    return rec


@router.post("/{project_id}/verify", status_code=202)
async def verify_project_endpoint(project_id: str) -> dict[str, str]:
    job_id = job_manager.create_job("project_verify", f"Deep code verifying {project_id}")

    async def _run(progress_cb):
        await progress_cb("stage2_code_verify", 35, detail="Running read-only AST & claim verification")
        rec = await deep_verify_single_project(project_id)
        return {"entity": "project", "id": rec.project_id}

    job_manager.spawn(job_id, "project_verify", _run)
    return {"job_id": job_id}


@router.patch("/{project_id}/bullets/{bullet_id}")
def update_bullet(project_id: str, bullet_id: str, req: UpdateBulletRequest) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM project_bullets WHERE project_id = ? AND bullet_id = ?",
            (project_id, bullet_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Bullet not found.")
        new_text = req.text.strip() if req.text is not None else row["text"]
        new_doms = json.dumps(req.domain_tags) if req.domain_tags is not None else row["domain_tags_json"]
        new_pinned = (1 if req.pinned else 0) if req.pinned is not None else row["pinned"]
        conn.execute(
            "UPDATE project_bullets SET text = ?, domain_tags_json = ?, pinned = ?, updated_at = ? WHERE bullet_id = ?",
            (new_text, new_doms, new_pinned, utc_now_iso(), bullet_id),
        )
        sync_project_fts(conn, project_id)
    return {"ok": True, "bullet_id": bullet_id}
