"""LaTeX templates router (/api/templates) with cached PDF previews, rename, edit, and delete."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.config import OUTPUT_DIR, TEMPLATES_DIR
from backend.db.database import get_conn
from backend.models.common import new_id, utc_now_iso
from backend.models.profile import UserProfile
from backend.models.resume import (
    CanonicalCredentialEntry,
    CanonicalProjectEntry,
    CanonicalResumeContent,
    CanonicalSkillGroup,
    CompilationResult,
    LatexTemplateManifest,
)
from backend.modules.m3_assembly.latex_compiler import compile_latex_sandboxed
from backend.modules.m3_assembly.latex_renderer import (
    inspect_custom_template,
    render_jinja_template,
    validate_safe_latex_source,
)
from backend.routers.profile import load_profile

router = APIRouter(prefix="/api/templates", tags=["templates"])

TEMPLATE_PREVIEWS_DIR = OUTPUT_DIR / "template_previews"
TEMPLATE_PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)


class RenameTemplateRequest(BaseModel):
    name: str


class UpdateTemplateSourceRequest(BaseModel):
    tex_source: str


def _clean_link(val: str | None) -> str:
    if not val:
        return ""
    return val.strip().replace("https://", "").replace("http://", "").rstrip("/")


def _profile_preview_slice(profile: UserProfile) -> dict[str, Any]:
    return {
        "contact": profile.contact.model_dump(),
        "education": [e.model_dump() for e in profile.education],
        "work_experience": [w.model_dump() for w in profile.work_experience],
        "skills": profile.skills.model_dump(),
    }


def _sample_preview_content(profile: UserProfile | None = None) -> CanonicalResumeContent:
    """Build preview content using user's actual contact, socials, and education (falling back to sample data if empty)."""
    prof = profile or load_profile()
    c = prof.contact

    full_name = c.full_name.strip() or "Aarav Mehta"
    location = c.location.strip()
    email = c.email.strip()
    phone = c.phone.strip()
    gh = _clean_link(c.github)
    if gh and "/" not in gh:
        gh = f"github.com/{gh}"
    li = _clean_link(c.linkedin)
    pf = _clean_link(c.portfolio)
    lc = _clean_link(c.leetcode)

    has_any_contact = any([c.full_name.strip(), location, email, phone, gh, li, pf, lc])
    if has_any_contact:
        contact_parts = [p for p in [location, email, phone, gh, li, pf, lc] if p]
        links_parts = [p for p in [gh, li, pf, lc] if p]
        header = {
            "full_name": full_name,
            "location": location,
            "email": email,
            "phone": phone,
            "contact_line": " · ".join(contact_parts) if contact_parts else "Email · Phone · GitHub · LinkedIn",
            "links_line": " · ".join(links_parts),
        }
    else:
        header = {
            "full_name": "Aarav Mehta",
            "location": "San Francisco, CA",
            "email": "aarav.mehta@pm.me",
            "phone": "+1 (415) 890-4120",
            "contact_line": "San Francisco, CA · aarav.mehta@pm.me · +1 (415) 890-4120 · github.com/aaravmehta · linkedin.com/in/aaravmehta",
            "links_line": "github.com/aaravmehta · linkedin.com/in/aaravmehta",
        }

    if prof.education and any(e.institution.strip() or e.degree.strip() for e in prof.education):
        education = [
            {
                "institution": e.institution.strip() or "University",
                "degree": e.degree.strip(),
                "location": e.location.strip(),
                "gpa": e.gpa,
                "date_range": f"{e.start_date} -- {e.end_date}" if (e.start_date and e.end_date) else (e.end_date or e.start_date or ""),
                "highlights": e.highlights,
                "highlights_line": " · ".join(e.highlights),
            }
            for e in prof.education
            if e.institution.strip() or e.degree.strip()
        ]
    else:
        education = [
            {
                "institution": "University of California, Berkeley",
                "degree": "B.S. in Electrical Engineering & Computer Sciences",
                "location": "Berkeley, CA",
                "gpa": "3.92/4.00",
                "date_range": "May 2024",
                "highlights": ["Regents' & Chancellor's Scholar", "Coursework: Distributed Systems, Operating Systems, Database Internals"],
                "highlights_line": "Regents' & Chancellor's Scholar · Coursework: Distributed Systems, Operating Systems, Database Internals",
            }
        ]

    experience = [
        {
            "company": w.company.strip(),
            "role": w.role.strip(),
            "location": w.location.strip(),
            "date_range": f"{w.start_date} -- {w.end_date}" if (w.start_date and w.end_date) else (w.end_date or w.start_date or ""),
            "bullets": [b.strip() for b in w.bullets if b.strip()],
        }
        for w in prof.work_experience
        if w.company.strip() or w.role.strip()
    ]

    user_skill_groups = [
        CanonicalSkillGroup(category=cat, items=items)
        for cat, items in (
            ("Languages", prof.skills.languages),
            ("Frameworks & Libraries", prof.skills.frameworks),
            ("Databases", prof.skills.databases),
            ("Cloud", prof.skills.cloud),
            ("DevOps & Infra", prof.skills.devops + [x for x in prof.skills.infrastructure if x not in prof.skills.devops]),
            ("AI / ML", prof.skills.ai_ml),
            ("Game & Graphics", prof.skills.game_graphics),
            ("Tools", prof.skills.tools + [x for x in prof.skills.other if x not in prof.skills.tools]),
        )
        if items
    ]
    skills_grouped = user_skill_groups or [
        CanonicalSkillGroup(category="Languages", items=["Go", "Rust", "C++", "Python", "SQL"]),
        CanonicalSkillGroup(category="Databases", items=["PostgreSQL", "RocksDB", "Redis"]),
        CanonicalSkillGroup(category="Cloud & DevOps", items=["AWS", "Kubernetes", "Docker", "Prometheus", "GitHub Actions"]),
    ]

    return CanonicalResumeContent(
        header=header,
        education=education,
        experience=experience,
        projects=[
            CanonicalProjectEntry(
                project_id="sample_1",
                name="raft-kv-store",
                tech_stack_line="Go, gRPC, RocksDB",
                locator_display="github.com/aaravmehta/raft-kv",
                bullets=[
                    "Implemented Raft consensus with leader election, snapshotting, and log compaction across 5-node clusters (4.2ms p99 write latency).",
                    "Verified linearizability using Jepsen-style fault-injection tests covering network partitions and disk stalls (99.94% pass rate).",
                ],
            ),
            CanonicalProjectEntry(
                project_id="sample_2",
                name="k8s-cost-autoscaler",
                tech_stack_line="Go, Kubernetes, Prometheus",
                locator_display="local/infra/k8s-autoscaler",
                bullets=[
                    "Built custom Kubernetes controller reading Prometheus P95 telemetry to bin-pack pods, reducing idle cluster spend by 31%.",
                    "Added dry-run simulation mode and PodDisruptionBudget guards for zero dropped production requests.",
                ],
            ),
        ],
        credentials_and_achievements=[
            CanonicalCredentialEntry(
                id="sample_c1",
                label="Patent Application",
                title="US App. 18/412,908",
                text="US App. 18/412,908 — Zero-copy shared-memory ring buffer for inter-process telemetry (2025).",
            ),
            CanonicalCredentialEntry(
                id="sample_c2",
                label="Hackathon",
                title="1st Place, ETHGlobal Systems Track",
                text="1st Place, ETHGlobal Systems Infrastructure Track — deterministic state-sync verifier (2025).",
            ),
        ],
        skills_grouped=skills_grouped,
    )


