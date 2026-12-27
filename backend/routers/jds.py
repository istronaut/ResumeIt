"""Module 1 router — JD parsing, grounded company research, and requirements.md (/api/jds)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.config import UPLOADS_DIR
from backend.db.database import get_conn
from backend.job_manager import job_manager
from backend.models.common import utc_now_iso
from backend.models.jd_research import CompanyResearchDossier, ParsedJD, RequirementsSpec
from backend.modules.m1_jd_research.parser import parse_jd
from backend.modules.m1_jd_research.requirements_compiler import (
    compile_requirements,
    parse_edited_markdown,
)
from backend.modules.m1_jd_research.researcher import run_company_research

router = APIRouter(prefix="/api/jds", tags=["jds"])


class ParseJDRequest(BaseModel):
    raw_text: str = ""
    source_url: Optional[str] = None


class ResearchRequest(BaseModel):
    force_refresh: bool = False


class GenerateReqRequest(BaseModel):
    use_cached_research: bool = True


class UpdateRequirementsRequest(BaseModel):
    rendered_markdown: str


def _save_jd_session(parsed: ParsedJD, req_spec: Optional[RequirementsSpec] = None) -> None:
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO jd_sessions (
              jd_id, input_mode, source_url, source_filename, company_name, role_title,
              raw_text, raw_text_hash, parsed_jd_json, requirements_spec_json, requirements_md,
              user_edited_requirements, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                parsed.jd_id,
                parsed.input_mode,
                parsed.source_url,
                parsed.source_filename,
                parsed.company_name,
                parsed.role_title,
                parsed.raw_text,
                parsed.raw_text_hash,
                parsed.model_dump_json(),
                req_spec.model_dump_json() if req_spec else None,
                req_spec.rendered_markdown if req_spec else None,
                now,
                now,
            ),
        )


def _lookup_cached_research(company_key: str, role_family: str) -> Optional[CompanyResearchDossier]:
    if not company_key:
        return None
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT dossier_json, expires_at FROM company_research_cache
            WHERE company_key = ? AND role_family = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (company_key, role_family),
        ).fetchone()
    if row and row["expires_at"] > now_iso:
        return CompanyResearchDossier.model_validate_json(row["dossier_json"])
    return None


@router.get("")
def list_jds(limit: int = 20) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT jd_id, company_name, role_title, source_url, source_filename,
                   requirements_md IS NOT NULL AS has_requirements, updated_at
            FROM jd_sessions ORDER BY updated_at DESC LIMIT ?
            """,
            (min(limit, 100),),
        ).fetchall()
    return [dict(r) for r in rows]


@router.post("/parse", response_model=dict[str, Any])
async def parse_jd_endpoint(req: ParseJDRequest) -> dict[str, Any]:
    parsed = await parse_jd(raw_text=req.raw_text, source_url=req.source_url)
    # Compile an initial JD-only requirements.md immediately so UX stays responsive
    initial_req = compile_requirements(parsed, dossier=None) if parsed.raw_text else None
    _save_jd_session(parsed, initial_req)
    return {
        "parsed_jd": parsed.model_dump(),
        "research_dossier": None,
        "requirements_spec": initial_req.model_dump() if initial_req else None,
    }


@router.post("/upload-pdf", response_model=dict[str, Any])
async def upload_jd_pdf(file: UploadFile = File(...)) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="JD PDF exceeds 10 MB limit.")
    parsed = await parse_jd(pdf_bytes=data, source_filename=file.filename)
    initial_req = compile_requirements(parsed, dossier=None) if parsed.raw_text else None
    _save_jd_session(parsed, initial_req)
    return {
        "parsed_jd": parsed.model_dump(),
        "research_dossier": None,
        "requirements_spec": initial_req.model_dump() if initial_req else None,
    }


@router.get("/{jd_id}/pdf")
def get_jd_pdf(jd_id: str) -> FileResponse:
    pdf_path = UPLOADS_DIR / f"{jd_id}.pdf"
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="No uploaded PDF found for this JD session.")
    return FileResponse(str(pdf_path), media_type="application/pdf")


