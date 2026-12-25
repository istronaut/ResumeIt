"""Module 3 router — Resume Assembly, Preview/LaTeX compile, Selection, Agent Chat (/api/resumes)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from backend.config import OUTPUT_DIR
from backend.db.database import get_conn
from backend.models.common import new_id, utc_now_iso
from backend.models.jd_research import CompanyResearchDossier, ParsedJD, RequirementsSpec
from backend.models.resume import (
    AgentChatTurn,
    AgentDiffProposal,
    CompilationResult,
    CrossValidationSelection,
    JDSnapshot,
    LatexTemplateManifest,
    ResumeBuildRecord,
    ResumeVersionSnapshot,
)
from backend.modules.m3_assembly.agent_service import run_agent_turn
from backend.modules.m3_assembly.latex_compiler import compile_latex_sandboxed
from backend.modules.m3_assembly.latex_renderer import render_template
from backend.modules.m3_assembly.selector import build_cross_validation_selection
from backend.routers.profile import load_profile
from backend.routers.projects import load_all_project_records

router = APIRouter(prefix="/api/resumes", tags=["resumes"])


class AssembleRequest(BaseModel):
    jd_id: Optional[str] = None
    template_id: Optional[str] = None
    project_ids: Optional[list[str]] = None
    achievement_ids: Optional[list[str]] = None
    credential_ids: Optional[list[str]] = None
    auto_fit: bool = True


class CompileRequest(BaseModel):
    latex_source: str
    save_as_version: bool = True


class SwitchTemplateRequest(BaseModel):
    template_id: str


class SelectionUpdateRequest(BaseModel):
    project_ids: list[str]
    achievement_ids: list[str]
    credential_ids: list[str]


class AgentMessageRequest(BaseModel):
    message: str


def _load_template(template_id: Optional[str]) -> tuple[LatexTemplateManifest, Path]:
    with get_conn() as conn:
        if template_id:
            row = conn.execute("SELECT manifest_json, file_path, is_default FROM latex_templates WHERE template_id = ?", (template_id,)).fetchone()
        else:
            row = conn.execute("SELECT manifest_json, file_path, is_default FROM latex_templates ORDER BY is_default DESC, created_at ASC LIMIT 1").fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="No LaTeX template available.")
    m = LatexTemplateManifest.model_validate_json(row["manifest_json"])
    m.is_default = bool(row["is_default"])
    return m, Path(row["file_path"])


def _load_jd_and_snapshot(jd_id: Optional[str]) -> tuple[Optional[ParsedJD], Optional[RequirementsSpec], JDSnapshot]:
    if not jd_id:
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM jd_sessions ORDER BY updated_at DESC LIMIT 1").fetchone()
    else:
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM jd_sessions WHERE jd_id = ?", (jd_id,)).fetchone()
    if not row:
        return None, None, JDSnapshot()

    parsed = ParsedJD.model_validate_json(row["parsed_jd_json"])
    req_spec = RequirementsSpec.model_validate_json(row["requirements_spec_json"]) if row["requirements_spec_json"] else None
    dossier_dict = None
    if row["research_id"]:
        with get_conn() as conn:
            rrow = conn.execute("SELECT dossier_json FROM company_research_cache WHERE research_id = ?", (row["research_id"],)).fetchone()
            if rrow:
                dossier_dict = json.loads(rrow["dossier_json"])
    snap = JDSnapshot(
        source_url=parsed.source_url,
        source_filename=parsed.source_filename,
        company_name=parsed.company_name,
        role_title=parsed.role_title,
        raw_text=parsed.raw_text,
        requirements_md=row["requirements_md"] or "",
        research_dossier=dossier_dict,
    )
    return parsed, req_spec, snap


def _build_resume_record(resume_id: str, version_id: Optional[str] = None) -> ResumeBuildRecord:
    with get_conn() as conn:
        rrow = conn.execute("SELECT * FROM resumes WHERE resume_id = ?", (resume_id,)).fetchone()
        if not rrow:
            raise HTTPException(status_code=404, detail="Resume not found.")
        target_ver_id = version_id or rrow["current_version_id"]
        vrow = conn.execute(
            "SELECT v.*, t.name AS template_name FROM resume_versions v JOIN latex_templates t ON t.template_id = v.template_id WHERE v.version_id = ?",
            (target_ver_id,),
        ).fetchone()
        all_vers = conn.execute(
            "SELECT version_id, version_label, origin, template_id, created_at FROM resume_versions WHERE resume_id = ? ORDER BY created_at DESC",
            (resume_id,),
        ).fetchall()

    active_ver = None
    if vrow:
        comp = CompilationResult.model_validate_json(vrow["compilation_json"]) if vrow["compilation_json"] else None
        if comp:
            comp.pdf_url = f"/api/resumes/{resume_id}/pdf?version_id={vrow['version_id']}"
        active_ver = ResumeVersionSnapshot(
            version_id=vrow["version_id"],
            version_label=vrow["version_label"],
            parent_version_id=vrow["parent_version_id"],
            origin=vrow["origin"],
            template_id=vrow["template_id"],
            template_name=vrow["template_name"],
            latex_source=vrow["latex_source"],
            latex_dirty_manual_edit=bool(vrow["latex_dirty_manual_edit"]),
            selection_snapshot=CrossValidationSelection.model_validate_json(vrow["selection_snapshot_json"]),
            jd_snapshot=JDSnapshot.model_validate_json(vrow["jd_snapshot_json"]),
            compilation=comp,
            created_at=vrow["created_at"],
        )

    return ResumeBuildRecord(
        resume_id=rrow["resume_id"],
        title=rrow["title"],
        company_name=rrow["company_name"] or "",
        role_title=rrow["role_title"] or "",
        jd_id=rrow["jd_id"],
        current_version_id=rrow["current_version_id"],
        current_version_label=active_ver.version_label if active_ver else "v1.0",
        active_version=active_ver,
        versions_summary=[dict(v) for v in all_vers],
    )


def _persist_new_version(
    resume_id: str,
    template_id: str,
    origin: str,
    latex_source: str,
    selection: CrossValidationSelection,
    jd_snapshot: JDSnapshot,
    engine: str,
    latex_dirty_manual_edit: bool = False,
    bump_major: bool = False,
) -> str:
    now = utc_now_iso()
    with get_conn() as conn:
        rrow = conn.execute("SELECT * FROM resumes WHERE resume_id = ?", (resume_id,)).fetchone()
        parent_id = rrow["current_version_id"]
        if parent_id is None:
            maj, min_v = 1, 0
        elif bump_major:
            maj, min_v = int(rrow["version_counter_major"]) + 1, 0
        else:
            maj, min_v = int(rrow["version_counter_major"]), int(rrow["version_counter_minor"]) + 1
        version_label = f"v{maj}.{min_v}"
        ver_id = new_id("ver")

    pdf_path = OUTPUT_DIR / resume_id / version_label / "resume.pdf"
    tex_path = OUTPUT_DIR / resume_id / version_label / "resume.tex"
    tex_path.parent.mkdir(parents=True, exist_ok=True)
    tex_path.write_text(latex_source, encoding="utf-8")

    comp = compile_latex_sandboxed(latex_source, engine=engine, output_pdf_path=pdf_path)
    comp.pdf_url = f"/api/resumes/{resume_id}/pdf?version_id={ver_id}"

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO resume_versions (
              version_id, resume_id, parent_version_id, template_id, version_label, origin,
              latex_source, latex_dirty_manual_edit, selection_snapshot_json, jd_snapshot_json,
              compilation_json, pdf_path, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ver_id,
                resume_id,
                parent_id,
                template_id,
                version_label,
                origin,
                latex_source,
                1 if latex_dirty_manual_edit else 0,
                selection.model_dump_json(),
                jd_snapshot.model_dump_json(),
                comp.model_dump_json(),
                comp.pdf_path,
                now,
            ),
        )
        conn.execute(
            """
            UPDATE resumes
            SET current_version_id = ?, version_counter_major = ?, version_counter_minor = ?, updated_at = ?
            WHERE resume_id = ?
            """,
            (ver_id, maj, min_v, now, resume_id),
        )
    return ver_id


@router.get("/latest")
def get_latest_resume() -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT resume_id FROM resumes ORDER BY updated_at DESC LIMIT 1").fetchone()
    if not row:
        return {"resume": None}
    return {"resume": _build_resume_record(row["resume_id"]).model_dump()}


@router.post("/assemble", response_model=ResumeBuildRecord)
async def assemble_resume(req: AssembleRequest) -> ResumeBuildRecord:
    manifest, tpl_path = _load_template(req.template_id)
    parsed_jd, req_spec, jd_snap = _load_jd_and_snapshot(req.jd_id)
    profile = load_profile()
    projects = load_all_project_records()

    selection = build_cross_validation_selection(
        projects=projects,
        profile=profile,
        parsed_jd=parsed_jd,
        req_spec=req_spec,
        override_project_ids=req.project_ids,
        override_achievement_ids=req.achievement_ids,
        override_credential_ids=req.credential_ids,
    )
    latex_source = await render_template(manifest, tpl_path, selection.canonical_content)

    # Create resume record
    company = parsed_jd.company_name if parsed_jd and parsed_jd.company_name else "Tailored Resume"
    role = (parsed_jd.role_title.split(",")[0].strip() if parsed_jd and parsed_jd.role_title else "Engineering")
    title = f"{company} — {role}" if company != "Tailored Resume" else "Tailored Resume"
    resume_id = new_id("rsm")
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO resumes (resume_id, jd_id, title, company_name, role_title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (resume_id, parsed_jd.jd_id if parsed_jd else None, title, company, role, now, now),
        )

    ver_id = _persist_new_version(
        resume_id=resume_id,
        template_id=manifest.template_id,
        origin="assembly",
        latex_source=latex_source,
        selection=selection,
        jd_snapshot=jd_snap,
        engine=manifest.engine,
        latex_dirty_manual_edit=False,
    )

    # Seed initial factual Agent greeting
    included_proj_names = [d.name for d in selection.project_decisions if d.status == "included"]
    greeting = AgentChatTurn(
        resume_id=resume_id,
        role="assistant",
        content=(
            f"Assembled your resume using {manifest.name}"
            + (f" against {company}'s requirements.md." if company != "Tailored Resume" else ".")
            + (f" Included {len(included_proj_names)} project(s): {', '.join(included_proj_names)}." if included_proj_names else " Add repositories in Projects DB or select items above.")
        ),
        created_at=now,
    )
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO agent_messages (message_id, resume_id, role, content, tool_trace_json, created_at)
            VALUES (?, ?, ?, ?, '[]', ?)
            """,
            (greeting.message_id, resume_id, greeting.role, greeting.content, greeting.created_at),
        )

    return _build_resume_record(resume_id, ver_id)


