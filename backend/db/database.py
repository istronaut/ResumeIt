"""SQLite connection management, schema initialization, template seeding, and FTS5 helpers."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from backend.config import DB_PATH, TEMPLATES_DIR
from backend.models.common import utc_now_iso
from backend.models.profile import UserProfile
from backend.models.resume import LatexTemplateManifest

SCHEMA_SQL_PATH = Path(__file__).resolve().parent / "schema.sql"

BUILTIN_TEMPLATES = [
    LatexTemplateManifest(
        template_id="tpl_jakes_resume",
        name="Jake's Resume (ATS)",
        filename="jakes-resume.tex",
        origin="builtin",
        is_default=True,
        engine="pdflatex",
        render_mode="jinja_structured",
        required_packages=["latexsym", "fullpage", "titlesec", "enumitem", "hyperref", "fancyhdr", "tabularx", "geometry"],
        supported_sections=["header", "education", "experience", "projects", "credentials_and_achievements", "skills"],
        paper_size="letterpaper",
    ),
    LatexTemplateManifest(
        template_id="tpl_deedy_minimal",
        name="Deedy Minimal",
        filename="deedy-minimal.tex",
        origin="builtin",
        is_default=False,
        engine="pdflatex",
        render_mode="jinja_structured",
        required_packages=["geometry", "enumitem", "titlesec", "tabularx", "hyperref", "xcolor"],
        supported_sections=["header", "education", "experience", "projects", "credentials_and_achievements", "skills"],
        paper_size="letterpaper",
    ),
    LatexTemplateManifest(
        template_id="tpl_academic_systems",
        name="Academic Systems CV",
        filename="academic-systems.tex",
        origin="builtin",
        is_default=False,
        engine="pdflatex",
        render_mode="jinja_structured",
        required_packages=["geometry", "enumitem", "titlesec", "tabularx", "hyperref", "xcolor"],
        supported_sections=["header", "education", "credentials_and_achievements", "experience", "projects", "skills"],
        paper_size="letterpaper",
    ),
]


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = _connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate_projects_allow_manual(conn: sqlite3.Connection) -> None:
    """Idempotently relax legacy projects.source_type CHECK constraint to allow 'manual'."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'projects'"
    ).fetchone()
    if not row or not row["sql"]:
        return
    ddl = row["sql"]
    if "'manual'" in ddl:
        return
    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.executescript(
            """
            CREATE TABLE projects_new (
              project_id TEXT PRIMARY KEY,
              source_id TEXT REFERENCES data_sources(source_id) ON DELETE SET NULL,
              name TEXT NOT NULL,
              display_locator TEXT NOT NULL UNIQUE,
              source_type TEXT NOT NULL CHECK (source_type IN ('github', 'local', 'manual')),
              source_json TEXT NOT NULL,
              fingerprint_hash TEXT NOT NULL,
              fingerprint_json TEXT NOT NULL,
              index_status TEXT NOT NULL,
              primary_language TEXT,
              domains_json TEXT NOT NULL DEFAULT '[]',
              tech_stack_json TEXT NOT NULL DEFAULT '[]',
              stage1_readme_json TEXT,
              stage2_verification_json TEXT,
              updated_at TEXT NOT NULL
            );
            INSERT INTO projects_new SELECT * FROM projects;
            DROP TABLE projects;
            ALTER TABLE projects_new RENAME TO projects;
            """
        )
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def init_db(db_path: Path | None = None) -> None:
    """Apply DDL schema, seed empty profile if missing, and seed built-in LaTeX templates."""
    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    now = utc_now_iso()
    with get_conn(db_path) as conn:
        conn.executescript(schema_sql)
        _migrate_projects_allow_manual(conn)

        row = conn.execute("SELECT id FROM user_profile WHERE id = 1").fetchone()
        if not row:
            empty_profile = UserProfile(updated_at=now)
            conn.execute(
                "INSERT INTO user_profile (id, profile_json, updated_at) VALUES (1, ?, ?)",
                (empty_profile.model_dump_json(), now),
            )

        for manifest in BUILTIN_TEMPLATES:
            tpl_path = TEMPLATES_DIR / manifest.filename
            if not tpl_path.exists():
                continue
            existing = conn.execute(
                "SELECT template_id FROM latex_templates WHERE template_id = ?",
                (manifest.template_id,),
            ).fetchone()
            if not existing:
                conn.execute(
                    """
                    INSERT INTO latex_templates
                    (template_id, name, filename, origin, is_default, engine, render_mode, manifest_json, file_path, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        manifest.template_id,
                        manifest.name,
                        manifest.filename,
                        manifest.origin,
                        1 if manifest.is_default else 0,
                        manifest.engine,
                        manifest.render_mode,
                        manifest.model_dump_json(),
                        str(tpl_path),
                        now,
                    ),
                )


def sync_project_fts(conn: sqlite3.Connection, project_id: str) -> None:
    """Refresh the FTS5 index row for a single project."""
    proj = conn.execute(
        "SELECT name, display_locator, domains_json, tech_stack_json FROM projects WHERE project_id = ?",
        (project_id,),
    ).fetchone()
    conn.execute("DELETE FROM projects_fts WHERE project_id = ?", (project_id,))
    if not proj:
        return

    bullets = conn.execute(
        "SELECT text FROM project_bullets WHERE project_id = ?",
        (project_id,),
    ).fetchall()
    domains_text = " ".join(json.loads(proj["domains_json"] or "[]"))
    tech_text = " ".join(json.loads(proj["tech_stack_json"] or "[]"))
    bullets_text = " ".join(r["text"] for r in bullets)
    conn.execute(
        """
        INSERT INTO projects_fts (project_id, name, display_locator, domains_text, tech_text, bullets_text)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (project_id, proj["name"], proj["display_locator"], domains_text, tech_text, bullets_text),
    )
