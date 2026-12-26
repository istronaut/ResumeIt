"""Module 2 — Incremental discovery, fingerprinting, scanning, and persistence pipeline."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Awaitable, Callable, Optional

from backend.connectors.github_ro import GitHubReadOnlyConnector
from backend.connectors.local_ro import (
    compute_local_fingerprint,
    discover_local_repos,
    list_local_repo_files,
    make_display_locator,
    read_local_repo_file,
)
from backend.db.database import get_conn, sync_project_fts
from backend.models.common import new_id, utc_now_iso
from backend.models.profile import GitHubSourceConfig, LocalDirectoryEntry
from backend.models.projects import (
    ProjectFingerprint,
    ProjectIndexRecord,
    ProjectSource,
    Stage2Verification,
)
from backend.modules.m2_project_index.ast_indexer import detect_language
from backend.modules.m2_project_index.bullet_generator import generate_domain_bullets
from backend.modules.m2_project_index.code_verifier import run_stage2_code_verification
from backend.modules.m2_project_index.readme_scanner import (
    detect_manifests,
    find_readme_path,
    scan_stage1_readme,
)

ProgressFn = Optional[Callable[[str, int, str, str], Awaitable[None]]]


def _upsert_project(conn: sqlite3.Connection, record: ProjectIndexRecord) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO projects (
          project_id, source_id, name, display_locator, source_type, source_json,
          fingerprint_hash, fingerprint_json, index_status, primary_language,
          domains_json, tech_stack_json, stage1_readme_json, stage2_verification_json, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(display_locator) DO UPDATE SET
          name = excluded.name,
          source_json = excluded.source_json,
          fingerprint_hash = excluded.fingerprint_hash,
          fingerprint_json = excluded.fingerprint_json,
          index_status = excluded.index_status,
          primary_language = excluded.primary_language,
          domains_json = excluded.domains_json,
          tech_stack_json = excluded.tech_stack_json,
          stage1_readme_json = excluded.stage1_readme_json,
          stage2_verification_json = COALESCE(excluded.stage2_verification_json, projects.stage2_verification_json),
          updated_at = excluded.updated_at
        """,
        (
            record.project_id,
            record.source_id,
            record.name,
            record.display_locator,
            record.source.type,
            record.source.model_dump_json(),
            record.fingerprint.fingerprint_hash,
            record.fingerprint.model_dump_json(),
            record.index_status,
            record.primary_language,
            json.dumps(record.domains),
            json.dumps(record.tech_stack),
            record.stage1_readme.model_dump_json() if record.stage1_readme else None,
            record.stage2_verification.model_dump_json() if record.stage2_verification else None,
            now,
        ),
    )

    row = conn.execute(
        "SELECT project_id FROM projects WHERE display_locator = ?",
        (record.display_locator,),
    ).fetchone()
    pid = row["project_id"]

    if record.stage2_verification and record.stage2_verification.performed:
        conn.execute("DELETE FROM project_claims WHERE project_id = ?", (pid,))
        for claim in record.stage2_verification.claims_ledger:
            conn.execute(
                """
                INSERT INTO project_claims (claim_id, project_id, claim_text, claim_kind, origin, status, evidence_json, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    claim.claim_id,
                    pid,
                    claim.claim_text,
                    claim.claim_kind,
                    claim.origin,
                    claim.status,
                    json.dumps([e.model_dump() for e in claim.evidence]),
                    claim.notes,
                ),
            )

    conn.execute("DELETE FROM project_bullets WHERE project_id = ? AND pinned = 0", (pid,))
    for blt in record.stage3_bullets:
        conn.execute(
            """
            INSERT INTO project_bullets (
              bullet_id, project_id, text, domain_tags_json, metrics_json,
              tech_keywords_json, evidence_claim_ids_json, verification_tier, pinned, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                blt.bullet_id,
                pid,
                blt.text,
                json.dumps(blt.domain_tags),
                json.dumps(blt.metrics_mentioned),
                json.dumps(blt.tech_keywords),
                json.dumps(blt.evidence_claim_ids),
                blt.verification_tier,
                1 if blt.pinned else 0,
                now,
            ),
        )
    sync_project_fts(conn, pid)