@router.get("/{resume_id}", response_model=ResumeBuildRecord)
def get_resume(resume_id: str, version_id: Optional[str] = None) -> ResumeBuildRecord:
    return _build_resume_record(resume_id, version_id)


@router.post("/{resume_id}/compile", response_model=ResumeBuildRecord)
def compile_manual_latex(resume_id: str, req: CompileRequest) -> ResumeBuildRecord:
    current = _build_resume_record(resume_id)
    assert current.active_version is not None
    manifest, _ = _load_template(current.active_version.template_id)
    ver_id = _persist_new_version(
        resume_id=resume_id,
        template_id=manifest.template_id,
        origin="manual_edit",
        latex_source=req.latex_source,
        selection=current.active_version.selection_snapshot,
        jd_snapshot=current.active_version.jd_snapshot,
        engine=manifest.engine,
        latex_dirty_manual_edit=True,
    )
    return _build_resume_record(resume_id, ver_id)


@router.post("/{resume_id}/switch-template", response_model=ResumeBuildRecord)
async def switch_template(resume_id: str, req: SwitchTemplateRequest) -> ResumeBuildRecord:
    current = _build_resume_record(resume_id)
    assert current.active_version is not None
    manifest, tpl_path = _load_template(req.template_id)
    latex_source = await render_template(manifest, tpl_path, current.active_version.selection_snapshot.canonical_content)
    ver_id = _persist_new_version(
        resume_id=resume_id,
        template_id=manifest.template_id,
        origin="template_switch",
        latex_source=latex_source,
        selection=current.active_version.selection_snapshot,
        jd_snapshot=current.active_version.jd_snapshot,
        engine=manifest.engine,
        latex_dirty_manual_edit=False,
    )
    return _build_resume_record(resume_id, ver_id)


