"""LaTeX templates router (/api/templates)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend.config import TEMPLATES_DIR
from backend.db.database import get_conn
from backend.models.common import new_id, utc_now_iso
from backend.models.resume import LatexTemplateManifest
from backend.modules.m3_assembly.latex_renderer import (
    inspect_custom_template,
    validate_safe_latex_source,
)

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.get("", response_model=list[LatexTemplateManifest])
def list_templates() -> list[LatexTemplateManifest]:
    with get_conn() as conn:
        rows = conn.execute("SELECT manifest_json, is_default FROM latex_templates ORDER BY is_default DESC, created_at ASC").fetchall()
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
    return {"manifest": manifest.model_dump(), "missing_packages": missing_pkgs}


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
        row = conn.execute("SELECT manifest_json, file_path, is_default FROM latex_templates WHERE template_id = ?", (template_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Template not found.")
    path = Path(row["file_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Template file missing on disk.")
    m = LatexTemplateManifest.model_validate_json(row["manifest_json"])
    m.is_default = bool(row["is_default"])
    return {"manifest": m.model_dump(), "tex_source": path.read_text(encoding="utf-8")}
