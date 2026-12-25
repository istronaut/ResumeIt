"""Resumes Archive router (/api/archive)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException

from backend.db.database import get_conn

router = APIRouter(prefix="/api/archive", tags=["archive"])


@router.get("")
def list_archive(q: str = "") -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT r.resume_id, r.title, r.company_name, r.role_title, r.current_version_id,
                   r.updated_at, v.version_label, v.template_id, v.jd_snapshot_json,
                   v.selection_snapshot_json, v.compilation_json, t.name AS template_name
            FROM resumes r
            LEFT JOIN resume_versions v ON v.version_id = r.current_version_id
            LEFT JOIN latex_templates t ON t.template_id = v.template_id
            ORDER BY r.updated_at DESC
            """
        ).fetchall()

    query_low = q.strip().lower()
    items: list[dict[str, Any]] = []
    for r in rows:
        if query_low and query_low not in (r["title"] or "").lower() and query_low not in (r["company_name"] or "").lower():
            continue
        jd_snap = json.loads(r["jd_snapshot_json"]) if r["jd_snapshot_json"] else {}
        sel = json.loads(r["selection_snapshot_json"]) if r["selection_snapshot_json"] else {}
        comp = json.loads(r["compilation_json"]) if r["compilation_json"] else {}
        included_names = [
            d.get("name", "") for d in sel.get("project_decisions", []) if d.get("status") == "included"
        ]
        items.append(
            {
                "resume_id": r["resume_id"],
                "title": r["title"],
                "company_name": r["company_name"] or "",
                "role_title": r["role_title"] or "",
                "version_id": r["current_version_id"],
                "version_label": r["version_label"] or "v1.0",
                "template_name": r["template_name"] or "Jake's Resume (ATS)",
                "page_count": comp.get("page_count", 1),
                "source_display": jd_snap.get("source_filename") or (jd_snap.get("source_url") or "").replace("https://", "")[:48] or "Raw JD",
                "jd_excerpt": (jd_snap.get("requirements_md") or jd_snap.get("raw_text") or "")[:180],
                "included_projects": included_names,
                "updated_at": r["updated_at"],
            }
        )
    return items


@router.get("/{resume_id}/jd-snapshot")
def get_jd_snapshot(resume_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT v.jd_snapshot_json, v.version_label, r.title
            FROM resumes r
            JOIN resume_versions v ON v.version_id = r.current_version_id
            WHERE r.resume_id = ?
            """,
            (resume_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Archived resume not found.")
    return {
        "title": row["title"],
        "version_label": row["version_label"],
        "jd_snapshot": json.loads(row["jd_snapshot_json"]),
    }


@router.delete("/{resume_id}")
def delete_archived_resume(resume_id: str) -> dict[str, bool]:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM resumes WHERE resume_id = ?", (resume_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Archived resume not found.")
    return {"ok": True}
