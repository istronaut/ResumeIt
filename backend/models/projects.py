"""Canonical Pydantic models for Module 2 (Projects DB / Knowledge Base)."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

from .common import SCHEMA_VERSION, new_id, utc_now_iso

CANONICAL_DOMAINS = ["Backend", "Frontend", "AI", "DevOps", "CI/CD", "Cloud", "Systems", "Data", "Game"]


class ProjectSource(BaseModel):
    type: Literal["github", "local", "manual"]
    repo_full_name: Optional[str] = None
    default_branch: Optional[str] = "main"
    local_root_id: Optional[str] = None
    local_path: Optional[str] = None
    repo_url: Optional[str] = None


class ProjectFingerprint(BaseModel):
    method: Literal["github_commit_sha", "local_git_sha", "local_merkle_hash", "manual_entry"]
    commit_sha: Optional[str] = None
    tree_sha: Optional[str] = None
    merkle_hash: Optional[str] = None
    fingerprint_hash: str
    last_checked_at: str = Field(default_factory=utc_now_iso)


class ClaimedMetric(BaseModel):
    raw_text: str
    metric_type: str = "general"


class Stage1Readme(BaseModel):
    has_readme: bool = False
    readme_hash: Optional[str] = None
    summary: str = ""
    manifests_found: list[str] = Field(default_factory=list)
    claimed_features: list[str] = Field(default_factory=list)
    claimed_metrics: list[ClaimedMetric] = Field(default_factory=list)
    scanned_at: str = Field(default_factory=utc_now_iso)


class FileInspected(BaseModel):
    path: str
    bytes_read: int = 0
    reason: str = ""


class CodeEvidenceRef(BaseModel):
    path: str
    start_line: int = 1
    end_line: int = 1
    symbol: Optional[str] = None
    snippet: str = ""


class ClaimLedgerEntry(BaseModel):
    claim_id: str = Field(default_factory=lambda: new_id("clm"))
    claim_text: str
    claim_kind: Literal["implementation", "metric", "technology", "testing", "cicd"] = "implementation"
    origin: Literal["readme", "manifest", "ast_scan"] = "readme"
    status: Literal["verified", "partially_verified", "unverified", "contradicted"] = "unverified"
    evidence: list[CodeEvidenceRef] = Field(default_factory=list)
    notes: str = ""


class Stage2Verification(BaseModel):
    performed: bool = False
    verification_method: str = "Not yet deep verified"
    ast_languages: list[str] = Field(default_factory=list)
    files_inspected: list[FileInspected] = Field(default_factory=list)
    claims_ledger: list[ClaimLedgerEntry] = Field(default_factory=list)
    missing_or_stubbed: list[str] = Field(default_factory=list)
    verified_at: Optional[str] = None


class ProjectBullet(BaseModel):
    bullet_id: str = Field(default_factory=lambda: new_id("blt"))
    domain_tags: list[str] = Field(default_factory=list)
    text: str
    metrics_mentioned: list[str] = Field(default_factory=list)
    tech_keywords: list[str] = Field(default_factory=list)
    evidence_claim_ids: list[str] = Field(default_factory=list)
    verification_tier: Literal[
        "code_verified",
        "code_verified_with_readme_metric",
        "readme_only",
        "user_entered",
        "unverified_blocked",
    ] = "readme_only"
    pinned: bool = False
    updated_at: str = Field(default_factory=utc_now_iso)


class ProjectIndexRecord(BaseModel):
    schema_version: str = SCHEMA_VERSION
    project_id: str = Field(default_factory=lambda: new_id("prj"))
    source_id: Optional[str] = None
    name: str
    display_locator: str
    source: ProjectSource
    fingerprint: ProjectFingerprint
    index_status: Literal["discovered", "readme_scanned", "code_verified", "manual", "stale", "error"] = "discovered"
    primary_language: Optional[str] = None
    languages: list[str] = Field(default_factory=list)
    tech_stack: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    stage1_readme: Optional[Stage1Readme] = None
    stage2_verification: Optional[Stage2Verification] = None
    stage3_bullets: list[ProjectBullet] = Field(default_factory=list)
    updated_at: str = Field(default_factory=utc_now_iso)