@router.post("/{resume_id}/selection", response_model=ResumeBuildRecord)
async def update_selection(resume_id: str, req: SelectionUpdateRequest) -> ResumeBuildRecord:
    current = _build_resume_record(resume_id)
    assert current.active_version is not None
    manifest, tpl_path = _load_template(current.active_version.template_id)
    parsed_jd, req_spec, jd_snap = _load_jd_and_snapshot(current.jd_id)
    profile = load_profile()
    projects = load_all_project_records()

    selection = build_cross_validation_selection(
        projects=projects,
        profile=profile,
        parsed_jd=parsed_jd,
        req_spec=req_spec,
        override_project_ids=req.project_ids,
        override_achievement_ids=req.achievement_ids,
        override_credential_ids=req.credential_ids,
    )
    latex_source = await render_template(manifest, tpl_path, selection.canonical_content)
    ver_id = _persist_new_version(
        resume_id=resume_id,
        template_id=manifest.template_id,
        origin="assembly",
        latex_source=latex_source,
        selection=selection,
        jd_snapshot=jd_snap,
        engine=manifest.engine,
        latex_dirty_manual_edit=False,
    )
    return _build_resume_record(resume_id, ver_id)


@router.get("/{resume_id}/pdf")
def serve_pdf(resume_id: str, version_id: Optional[str] = None) -> FileResponse:
    rec = _build_resume_record(resume_id, version_id)
    if not rec.active_version or not rec.active_version.compilation or not rec.active_version.compilation.pdf_path:
        raise HTTPException(status_code=404, detail="Compiled PDF not available for this version.")
    pdf = Path(rec.active_version.compilation.pdf_path)
    if not pdf.exists():
        raise HTTPException(status_code=404, detail="PDF file missing on disk.")
    return FileResponse(str(pdf), media_type="application/pdf")