async def scan_all_sources(
    force_full: bool = False,
    deep_verify: bool = True,
    on_progress: ProgressFn = None,
) -> dict[str, int]:
    """Discover GitHub + local repos, skip unchanged fingerprints, index new/changed projects."""
    with get_conn() as conn:
        rows = conn.execute("SELECT source_id, source_type, config_json FROM data_sources").fetchall()
        existing_rows = conn.execute("SELECT project_id, display_locator, fingerprint_hash, index_status FROM projects").fetchall()

    existing_map = {r["display_locator"]: dict(r) for r in existing_rows}
    gh_cfg: Optional[tuple[str, GitHubSourceConfig]] = None
    local_roots: list[LocalDirectoryEntry] = []

    for r in rows:
        cfg = json.loads(r["config_json"])
        if r["source_type"] == "github":
            gh_model = GitHubSourceConfig.model_validate(cfg)
            if gh_model.connected:
                gh_cfg = (r["source_id"], gh_model)
        elif r["source_type"] == "local_directory":
            local_roots.append(LocalDirectoryEntry.model_validate(cfg))

    tasks: list[tuple[str, dict]] = []
    if gh_cfg:
        source_id, model = gh_cfg
        connector = GitHubReadOnlyConnector()
        gh_repos = await connector.list_repositories(
            username=model.username,
            include_private=model.include_private,
            include_forks=model.include_forks,
        )
        for repo in gh_repos:
            tasks.append(("github", {"source_id": source_id, "connector": connector, "repo": repo}))

    for root_entry in local_roots:
        _, repo_paths = discover_local_repos(root_entry.canonical_path, root_entry.ignore_globs)
        with get_conn() as conn:
            root_entry.discovered_repo_count = len(repo_paths)
            root_entry.last_scanned_at = utc_now_iso()
            conn.execute(
                "UPDATE data_sources SET config_json = ?, last_verified_at = ? WHERE source_id = ?",
                (root_entry.model_dump_json(), utc_now_iso(), root_entry.id),
            )
        for rp in repo_paths:
            tasks.append(("local", {"source_id": root_entry.id, "root_entry": root_entry, "repo_path": rp}))

    total = len(tasks)
    scanned = 0
    skipped = 0
    errors = 0

    for idx, (kind, ctx) in enumerate(tasks, start=1):
        pct = int((idx - 1) / max(total, 1) * 90) + 5
        try:
            if kind == "local":
                rp: Path = ctx["repo_path"]
                root_entry: LocalDirectoryEntry = ctx["root_entry"]
                locator = make_display_locator(rp, root_entry)
                fp_raw = compute_local_fingerprint(rp, root_entry.canonical_path, root_entry.ignore_globs)
                existing = existing_map.get(locator)
                if not force_full and existing and existing["fingerprint_hash"] == fp_raw["fingerprint_hash"]:
                    skipped += 1
                    continue

                if on_progress:
                    await on_progress("stage1_readme", pct, rp.name, f"Scanning README & manifests ({idx}/{total})")

                all_files = list_local_repo_files(rp, root_entry.canonical_path, root_entry.ignore_globs)
                readme_path = find_readme_path(all_files)
                readme_text = read_local_repo_file(rp, readme_path, root_entry.canonical_path) if readme_path else ""
                manifests = detect_manifests(all_files)
                manifest_contents = {
                    m: read_local_repo_file(rp, m, root_entry.canonical_path, max_bytes=16 * 1024) or ""
                    for m in manifests[:6]
                }
                stage1, tech_stack, domains = await scan_stage1_readme(
                    rp.name, readme_text or "", manifests, manifest_contents, all_files
                )

                stage2: Optional[Stage2Verification] = None
                if deep_verify or not stage1.has_readme:
                    if on_progress:
                        await on_progress("stage2_code_verify", pct + 2, rp.name, "Running read-only AST & code verification")
                    stage2 = await run_stage2_code_verification(
                        rp.name,
                        all_files,
                        stage1,
                        read_file_fn=lambda rel, _rp=rp, _root=root_entry.canonical_path: read_local_repo_file(_rp, rel, _root),
                    )

                bullets = await generate_domain_bullets(
                    rp.name, domains, tech_stack, stage1, stage2, manifest_contents=manifest_contents
                )
                record = ProjectIndexRecord(
                    project_id=existing["project_id"] if existing else new_id("prj"),
                    source_id=ctx["source_id"],
                    name=rp.name,
                    display_locator=locator,
                    source=ProjectSource(type="local", local_root_id=root_entry.id, local_path=str(rp)),
                    fingerprint=ProjectFingerprint(
                        method=fp_raw["method"],  # type: ignore[arg-type]
                        commit_sha=fp_raw["commit_sha"],
                        merkle_hash=fp_raw["merkle_hash"],
                        fingerprint_hash=fp_raw["fingerprint_hash"] or "",
                        last_checked_at=utc_now_iso(),
                    ),
                    index_status="code_verified" if (stage2 and stage2.performed) else "readme_scanned",
                    primary_language=tech_stack[0] if tech_stack else None,
                    tech_stack=tech_stack,
                    domains=domains,
                    stage1_readme=stage1,
                    stage2_verification=stage2,
                    stage3_bullets=bullets,
                    updated_at=utc_now_iso(),
                )
                with get_conn() as conn:
                    _upsert_project(conn, record)
                scanned += 1

            else:
                repo = ctx["repo"]
                connector: GitHubReadOnlyConnector = ctx["connector"]
                full_name = repo["repo_full_name"]
                branch = repo["default_branch"]
                locator = f"github.com/{full_name}"
                fp_raw = await connector.get_fingerprint(full_name, branch)
                existing = existing_map.get(locator)
                if not force_full and existing and existing["fingerprint_hash"] == fp_raw["fingerprint_hash"]:
                    skipped += 1
                    continue

                if on_progress:
                    await on_progress("stage1_readme", pct, repo["name"], f"Scanning GitHub README ({idx}/{total})")

                all_files, _ = await connector.get_tree(full_name, fp_raw["tree_sha"] or branch)
                readme_path = find_readme_path(all_files)
                readme_text = (await connector.read_file(full_name, readme_path, ref=branch)) if readme_path else ""
                manifests = detect_manifests(all_files)
                manifest_contents = {}
                for m in manifests[:5]:
                    content = await connector.read_file(full_name, m, ref=branch, max_bytes=16 * 1024)
                    if content:
                        manifest_contents[m] = content

                stage1, tech_stack, domains = await scan_stage1_readme(
                    repo["name"], readme_text or repo.get("description", ""), manifests, manifest_contents, all_files
                )
                if repo.get("language") and repo["language"] not in tech_stack:
                    tech_stack.insert(0, repo["language"])

                stage2_gh: Optional[Stage2Verification] = None
                if deep_verify or not stage1.has_readme:
                    if on_progress:
                        await on_progress("stage2_code_verify", pct + 2, repo["name"], "Running read-only GitHub AST verification")
                    gh_code_candidates = [
                        p for p in all_files
                        if detect_language(p) is not None
                        and not any(skip in p.lower() for skip in ("node_modules/", "vendor/", "dist/", "build/", ".min.", "migrations/"))
                    ]
                    # Prioritize core source, tests, and CI workflows within a 10-file API budget
                    gh_code_candidates.sort(
                        key=lambda p: (
                            0 if any(k in p.lower() for k in ("main.", "server.", "app.", "router", "core", "engine", "pipeline", ".github/workflows/")) else 1,
                            p.count("/"),
                            len(p),
                        )
                    )
                    fetched_gh_files: dict[str, Optional[str]] = {}
                    for path in gh_code_candidates[:10]:
                        fetched_gh_files[path] = await connector.read_file(full_name, path, ref=branch, max_bytes=32 * 1024)
                    if any(fetched_gh_files.values()):
                        stage2_gh = await run_stage2_code_verification(
                            repo["name"],
                            all_files,
                            stage1,
                            read_file_fn=lambda rel, _cache=fetched_gh_files: _cache.get(rel),
                        )

                bullets = await generate_domain_bullets(
                    repo["name"], domains, tech_stack, stage1, stage2_gh, manifest_contents=manifest_contents
                )
                record = ProjectIndexRecord(
                    project_id=existing["project_id"] if existing else new_id("prj"),
                    source_id=ctx["source_id"],
                    name=repo["name"],
                    display_locator=locator,
                    source=ProjectSource(
                        type="github",
                        repo_full_name=full_name,
                        default_branch=branch,
                        repo_url=repo.get("html_url"),
                    ),
                    fingerprint=ProjectFingerprint(
                        method="github_commit_sha",
                        commit_sha=fp_raw["commit_sha"],
                        tree_sha=fp_raw["tree_sha"],
                        fingerprint_hash=fp_raw["fingerprint_hash"],
                        last_checked_at=utc_now_iso(),
                    ),
                    index_status="code_verified" if (stage2_gh and stage2_gh.performed) else "readme_scanned",
                    primary_language=repo.get("language") or (tech_stack[0] if tech_stack else None),
                    tech_stack=tech_stack,
                    domains=domains,
                    stage1_readme=stage1,
                    stage2_verification=stage2_gh,
                    stage3_bullets=bullets,
                    updated_at=utc_now_iso(),
                )
                with get_conn() as conn:
                    _upsert_project(conn, record)
                scanned += 1
        except Exception:
            errors += 1

    return {"total": total, "scanned": scanned, "skipped": skipped, "errors": errors}


