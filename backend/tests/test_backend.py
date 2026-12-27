"""Comprehensive backend verification suite for ResumeIt."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.connectors.local_ro import compute_local_fingerprint, discover_local_repos
from backend.db.database import init_db
from backend.models.jd_research import CompanyResearchDossier, ResearchSource, VerifiedClaim
from backend.models.profile import (
    AchievementItem,
    ContactInfo,
    CredentialItem,
    EducationItem,
    SkillsGroup,
    UserProfile,
)
from backend.models.projects import ProjectBullet, ProjectFingerprint, ProjectIndexRecord, ProjectSource
from backend.modules.m1_jd_research.parser import parse_jd
from backend.modules.m1_jd_research.requirements_compiler import compile_requirements, parse_edited_markdown
from backend.modules.m1_jd_research.verifier import verify_dossier
from backend.modules.m2_project_index.ast_indexer import index_file_ast
from backend.modules.m3_assembly.latex_compiler import compile_latex_sandboxed
from backend.modules.m3_assembly.latex_renderer import escape_latex, render_jinja_template
from backend.modules.m3_assembly.selector import build_cross_validation_selection
from backend.security.http_guard import ReadOnlyGitHubClient, ReadOnlyViolationError, UnsafeUrlError, validate_public_url
from backend.security.path_guard import PathSecurityError, is_secret_file, safe_read_text, validate_allowlist_root
from backend.security.secret_scrubber import scrub_secrets


def _sample_profile() -> UserProfile:
    return UserProfile(
        contact=ContactInfo(
            full_name="Aarav Mehta",
            location="San Francisco, CA",
            email="aarav.mehta@pm.me",
            phone="+1 (415) 890-4120",
            github="https://github.com/aaravmehta",
            linkedin="https://linkedin.com/in/aaravmehta",
        ),
        education=[
            EducationItem(
                institution="University of California, Berkeley",
                degree="B.S. in Electrical Engineering & Computer Sciences",
                location="Berkeley, CA",
                gpa="3.92/4.00",
                start_date="2020-08",
                end_date="2024-05",
                highlights=["Regents' & Chancellor's Scholar", "Coursework: Distributed Systems, OS"],
            )
        ],
        achievements=[
            AchievementItem(
                category="scholastic",
                title="Regents' & Chancellor's Scholar",
                description="Top 1% incoming engineering cohort (2020-2024).",
            ),
            AchievementItem(
                category="hackathon",
                title="1st Place — ETHGlobal Systems Track",
                description="Deterministic state-sync verifier built in Rust (2025).",
                domain_tags=["Backend", "Systems"],
            ),
        ],
        credentials=[
            CredentialItem(
                type="patent",
                title="US Patent App. 18/412,908",
                description="Zero-copy shared-memory ring buffer for telemetry (2025).",
                domain_tags=["Backend", "Systems"],
            ),
        ],
        skills=SkillsGroup(
            languages=["Go", "Rust", "C++", "Python", "SQL"],
            infrastructure=["Kubernetes", "gRPC", "RocksDB", "Prometheus", "GitHub Actions"],
        ),
    )


def _sample_projects() -> list[ProjectIndexRecord]:
    return [
        ProjectIndexRecord(
            name="raft-kv-store",
            display_locator="github.com/aaravmehta/raft-kv",
            source=ProjectSource(type="github", repo_full_name="aaravmehta/raft-kv"),
            fingerprint=ProjectFingerprint(method="github_commit_sha", fingerprint_hash="abc"),
            index_status="code_verified",
            tech_stack=["Go", "gRPC", "RocksDB"],
            domains=["Backend", "Systems"],
            stage3_bullets=[
                ProjectBullet(
                    domain_tags=["Backend", "Systems"],
                    text="Implemented Raft consensus with leader election & log compaction (4.2ms p99 write latency; 99.94% pass rate).",
                    metrics_mentioned=["4.2ms p99", "99.94%"],
                    verification_tier="code_verified_with_readme_metric",
                )
            ],
        ),
        ProjectIndexRecord(
            name="ui-demo-cards",
            display_locator="local/web/ui-demo-cards",
            source=ProjectSource(type="local", local_path="/tmp/ui-demo-cards"),
            fingerprint=ProjectFingerprint(method="local_merkle_hash", fingerprint_hash="def"),
            index_status="readme_scanned",
            tech_stack=["React", "CSS"],
            domains=["Frontend"],
            stage3_bullets=[
                ProjectBullet(
                    domain_tags=["Frontend"],
                    text="Built animated card gallery demo in React.",
                    verification_tier="readme_only",
                )
            ],
        ),
    ]


def test_path_guard_and_symlink_escape(tmp_path: Path):
    allowed = tmp_path / "repos"
    allowed.mkdir()
    outside = tmp_path / "outside_secret.txt"
    outside.write_text("TOP SECRET", encoding="utf-8")
    evil_link = allowed / "escape.txt"
    os.symlink(outside, evil_link)

    canon = validate_allowlist_root(str(allowed))
    with pytest.raises(PathSecurityError):
        safe_read_text(evil_link, canon)
    with pytest.raises(PathSecurityError):
        validate_allowlist_root("/")

    assert is_secret_file(".env") is True
    assert is_secret_file(".env.example") is False
    assert is_secret_file("keys/server.pem") is True
    assert is_secret_file(".git/config") is True
    assert is_secret_file("src/main.go") is False


def test_secret_scrubber():
    raw = "token = ghp_123456789012345678901234567890\napi_key = \"super_secret_value_999999\"\n"
    scrubbed, count = scrub_secrets(raw)
    assert count >= 2
    assert "ghp_1234567890" not in scrubbed
    assert "super_secret_value_999999" not in scrubbed


@pytest.mark.asyncio
async def test_readonly_github_client_blocks_writes():
    client = ReadOnlyGitHubClient(token="github_pat_fake")
    with pytest.raises(ReadOnlyViolationError):
        await client.request("POST", "/repos/a/b/issues")
    with pytest.raises(ReadOnlyViolationError):
        await client.request("DELETE", "/repos/a/b")


def test_ssrf_blocks_localhost():
    with pytest.raises(UnsafeUrlError):
        validate_public_url("http://127.0.0.1:8000/api/health")
    with pytest.raises(UnsafeUrlError):
        validate_public_url("file:///etc/passwd")


def test_module1_deterministic_quote_verifier():
    dossier = CompanyResearchDossier(
        jd_id="jd_1",
        company_name="Stripe",
        sources=[
            ResearchSource(
                source_id="web_01",
                url="https://stripe.com/blog/engineering",
                display_url="stripe.com/blog/engineering",
                title="Stripe Engineering",
                retrieved_excerpt="Our teams measure tail latency (p99) and run fault-injection exercises before rollouts.",
            )
        ],
        what_they_prefer=[
            VerifiedClaim(
                claim_text="Measures p99 tail latency and fault injection.",
                source_id="web_01",
                exact_quote="teams measure tail latency (p99) and run fault-injection exercises",
            ),
            VerifiedClaim(
                claim_text="Hallucinated claim with fake quote.",
                source_id="web_01",
                exact_quote="stripe mandates 500 microservices in cobol",
            ),
            VerifiedClaim(
                claim_text="Hallucinated claim citing unfetched source.",
                source_id="web_99",
                exact_quote="teams measure tail latency",
            ),
        ],
    )
    out = verify_dossier(dossier, {"web_01": dossier.sources[0].retrieved_excerpt})
    assert len(out.what_they_prefer) == 1
    assert out.what_they_prefer[0].quote_verified is True
    assert out.omitted_unverified_claims_count == 2
    assert out.grounding_status == "partially_verified"


def test_module2_fingerprint_and_ast_indexer(tmp_path: Path):
    repo = tmp_path / "sample_go"
    repo.mkdir()
    (repo / "go.mod").write_text("module example.com/sample\n", encoding="utf-8")
    go_file = repo / "election.go"
    go_file.write_text("package raft\n\ntype Node struct{}\nfunc (n *Node) RequestVote() error { return nil }\n", encoding="utf-8")

    mode, repos = discover_local_repos(str(tmp_path))
    assert mode == "parent_directory_repos"
    assert repo in repos

    fp1 = compute_local_fingerprint(repo, str(tmp_path), [])
    fp2 = compute_local_fingerprint(repo, str(tmp_path), [])
    assert fp1["fingerprint_hash"] == fp2["fingerprint_hash"]

    ast = index_file_ast("election.go", go_file.read_text(encoding="utf-8"))
    assert ast is not None
    assert any(s.name == "RequestVote" for s in ast.symbols)


def test_latex_escape_and_write18_blocked():
    escaped = escape_latex("Latency 99.94% & $1,800 _key_ #1 ~ ^ {a}")
    assert r"\%" in escaped and r"\&" in escaped and r"\$" in escaped and r"\_" in escaped

    evil_tex = r"\documentclass{article}\begin{document}\immediate\write18{id}\end{document}"
    res = compile_latex_sandboxed(evil_tex)
    assert res.status == "error"
    assert any("unsafe" in e.message.lower() for e in res.log_errors)


@pytest.mark.parametrize("tpl_name", ["jakes-resume.tex", "deedy-minimal.tex", "academic-systems.tex"])
def test_all_builtin_templates_compile_to_one_page_pdf(tpl_name: str, tmp_path: Path):
    tpl_path = Path(__file__).resolve().parent.parent / "storage" / "templates" / tpl_name
    assert tpl_path.exists()

    profile = _sample_profile()
    projects = _sample_projects()
    selection = build_cross_validation_selection(projects=projects, profile=profile)
    tex = render_jinja_template(tpl_path.read_text(encoding="utf-8"), selection.canonical_content)
    pdf_out = tmp_path / f"{tpl_name}.pdf"
    res = compile_latex_sandboxed(tex, engine="pdflatex", output_pdf_path=pdf_out)

    assert res.status == "success", f"{tpl_name} failed: {res.log_errors}"
    assert res.page_count == 1
    assert pdf_out.exists() and pdf_out.stat().st_size > 1000


@pytest.mark.asyncio
async def test_cross_validation_excludes_frontend_only_and_api_roundtrip(tmp_path: Path, monkeypatch):
    import backend.config as cfg
    import backend.db.database as dbmod

    test_db = tmp_path / "test_resumeit.db"
    monkeypatch.setattr(cfg, "DB_PATH", test_db)
    monkeypatch.setattr(dbmod, "DB_PATH", test_db)
    init_db(test_db)

    parsed = await parse_jd(
        raw_text=(
            "Role: Senior Software Engineer, Core Systems\n"
            "Company: Stripe\n"
            "We build distributed storage and consensus services in Go and Rust with p99 < 10ms SLAs."
        )
    )
    req_spec = compile_requirements(parsed)
    assert "requirements.md" not in req_spec.rendered_markdown  # clean header
    updated = parse_edited_markdown(req_spec.rendered_markdown + "\n- Extra metric rule\n", req_spec)
    assert updated.user_edited is True

    selection = build_cross_validation_selection(
        projects=_sample_projects(),
        profile=_sample_profile(),
        parsed_jd=parsed,
        req_spec=req_spec,
    )
    statuses = {d.name: d.status for d in selection.project_decisions}
    assert statuses["raft-kv-store"] == "included"
    assert statuses["ui-demo-cards"] == "filtered_out"

    # Full FastAPI smoke test
    from backend.main import app

    client = TestClient(app)
    assert client.get("/api/health").json() == {"status": "ok"}
    tpls = client.get("/api/templates").json()
    assert len(tpls) == 3

    saved_profile = client.put("/api/profile", json=_sample_profile().model_dump()).json()
    assert saved_profile["contact"]["full_name"] == "Aarav Mehta"

    jd_res = client.post(
        "/api/jds/parse",
        json={"raw_text": "Role: Systems Engineer\nCompany: Stripe\nGo, Rust, Kubernetes, p99 latency."},
    ).json()
    jd_id = jd_res["parsed_jd"]["jd_id"]

    resume = client.post("/api/resumes/assemble", json={"jd_id": jd_id}).json()
    rsm_id = resume["resume_id"]
    assert resume["active_version"]["compilation"]["status"] == "success"
    assert resume["active_version"]["compilation"]["page_count"] == 1

    pdf_resp = client.get(f"/api/resumes/{rsm_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"

    archive = client.get("/api/archive").json()
    assert any(a["resume_id"] == rsm_id for a in archive)


def test_manual_project_migration_crud_search_and_assembly(tmp_path: Path, monkeypatch):
    import sqlite3
    import backend.config as cfg
    import backend.db.database as dbmod

    test_db = tmp_path / "legacy_projects.db"
    # Simulate a pre-existing DB with the old CHECK (source_type IN ('github', 'local'))
    conn = sqlite3.connect(str(test_db))
    conn.execute(
        """
        CREATE TABLE projects (
          project_id TEXT PRIMARY KEY,
          source_id TEXT,
          name TEXT NOT NULL,
          display_locator TEXT NOT NULL UNIQUE,
          source_type TEXT NOT NULL CHECK (source_type IN ('github', 'local')),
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
        )
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(cfg, "DB_PATH", test_db)
    monkeypatch.setattr(dbmod, "DB_PATH", test_db)
    init_db(test_db)

    from backend.main import app

    client = TestClient(app)
    created = client.post(
        "/api/projects",
        json={
            "name": "edge-wasm-router",
            "display_locator": "github.com/aaravmehta/edge-wasm",
            "summary": "Sandboxed HTTP request router executing tenant middleware in Wasmtime isolates.",
            "tech_stack": ["Rust", "Wasmtime", "Tokio"],
            "domains": ["Backend", "Systems"],
            "bullets": [
                {
                    "text": "Engineered a sandboxed HTTP router in Wasmtime with sub-350us cold-start instantiation.",
                    "domain_tags": ["Systems", "Backend"],
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    proj = created.json()
    pid = proj["project_id"]
    assert proj["index_status"] == "manual"
    assert proj["source"]["type"] == "manual"
    assert proj["stage3_bullets"][0]["verification_tier"] == "user_entered"

    # Search via FTS5 & filter by domain
    listed = client.get("/api/projects?q=wasmtime&domain=Systems").json()
    assert listed["counts"]["indexed"] == 1
    assert any(p["project_id"] == pid for p in listed["items"])

    # Update manual project
    updated = client.put(
        f"/api/projects/{pid}",
        json={
            "name": "edge-wasm-router",
            "display_locator": "github.com/aaravmehta/edge-wasm",
            "tech_stack": ["Rust", "Wasmtime", "Tokio", "GitHub Actions"],
            "domains": ["Backend", "Systems", "DevOps"],
            "bullets": [
                {
                    "text": "Engineered a sandboxed HTTP router in Wasmtime with sub-350us cold starts.",
                    "domain_tags": ["Systems"],
                },
                {
                    "text": "Configured GitHub Actions benchmarks to block PRs introducing >5% tail-latency regression.",
                    "domain_tags": ["DevOps"],
                },
            ],
        },
    )
    assert updated.status_code == 200
    assert len(updated.json()["stage3_bullets"]) == 2

    # Assemble resume including manual project and compile to 1-page PDF
    client.put("/api/profile", json=_sample_profile().model_dump())
    jd_res = client.post(
        "/api/jds/parse",
        json={"raw_text": "Role: Edge Systems Engineer\nCompany: Cloudflare\nRust, WebAssembly, CI/CD benchmarks."},
    ).json()
    rsm = client.post("/api/resumes/assemble", json={"jd_id": jd_res["parsed_jd"]["jd_id"]}).json()
    assert rsm["active_version"]["compilation"]["status"] == "success"
    assert rsm["active_version"]["compilation"]["page_count"] == 1
    assert "edge-wasm-router" in rsm["active_version"]["latex_source"]

    # Delete manual project
    deleted = client.delete(f"/api/projects/{pid}")
    assert deleted.status_code == 200
    assert client.get("/api/projects").json()["counts"]["total"] == 0


def test_template_preview_caching_rename_edit_and_delete(tmp_path: Path, monkeypatch):
    import time
    import backend.config as cfg
    import backend.db.database as dbmod
    import backend.routers.templates as tpl_router

    test_db = tmp_path / "tpl_test.db"
    previews_dir = tmp_path / "template_previews"
    templates_dir = tmp_path / "custom_templates"
    templates_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(cfg, "DB_PATH", test_db)
    monkeypatch.setattr(dbmod, "DB_PATH", test_db)
    monkeypatch.setattr(tpl_router, "TEMPLATE_PREVIEWS_DIR", previews_dir)
    monkeypatch.setattr(tpl_router, "TEMPLATES_DIR", templates_dir)
    init_db(test_db)

    from backend.main import app

    client = TestClient(app)

    # 1. Built-in preview generated once and reused on second request without recompiling
    p1 = client.get("/api/templates/tpl_jakes_resume/preview")
    assert p1.status_code == 200
    assert p1.headers["content-type"] == "application/pdf"
    pdf_file = previews_dir / "tpl_jakes_resume.pdf"
    assert pdf_file.exists()
    mtime_1 = pdf_file.stat().st_mtime_ns

    time.sleep(0.05)
    p2 = client.get("/api/templates/tpl_jakes_resume/preview")
    assert p2.status_code == 200
    assert pdf_file.stat().st_mtime_ns == mtime_1

    # 1b. Updating profile contact/socials/education regenerates cached preview with user's details
    prof = _sample_profile()
    prof.contact.full_name = "Ishaan Singh"
    prof.contact.portfolio = "https://ishaan.dev"
    prof.contact.leetcode = "https://leetcode.com/u/istronaut"
    client.put("/api/profile", json=prof.model_dump())
    time.sleep(0.05)
    p3 = client.get("/api/templates/tpl_jakes_resume/preview")
    assert p3.status_code == 200
    assert pdf_file.stat().st_mtime_ns != mtime_1
    from pypdf import PdfReader
    extracted_preview = "".join((pg.extract_text() or "") for pg in PdfReader(str(pdf_file)).pages)
    assert "Ishaan Singh" in extracted_preview
    assert "ishaan.dev" in extracted_preview
    assert "leetcode.com/u/istronaut" in extracted_preview

    # 2. Upload custom template -> generates preview immediately
    sample_tex = r"\documentclass{article}\begin{document}Hello Template v1\end{document}"
    up = client.post(
        "/api/templates/upload",
        data={"name": "Custom Minimal"},
        files={"file": ("custom.tex", sample_tex.encode("utf-8"), "application/x-tex")},
    )
    assert up.status_code == 200, up.text
    tid = up.json()["manifest"]["template_id"]
    hash_v1 = up.json()["preview_hash"]
    assert (previews_dir / f"{tid}.pdf").exists()

    # 3. Rename template
    ren = client.patch(f"/api/templates/{tid}", json={"name": "Custom Renamed"})
    assert ren.status_code == 200
    assert ren.json()["name"] == "Custom Renamed"

    # 4. Edit template source -> regenerates preview with new hash
    updated_tex = r"\documentclass{article}\begin{document}Hello Template v2\end{document}"
    upd = client.put(f"/api/templates/{tid}/source", json={"tex_source": updated_tex})
    assert upd.status_code == 200
    assert upd.json()["preview_hash"] != hash_v1
    assert upd.json()["compilation"]["status"] == "success"

    # 5. Delete uploaded template -> cleans up DB + cached preview
    dl = client.delete(f"/api/templates/{tid}")
    assert dl.status_code == 200
    assert not (previews_dir / f"{tid}.pdf").exists()


@pytest.mark.asyncio
async def test_code_first_discovery_and_rich_bullet_evidence(monkeypatch):
    from backend.llm.router import llm_router
    from backend.models.projects import ClaimedMetric, Stage1Readme
    from backend.modules.m2_project_index.bullet_generator import _build_evidence_context, find_banned_filler
    from backend.modules.m2_project_index.code_verifier import run_stage2_code_verification

    async def _no_llm():
        return False

    monkeypatch.setattr(llm_router, "has_any_provider", _no_llm)

    # Repo with empty README but real Go source + GitHub Actions CI workflow
    files = {
        "core/raft.go": "package core\n\ntype RaftNode struct{}\nfunc (r *RaftNode) CompactLog(idx int) error { return nil }\n",
        ".github/workflows/ci.yml": "name: Latency Regression Gate\non: [push]\njobs:\n  bench:\n    runs-on: ubuntu-latest\n",
    }
    stage1 = Stage1Readme(
        has_readme=False,
        summary="Sparse README repo.",
        manifests_found=["go.mod", ".github/workflows/ci.yml"],
        claimed_features=[],
        claimed_metrics=[ClaimedMetric(raw_text="4.2ms p99 write latency", metric_type="benchmark")],
    )
    stage2 = await run_stage2_code_verification(
        "raft-node",
        list(files.keys()),
        stage1,
        read_file_fn=lambda p: files.get(p),
    )
    assert stage2.performed is True
    assert any(c.origin == "ast_scan" and c.status == "verified" for c in stage2.claims_ledger)

    evidence_text, valid_ids = _build_evidence_context(
        stage1, stage2, manifest_contents={"go.mod": "module github.com/u/raft-node\ngo 1.23"}
    )
    assert len(valid_ids) >= 1
    assert "CompactLog" in evidence_text
    assert "core/raft.go" in evidence_text
    assert "4.2ms p99 write latency" in evidence_text
    assert "go.mod" in evidence_text

    assert "leveraged" in find_banned_filler("Leveraged Go to build a robust backend.")
    assert "robust" in find_banned_filler("Leveraged Go to build a robust backend.")
    assert find_banned_filler("Engineered a WAL-backed Raft log compactor in Go.") == []


def test_jd_parser_summary_and_pdf_preview(tmp_path: Path, monkeypatch):
    import backend.config as cfg
    import backend.db.database as dbmod
    import backend.modules.m1_jd_research.parser as jd_parser
    import backend.routers.jds as jds_router

    test_db = tmp_path / "jd_pdf_test.db"
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(cfg, "DB_PATH", test_db)
    monkeypatch.setattr(dbmod, "DB_PATH", test_db)
    monkeypatch.setattr(jd_parser, "UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr(jds_router, "UPLOADS_DIR", uploads_dir)
    init_db(test_db)

    # Compile a tiny real PDF containing a sample JD
    sample_jd_tex = (
        r"\documentclass{article}\begin{document}"
        r"Role: Senior Backend Engineer\\ Company: Stripe\\"
        r"Requirements: Go, Rust, Kubernetes, PostgreSQL, p99 latency under 10ms."
        r"\end{document}"
    )
    pdf_path = tmp_path / "stripe_jd.pdf"
    comp = compile_latex_sandboxed(sample_jd_tex, engine="pdflatex", output_pdf_path=pdf_path)
    assert comp.status == "success" and pdf_path.exists()

    from backend.main import app

    client = TestClient(app)

    # 1. Text parse returns summary + key_takeaways
    text_res = client.post(
        "/api/jds/parse",
        json={
            "raw_text": (
                "Role: Staff Systems Engineer\nCompany: Cloudflare\n"
                "Build low-latency edge proxies in Rust and Go with Kubernetes and Prometheus.\n"
                "Target p99 latency < 5ms."
            )
        },
    )
    assert text_res.status_code == 200, text_res.text
    parsed_text = text_res.json()["parsed_jd"]
    assert parsed_text["summary"]
    assert len(parsed_text["key_takeaways"]) >= 1

    # 2. PDF upload stores filename + file and GET /api/jds/{jd_id}/pdf streams it back
    up_res = client.post(
        "/api/jds/upload-pdf",
        files={"file": ("stripe_backend_jd.pdf", pdf_path.read_bytes(), "application/pdf")},
    )
    assert up_res.status_code == 200, up_res.text
    parsed_pdf = up_res.json()["parsed_jd"]
    jd_id = parsed_pdf["jd_id"]
    assert parsed_pdf["source_filename"] == "stripe_backend_jd.pdf"
    assert parsed_pdf["summary"]
    assert len(parsed_pdf["key_takeaways"]) >= 1

    pdf_get = client.get(f"/api/jds/{jd_id}/pdf")
    assert pdf_get.status_code == 200
    assert pdf_get.headers["content-type"] == "application/pdf"
    assert pdf_get.content.startswith(b"%PDF")

    # Non-existent JD PDF returns 404
    missing = client.get(f"/api/jds/{parsed_text['jd_id']}/pdf")
    assert missing.status_code == 404