@router.get("/{resume_id}/export")
def export_pdf(resume_id: str, version_id: Optional[str] = None) -> FileResponse:
    rec = _build_resume_record(resume_id, version_id)
    if not rec.active_version or not rec.active_version.compilation or not rec.active_version.compilation.pdf_path:
        raise HTTPException(status_code=404, detail="Compiled PDF not available.")
    pdf = Path(rec.active_version.compilation.pdf_path)
    safe_name = f"{rec.title.lower().replace(' ', '_').replace('—', '-')}_{rec.current_version_label}.pdf"
    return FileResponse(str(pdf), media_type="application/pdf", filename=safe_name)


@router.get("/{resume_id}/tex")
def download_tex(resume_id: str, version_id: Optional[str] = None) -> Response:
    rec = _build_resume_record(resume_id, version_id)
    assert rec.active_version is not None
    safe_name = f"{rec.title.lower().replace(' ', '_').replace('—', '-')}_{rec.current_version_label}.tex"
    return Response(
        content=rec.active_version.latex_source,
        media_type="application/x-tex",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@router.get("/{resume_id}/agent/messages", response_model=list[AgentChatTurn])
def get_agent_messages(resume_id: str) -> list[AgentChatTurn]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM agent_messages WHERE resume_id = ? ORDER BY created_at ASC",
            (resume_id,),
        ).fetchall()
    out: list[AgentChatTurn] = []
    for r in rows:
        prop = None
        if r["proposal_json"]:
            prop = AgentDiffProposal.model_validate_json(r["proposal_json"])
            if r["proposal_status"]:
                prop.status = r["proposal_status"]
        out.append(
            AgentChatTurn(
                message_id=r["message_id"],
                resume_id=r["resume_id"],
                role=r["role"],
                content=r["content"],
                tool_trace=json.loads(r["tool_trace_json"] or "[]"),
                proposal=prop,
                created_at=r["created_at"],
            )
        )
    return out


