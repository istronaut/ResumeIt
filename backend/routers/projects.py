"""Module 2 router — Projects DB / Knowledge Base (/api/projects)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.db.database import get_conn, sync_project_fts
from backend.job_manager import job_manager
from backend.models.common import new_id, utc_now_iso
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


class ManualBulletInput(BaseModel):
    text: str
    domain_tags: list[str] = Field(default_factory=list)


class ManualProjectRequest(BaseModel):
    name: str
    display_locator: Optional[str] = None
    repo_url: Optional[str] = None
    summary: str = ""
    tech_stack: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    bullets: list[ManualBulletInput] = Field(default_factory=list)


def _extract_metrics(text: str) -> list[str]:
    return re.findall(
        r"\b\d+(?:\.\d+)?\s*(?:ms|us|µs|%|x|k|M|req/s|ops/s|spans/sec|fps|node|nodes)\b",
        text,
        re.IGNORECASE,
    )


def _normalize_locator(name: str, display_locator: Optional[str], repo_url: Optional[str]) -> str:
    raw = (display_locator or "").strip()
    if raw:
        return raw.replace("https://", "").replace("http://", "").rstrip("/")
    url = (repo_url or "").strip()
    if url:
        return url.replace("https://", "").replace("http://", "").rstrip("/")
    slug = re.sub(r"[^a-z0-9\-_]+", "-", name.strip().lower()).strip("-") or "project"
    return f"manual/{slug}"


def _normalize_domains(raw: list[str]) -> list[str]:
    out: list[str] = []
    for d in raw:
        mapped = "DevOps" if d.strip().upper() == "CI/CD" else d.strip()
        if mapped and mapped not in out:
            out.append(mapped)
    return out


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
            domain_tags=_normalize_domains(json.loads(b["domain_tags_json"] or "[]")),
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
        domains=_normalize_domains(json.loads(row["domains_json"] or "[]")),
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
            "SELECT COUNT(*) AS c FROM projects WHERE index_status IN ('readme_scanned', 'code_verified', 'manual')"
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


@router.post("", response_model=ProjectIndexRecord, status_code=201)
def create_manual_project(req: ManualProjectRequest) -> ProjectIndexRecord:
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name is required.")

    now = utc_now_iso()
    project_id = new_id("prj")
    tech_stack = [t.strip() for t in req.tech_stack if t.strip()]
    domains = [d.strip() for d in req.domains if d.strip()] or ["Backend"]
    summary = req.summary.strip()
    repo_url = (req.repo_url or "").strip() or None

    base_locator = _normalize_locator(name, req.display_locator, repo_url)
    with get_conn() as conn:
        locator = base_locator
        if conn.execute("SELECT 1 FROM projects WHERE display_locator = ?", (locator,)).fetchone():
            locator = f"{base_locator}-{project_id[-4:].lower()}"

        clean_bullets: list[ProjectBullet] = []
        for b in req.bullets:
            text = b.text.strip()
            if not text:
                continue
            b_doms = [d.strip() for d in b.domain_tags if d.strip()] or domains[:2]
            clean_bullets.append(
                ProjectBullet(
                    bullet_id=new_id("blt"),
                    domain_tags=b_doms,
                    text=text,
                    metrics_mentioned=_extract_metrics(text),
                    tech_keywords=tech_stack[:6],
                    evidence_claim_ids=[],
                    verification_tier="user_entered",
                    pinned=True,
                    updated_at=now,
                )
            )
        if not clean_bullets and summary:
            clean_bullets.append(
                ProjectBullet(
                    bullet_id=new_id("blt"),
                    domain_tags=domains[:2],
                    text=summary.rstrip(".") + ".",
                    metrics_mentioned=_extract_metrics(summary),
                    tech_keywords=tech_stack[:6],
                    evidence_claim_ids=[],
                    verification_tier="user_entered",
                    pinned=True,
                    updated_at=now,
                )
            )
        if not clean_bullets:
            raise HTTPException(status_code=400, detail="Add at least one resume bullet or a project summary.")

        fp_hash = hashlib.sha256(
            json.dumps({"name": name, "locator": locator, "bullets": [b.text for b in clean_bullets]}, sort_keys=True).encode()
        ).hexdigest()
        source = ProjectSource(type="manual", repo_url=repo_url)
        fingerprint = ProjectFingerprint(method="manual_entry", fingerprint_hash=fp_hash, last_checked_at=now)
        stage1 = Stage1Readme(has_readme=False, summary=summary or clean_bullets[0].text, scanned_at=now)

        conn.execute(
            """
            INSERT INTO projects (
              project_id, source_id, name, display_locator, source_type, source_json,
              fingerprint_hash, fingerprint_json, index_status, primary_language,
              domains_json, tech_stack_json, stage1_readme_json, stage2_verification_json, updated_at
            ) VALUES (?, NULL, ?, ?, 'manual', ?, ?, ?, 'manual', ?, ?, ?, ?, NULL, ?)
            """,
            (
                project_id,
                name,
                locator,
                source.model_dump_json(),
                fp_hash,
                fingerprint.model_dump_json(),
                tech_stack[0] if tech_stack else None,
                json.dumps(domains),
                json.dumps(tech_stack),
                stage1.model_dump_json(),
                now,
            ),
        )
        for blt in clean_bullets:
            conn.execute(
                """
                INSERT INTO project_bullets (
                  bullet_id, project_id, text, domain_tags_json, metrics_json,
                  tech_keywords_json, evidence_claim_ids_json, verification_tier, pinned, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, '[]', ?, 1, ?)
                """,
                (
                    blt.bullet_id,
                    project_id,
                    blt.text,
                    json.dumps(blt.domain_tags),
                    json.dumps(blt.metrics_mentioned),
                    json.dumps(blt.tech_keywords),
                    blt.verification_tier,
                    now,
                ),
            )
        sync_project_fts(conn, project_id)

    rec = load_project_record(project_id)
    assert rec is not None
    return rec


@router.put("/{project_id}", response_model=ProjectIndexRecord)
def update_project(project_id: str, req: ManualProjectRequest) -> ProjectIndexRecord:
    """Update any project card (manual, GitHub, or local) while preserving repo fingerprints & evidence."""
    existing = load_project_record(project_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Project not found.")
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name is required.")

    now = utc_now_iso()
    is_manual = existing.source.type == "manual"
    tech_stack = [t.strip() for t in req.tech_stack if t.strip()]
    domains = [d.strip() for d in req.domains if d.strip()] or ["Backend"]
    summary = req.summary.strip()
    repo_url = (req.repo_url or "").strip() or existing.source.repo_url
    locator = _normalize_locator(name, req.display_locator or existing.display_locator, repo_url)

    # Preserve verification metadata for unchanged bullets on scanned repos
    existing_by_text = {b.text.strip(): b for b in existing.stage3_bullets}
    clean_bullets: list[ProjectBullet] = []
    for b in req.bullets:
        text = b.text.strip()
        if not text:
            continue
        b_doms = [d.strip() for d in b.domain_tags if d.strip()] or domains[:2]
        prev = existing_by_text.get(text)
        clean_bullets.append(
            ProjectBullet(
                bullet_id=prev.bullet_id if prev else new_id("blt"),
                domain_tags=b_doms,
                text=text,
                metrics_mentioned=_extract_metrics(text),
                tech_keywords=tech_stack[:6],
                evidence_claim_ids=prev.evidence_claim_ids if prev else [],
                verification_tier=prev.verification_tier if prev else "user_entered",
                pinned=True,
                updated_at=now,
            )
        )
    if not clean_bullets and summary:
        clean_bullets.append(
            ProjectBullet(
                bullet_id=new_id("blt"),
                domain_tags=domains[:2],
                text=summary.rstrip(".") + ".",
                metrics_mentioned=_extract_metrics(summary),
                tech_keywords=tech_stack[:6],
                evidence_claim_ids=[],
                verification_tier="user_entered",
                pinned=True,
                updated_at=now,
            )
        )
    if not clean_bullets:
        raise HTTPException(status_code=400, detail="Add at least one resume bullet or a project summary.")

    if is_manual:
        fp_hash = hashlib.sha256(
            json.dumps({"name": name, "locator": locator, "bullets": [b.text for b in clean_bullets]}, sort_keys=True).encode()
        ).hexdigest()
        fingerprint = existing.fingerprint.model_copy(update={"fingerprint_hash": fp_hash, "last_checked_at": now})
    else:
        fp_hash = existing.fingerprint.fingerprint_hash
        fingerprint = existing.fingerprint

    source = existing.source.model_copy(update={"repo_url": repo_url})
    stage1 = (existing.stage1_readme or Stage1Readme()).model_copy(
        update={"summary": summary or clean_bullets[0].text, "scanned_at": now}
    )

    with get_conn() as conn:
        clash = conn.execute(
            "SELECT project_id FROM projects WHERE display_locator = ? AND project_id != ?",
            (locator, project_id),
        ).fetchone()
        if clash:
            raise HTTPException(status_code=409, detail=f"Locator '{locator}' is already used by another project.")

        conn.execute(
            """
            UPDATE projects
            SET name = ?, display_locator = ?, source_json = ?, fingerprint_hash = ?,
                fingerprint_json = ?, primary_language = ?, domains_json = ?,
                tech_stack_json = ?, stage1_readme_json = ?, updated_at = ?
            WHERE project_id = ?
            """,
            (
                name,
                locator,
                source.model_dump_json(),
                fp_hash,
                fingerprint.model_dump_json(),
                tech_stack[0] if tech_stack else None,
                json.dumps(domains),
                json.dumps(tech_stack),
                stage1.model_dump_json(),
                now,
                project_id,
            ),
        )
        conn.execute("DELETE FROM project_bullets WHERE project_id = ?", (project_id,))
        for blt in clean_bullets:
            conn.execute(
                """
                INSERT INTO project_bullets (
                  bullet_id, project_id, text, domain_tags_json, metrics_json,
                  tech_keywords_json, evidence_claim_ids_json, verification_tier, pinned, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    blt.bullet_id,
                    project_id,
                    blt.text,
                    json.dumps(blt.domain_tags),
                    json.dumps(blt.metrics_mentioned),
                    json.dumps(blt.tech_keywords),
                    json.dumps(blt.evidence_claim_ids),
                    blt.verification_tier,
                    now,
                ),
            )
        sync_project_fts(conn, project_id)

    rec = load_project_record(project_id)
    assert rec is not None
    return rec


@router.delete("/{project_id}")
def delete_project(project_id: str) -> dict[str, bool]:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM projects WHERE project_id = ?", (project_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Project not found.")
        conn.execute("DELETE FROM projects_fts WHERE project_id = ?", (project_id,))
    return {"ok": True}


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
        async def _inner(stage: str, pct: int, detail: str):
            await progress_cb(stage, pct, detail=detail)

        rec = await deep_verify_single_project(project_id, on_progress=_inner)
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