async def deep_verify_single_project(
    project_id: str,
    on_progress: Optional[Callable[[str, int, str], Awaitable[None]]] = None,
) -> ProjectIndexRecord:
    """Run Stage 2 deep code verification + refresh Stage 3 bullets for one indexed project."""
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM projects WHERE project_id = ?", (project_id,)).fetchone()
        if not row:
            raise ValueError(f"Project not found: {project_id}")
        source = ProjectSource.model_validate_json(row["source_json"])
        fp = ProjectFingerprint.model_validate_json(row["fingerprint_json"])
        stage1_json = row["stage1_readme_json"]
        domains = json.loads(row["domains_json"] or "[]")
        tech_stack = json.loads(row["tech_stack_json"] or "[]")
        name = row["name"]
        locator = row["display_locator"]
        source_id = row["source_id"]

    from backend.models.projects import Stage1Readme

    stage1 = Stage1Readme.model_validate_json(stage1_json) if stage1_json else Stage1Readme()

    if on_progress:
        await on_progress("fetching_files", 20, f"Reading source files for {name}")

    if source.type == "local" and source.local_path and source.local_root_id:
        with get_conn() as conn:
            srow = conn.execute("SELECT config_json FROM data_sources WHERE source_id = ?", (source.local_root_id,)).fetchone()
        if not srow:
            raise ValueError("Parent local directory source is no longer registered.")
        root_entry = LocalDirectoryEntry.model_validate_json(srow["config_json"])
        rp = Path(source.local_path)
        all_files = list_local_repo_files(rp, root_entry.canonical_path, root_entry.ignore_globs)
        if on_progress:
            await on_progress("stage2_code_verify", 50, "Running read-only AST & claim verification")
        stage2 = await run_stage2_code_verification(
            name,
            all_files,
            stage1,
            read_file_fn=lambda rel: read_local_repo_file(rp, rel, root_entry.canonical_path),
        )
    elif source.type == "github" and source.repo_full_name:
        connector = GitHubReadOnlyConnector()
        all_files, _ = await connector.get_tree(source.repo_full_name, fp.tree_sha or source.default_branch or "main")
        fetched_cache: dict[str, Optional[str]] = {}
        code_candidates = [p for p in all_files if detect_language(p) is not None][:20]
        for path in code_candidates[:12]:
            fetched_cache[path] = await connector.read_file(source.repo_full_name, path, ref=source.default_branch, max_bytes=32 * 1024)
        if on_progress:
            await on_progress("stage2_code_verify", 50, "Running read-only AST & claim verification")
        stage2 = await run_stage2_code_verification(
            name,
            all_files,
            stage1,
            read_file_fn=lambda rel: fetched_cache.get(rel),
        )
    else:
        raise ValueError("Project source cannot be deep-verified.")

    if on_progress:
        await on_progress("stage3_bullets", 78, "Generating & critiquing domain-tagged bullets")
    bullets = await generate_domain_bullets(name, domains, tech_stack, stage1, stage2)
    if on_progress:
        await on_progress("saving", 95, "Updating Projects DB")
    record = ProjectIndexRecord(
        project_id=project_id,
        source_id=source_id,
        name=name,
        display_locator=locator,
        source=source,
        fingerprint=fp,
        index_status="code_verified",
        primary_language=tech_stack[0] if tech_stack else None,
        tech_stack=tech_stack,
        domains=domains,
        stage1_readme=stage1,
        stage2_verification=stage2,
        stage3_bullets=bullets,
        updated_at=utc_now_iso(),
    )
    with get_conn() as conn:
        _upsert_project(conn, record)
    return record