@router.post("/{resume_id}/agent/message", response_model=AgentChatTurn)
async def send_agent_message(resume_id: str, req: AgentMessageRequest) -> AgentChatTurn:
    current = _build_resume_record(resume_id)
    assert current.active_version is not None
    manifest, _ = _load_template(current.active_version.template_id)

    user_turn = AgentChatTurn(resume_id=resume_id, role="user", content=req.message.strip(), created_at=utc_now_iso())
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO agent_messages (message_id, resume_id, role, content, tool_trace_json, created_at)
            VALUES (?, ?, 'user', ?, '[]', ?)
            """,
            (user_turn.message_id, resume_id, user_turn.content, user_turn.created_at),
        )

    reply = await run_agent_turn(resume_id, user_turn.content, current.active_version, engine=manifest.engine)
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO agent_messages (
              message_id, resume_id, role, content, tool_trace_json,
              proposal_id, proposal_status, proposal_json, created_at
            ) VALUES (?, ?, 'assistant', ?, ?, ?, ?, ?, ?)
            """,
            (
                reply.message_id,
                resume_id,
                reply.content,
                json.dumps([t.model_dump() for t in reply.tool_trace]),
                reply.proposal.proposal_id if reply.proposal else None,
                reply.proposal.status if reply.proposal else None,
                reply.proposal.model_dump_json() if reply.proposal else None,
                reply.created_at,
            ),
        )
    return reply


@router.post("/{resume_id}/agent/proposals/{proposal_id}/apply", response_model=ResumeBuildRecord)
def apply_agent_proposal(resume_id: str, proposal_id: str) -> ResumeBuildRecord:
    with get_conn() as conn:
        prow = conn.execute(
            "SELECT proposal_json FROM agent_messages WHERE resume_id = ? AND proposal_id = ?",
            (resume_id, proposal_id),
        ).fetchone()
    if not prow or not prow["proposal_json"]:
        raise HTTPException(status_code=404, detail="Proposal not found.")
    proposal = AgentDiffProposal.model_validate_json(prow["proposal_json"])
    current = _build_resume_record(resume_id)
    assert current.active_version is not None
    manifest, _ = _load_template(current.active_version.template_id)

    ver_id = _persist_new_version(
        resume_id=resume_id,
        template_id=manifest.template_id,
        origin="agent_patch",
        latex_source=proposal.proposed_latex_source,
        selection=current.active_version.selection_snapshot,
        jd_snapshot=current.active_version.jd_snapshot,
        engine=manifest.engine,
        latex_dirty_manual_edit=current.active_version.latex_dirty_manual_edit,
    )
    with get_conn() as conn:
        conn.execute(
            "UPDATE agent_messages SET proposal_status = 'applied' WHERE proposal_id = ?",
            (proposal_id,),
        )
    return _build_resume_record(resume_id, ver_id)


@router.post("/{resume_id}/agent/proposals/{proposal_id}/dismiss")
def dismiss_agent_proposal(resume_id: str, proposal_id: str) -> dict[str, str]:
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE agent_messages SET proposal_status = 'dismissed' WHERE resume_id = ? AND proposal_id = ?",
            (resume_id, proposal_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Proposal not found.")
    return {"status": "dismissed"}