@router.get("/{jd_id}")
def get_jd_session(jd_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM jd_sessions WHERE jd_id = ?", (jd_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="JD session not found.")
        dossier_json = None
        if row["research_id"]:
            rrow = conn.execute(
                "SELECT dossier_json FROM company_research_cache WHERE research_id = ?",
                (row["research_id"],),
            ).fetchone()
            if rrow:
                dossier_json = rrow["dossier_json"]
    return {
        "parsed_jd": ParsedJD.model_validate_json(row["parsed_jd_json"]).model_dump(),
        "research_dossier": CompanyResearchDossier.model_validate_json(dossier_json).model_dump() if dossier_json else None,
        "requirements_spec": RequirementsSpec.model_validate_json(row["requirements_spec_json"]).model_dump()
        if row["requirements_spec_json"]
        else None,
    }


@router.post("/{jd_id}/research", status_code=202)
async def run_research_endpoint(jd_id: str, req: ResearchRequest) -> dict[str, str]:
    with get_conn() as conn:
        row = conn.execute("SELECT parsed_jd_json FROM jd_sessions WHERE jd_id = ?", (jd_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="JD session not found.")
    parsed = ParsedJD.model_validate_json(row["parsed_jd_json"])
    job_id = job_manager.create_job("jd_research", f"Researching {parsed.company_name or 'company'}")

    async def _run(progress_cb):
        company_key = (parsed.company_domain or parsed.company_name or "").lower().strip()
        role_family = (parsed.target_domains[0] if parsed.target_domains else "engineering").lower()
        dossier = None if req.force_refresh else _lookup_cached_research(company_key, role_family)
        if not dossier:
            dossier = await run_company_research(parsed, on_progress=progress_cb)
            with get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO company_research_cache
                    (research_id, company_key, role_family, grounding_status, dossier_json, expires_at, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        dossier.research_id,
                        company_key or "unknown",
                        role_family,
                        dossier.grounding_status,
                        dossier.model_dump_json(),
                        dossier.cache_expires_at,
                        utc_now_iso(),
                    ),
                )
        req_spec = compile_requirements(parsed, dossier)
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE jd_sessions
                SET research_id = ?, requirements_spec_json = ?, requirements_md = ?,
                    user_edited_requirements = 0, updated_at = ?
                WHERE jd_id = ?
                """,
                (dossier.research_id, req_spec.model_dump_json(), req_spec.rendered_markdown, utc_now_iso(), jd_id),
            )
        return {"entity": "jd_session", "id": jd_id, "grounding_status": dossier.grounding_status}

    job_manager.spawn(job_id, "jd_research", _run)
    return {"job_id": job_id}


@router.post("/{jd_id}/requirements/generate")
async def generate_requirements_endpoint(jd_id: str, req: GenerateReqRequest) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM jd_sessions WHERE jd_id = ?", (jd_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="JD session not found.")
        parsed = ParsedJD.model_validate_json(row["parsed_jd_json"])
        dossier = None
        if req.use_cached_research and row["research_id"]:
            rrow = conn.execute(
                "SELECT dossier_json FROM company_research_cache WHERE research_id = ?",
                (row["research_id"],),
            ).fetchone()
            if rrow:
                dossier = CompanyResearchDossier.model_validate_json(rrow["dossier_json"])

    req_spec = compile_requirements(parsed, dossier)
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE jd_sessions
            SET requirements_spec_json = ?, requirements_md = ?, user_edited_requirements = 0, updated_at = ?
            WHERE jd_id = ?
            """,
            (req_spec.model_dump_json(), req_spec.rendered_markdown, utc_now_iso(), jd_id),
        )
    return {"requirements_spec": req_spec.model_dump()}


@router.put("/{jd_id}/requirements")
def update_requirements_markdown(jd_id: str, req: UpdateRequirementsRequest) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM jd_sessions WHERE jd_id = ?", (jd_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="JD session not found.")
        existing = (
            RequirementsSpec.model_validate_json(row["requirements_spec_json"])
            if row["requirements_spec_json"]
            else RequirementsSpec(jd_id=jd_id)
        )
        updated = parse_edited_markdown(req.rendered_markdown, existing)
        conn.execute(
            """
            UPDATE jd_sessions
            SET requirements_spec_json = ?, requirements_md = ?, user_edited_requirements = 1, updated_at = ?
            WHERE jd_id = ?
            """,
            (updated.model_dump_json(), updated.rendered_markdown, updated.updated_at, jd_id),
        )
    return {"requirements_spec": updated.model_dump()}