def _preview_paths(template_id: str) -> tuple[Path, Path]:
    TEMPLATE_PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    return (
        TEMPLATE_PREVIEWS_DIR / f"{template_id}.pdf",
        TEMPLATE_PREVIEWS_DIR / f"{template_id}.sha256",
    )


def _preview_digest(tex_source: str, profile: UserProfile | None = None) -> str:
    prof = profile or load_profile()
    blob = json.dumps({"tex": tex_source, "profile": _profile_preview_slice(prof)}, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def ensure_template_preview(
    manifest: LatexTemplateManifest,
    tex_path: Path,
    force: bool = False,
) -> tuple[Path, str, CompilationResult | None]:
    """Generate template preview PDF once and reuse cached PDF until template .tex or profile contact/education changes."""
    tex_source = tex_path.read_text(encoding="utf-8")
    profile = load_profile()
    digest = _preview_digest(tex_source, profile)
    pdf_path, hash_path = _preview_paths(manifest.template_id)

    if not force and pdf_path.exists() and hash_path.exists():
        if hash_path.read_text(encoding="utf-8").strip() == digest:
            return pdf_path, digest, None

    if manifest.render_mode == "jinja_structured":
        rendered = render_jinja_template(tex_source, _sample_preview_content(profile))
    else:
        rendered = tex_source

    comp = compile_latex_sandboxed(rendered, engine=manifest.engine, output_pdf_path=pdf_path)
    if comp.status == "success" and pdf_path.exists():
        hash_path.write_text(digest, encoding="utf-8")
    return pdf_path, digest, comp


@router.get("", response_model=list[LatexTemplateManifest])
def list_templates() -> list[LatexTemplateManifest]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT manifest_json, is_default FROM latex_templates ORDER BY is_default DESC, created_at ASC"
        ).fetchall()
    out: list[LatexTemplateManifest] = []
    for r in rows:
        m = LatexTemplateManifest.model_validate_json(r["manifest_json"])
        m.is_default = bool(r["is_default"])
        out.append(m)
    return out


@router.post("/upload", response_model=dict[str, Any])
async def upload_template(
    file: UploadFile = File(...),
    name: str = Form(...),
) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".tex"):
        raise HTTPException(status_code=400, detail="Only .tex files are accepted.")

    raw_bytes = await file.read()
    if len(raw_bytes) > 512 * 1024:
        raise HTTPException(status_code=400, detail="Template file exceeds 512 KB limit.")
    tex_source = raw_bytes.decode("utf-8", errors="replace")

    issues = validate_safe_latex_source(tex_source)
    if issues:
        raise HTTPException(status_code=400, detail="Unsafe LaTeX template rejected: " + "; ".join(issues))

    engine, packages, slots, missing_pkgs = inspect_custom_template(tex_source)
    tpl_id = new_id("tpl")
    slug = re.sub(r"[^a-z0-9\-_]+", "-", Path(file.filename).stem.lower()).strip("-") or "custom-template"
    filename = f"{slug}-{tpl_id[-6:].lower()}.tex"
    dest = TEMPLATES_DIR / filename
    dest.write_text(tex_source, encoding="utf-8")

    render_mode = "jinja_structured" if (r"\VAR{" in tex_source and r"\BLOCK{" in tex_source) else "llm_slot_mapped"
    manifest = LatexTemplateManifest(
        template_id=tpl_id,
        name=name.strip() or slug,
        filename=filename,
        origin="uploaded",
        is_default=False,
        engine=engine,  # type: ignore[arg-type]
        render_mode=render_mode,  # type: ignore[arg-type]
        required_packages=packages,
        supported_sections=[s.section for s in slots],
        slot_schema=slots,
        created_at=utc_now_iso(),
    )
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO latex_templates
            (template_id, name, filename, origin, is_default, engine, render_mode, manifest_json, file_path, created_at)
            VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
            """,
            (
                manifest.template_id,
                manifest.name,
                manifest.filename,
                manifest.origin,
                manifest.engine,
                manifest.render_mode,
                manifest.model_dump_json(),
                str(dest),
                manifest.created_at,
            ),
        )

    # Eagerly generate initial preview once on upload
    _, digest, comp = ensure_template_preview(manifest, dest, force=True)
    return {
        "manifest": manifest.model_dump(),
        "missing_packages": missing_pkgs,
        "preview_hash": digest,
        "preview_status": comp.status if comp else "success",
    }


@router.patch("/{template_id}", response_model=LatexTemplateManifest)
def rename_template(template_id: str, req: RenameTemplateRequest) -> LatexTemplateManifest:
    new_name = req.name.strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="Template name cannot be empty.")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT manifest_json, is_default FROM latex_templates WHERE template_id = ?",
            (template_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Template not found.")
        manifest = LatexTemplateManifest.model_validate_json(row["manifest_json"])
        manifest.name = new_name
        manifest.is_default = bool(row["is_default"])
        conn.execute(
            "UPDATE latex_templates SET name = ?, manifest_json = ? WHERE template_id = ?",
            (new_name, manifest.model_dump_json(), template_id),
        )
    return manifest


@router.patch("/{template_id}/default", response_model=LatexTemplateManifest)
def set_default_template(template_id: str) -> LatexTemplateManifest:
    with get_conn() as conn:
        row = conn.execute("SELECT manifest_json FROM latex_templates WHERE template_id = ?", (template_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Template not found.")
        conn.execute("UPDATE latex_templates SET is_default = 0")
        conn.execute("UPDATE latex_templates SET is_default = 1 WHERE template_id = ?", (template_id,))
    m = LatexTemplateManifest.model_validate_json(row["manifest_json"])
    m.is_default = True
    return m


@router.get("/{template_id}/source")
def get_template_source(template_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT manifest_json, file_path, is_default FROM latex_templates WHERE template_id = ?",
            (template_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Template not found.")
    path = Path(row["file_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Template file missing on disk.")
    tex_source = path.read_text(encoding="utf-8")
    m = LatexTemplateManifest.model_validate_json(row["manifest_json"])
    m.is_default = bool(row["is_default"])
    return {
        "manifest": m.model_dump(),
        "tex_source": tex_source,
        "preview_hash": _preview_digest(tex_source),
    }


@router.put("/{template_id}/source")
def update_template_source(template_id: str, req: UpdateTemplateSourceRequest) -> dict[str, Any]:
    issues = validate_safe_latex_source(req.tex_source)
    if issues:
        raise HTTPException(status_code=400, detail="Unsafe LaTeX template rejected: " + "; ".join(issues))

    with get_conn() as conn:
        row = conn.execute(
            "SELECT manifest_json, file_path, is_default FROM latex_templates WHERE template_id = ?",
            (template_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Template not found.")
        path = Path(row["file_path"])
        manifest = LatexTemplateManifest.model_validate_json(row["manifest_json"])
        manifest.is_default = bool(row["is_default"])

    path.write_text(req.tex_source, encoding="utf-8")
    engine, packages, slots, _ = inspect_custom_template(req.tex_source)
    render_mode = "jinja_structured" if (r"\VAR{" in req.tex_source and r"\BLOCK{" in req.tex_source) else "llm_slot_mapped"
    manifest.engine = engine  # type: ignore[arg-type]
    manifest.render_mode = render_mode  # type: ignore[arg-type]
    manifest.required_packages = packages
    manifest.supported_sections = [s.section for s in slots] if slots else manifest.supported_sections
    manifest.slot_schema = slots if manifest.origin == "uploaded" else manifest.slot_schema

    with get_conn() as conn:
        conn.execute(
            "UPDATE latex_templates SET engine = ?, render_mode = ?, manifest_json = ? WHERE template_id = ?",
            (manifest.engine, manifest.render_mode, manifest.model_dump_json(), template_id),
        )

    # Regenerate cached preview immediately on template change
    _, digest, comp = ensure_template_preview(manifest, path, force=True)
    return {
        "manifest": manifest.model_dump(),
        "tex_source": req.tex_source,
        "preview_hash": digest,
        "compilation": comp.model_dump() if comp else None,
    }


@router.get("/{template_id}/preview")
def get_template_preview_pdf(template_id: str) -> FileResponse:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT manifest_json, file_path, is_default FROM latex_templates WHERE template_id = ?",
            (template_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Template not found.")
    path = Path(row["file_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Template file missing on disk.")
    manifest = LatexTemplateManifest.model_validate_json(row["manifest_json"])
    manifest.is_default = bool(row["is_default"])

    pdf_path, _, comp = ensure_template_preview(manifest, path, force=False)
    if comp is not None and comp.status != "success":
        err_msg = "; ".join(
            f"L{e.line}: {e.message}" if e.line else e.message for e in comp.log_errors[:4]
        ) or "LaTeX preview compilation failed."
        raise HTTPException(status_code=422, detail=err_msg)
    if not pdf_path.exists():
        raise HTTPException(status_code=500, detail="Template preview PDF could not be generated.")
    return FileResponse(str(pdf_path), media_type="application/pdf")


@router.delete("/{template_id}")
def delete_template(template_id: str) -> dict[str, bool]:
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) AS c FROM latex_templates").fetchone()["c"]
        if total <= 1:
            raise HTTPException(status_code=400, detail="At least one LaTeX template must remain.")

        row = conn.execute(
            "SELECT origin, is_default, file_path FROM latex_templates WHERE template_id = ?",
            (template_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Template not found.")

        in_use = conn.execute(
            "SELECT COUNT(*) AS c FROM resume_versions WHERE template_id = ?",
            (template_id,),
        ).fetchone()["c"]
        if in_use > 0:
            raise HTTPException(
                status_code=409,
                detail="Cannot delete a template that is referenced by saved resumes in Resumes Archive.",
            )

        conn.execute("DELETE FROM latex_templates WHERE template_id = ?", (template_id,))
        if row["is_default"]:
            next_row = conn.execute(
                "SELECT template_id FROM latex_templates ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
            if next_row:
                conn.execute(
                    "UPDATE latex_templates SET is_default = 1 WHERE template_id = ?",
                    (next_row["template_id"],),
                )

    pdf_path, hash_path = _preview_paths(template_id)
    for p in (pdf_path, hash_path):
        if p.exists():
            p.unlink(missing_ok=True)
    if row["origin"] == "uploaded":
        Path(row["file_path"]).unlink(missing_ok=True)
    return {"ok": True}
