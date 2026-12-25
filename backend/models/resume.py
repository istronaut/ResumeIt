"""Canonical Pydantic models for Module 3 (Assembly, Templates, Compiler, Agent, Archive)."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

from .common import SCHEMA_VERSION, new_id, utc_now_iso


class ScoreBreakdown(BaseModel):
    domain_overlap: float = 0.0
    skill_keyword_match: float = 0.0
    verification_quality: float = 0.0
    metric_alignment: float = 0.0


class ProjectDecision(BaseModel):
    project_id: str
    name: str
    score: float = 0.0
    score_breakdown: ScoreBreakdown = Field(default_factory=ScoreBreakdown)
    status: Literal["included", "ready", "filtered_out"] = "ready"
    selected_bullet_ids: list[str] = Field(default_factory=list)
    matched_domains: list[str] = Field(default_factory=list)
    reason: str = ""
    user_override: Optional[Literal["include", "exclude"]] = None


class SimpleDecision(BaseModel):
    id: str
    title: str = ""
    category: str = ""
    status: Literal["included", "ready", "filtered_out"] = "ready"
    score: float = 0.0
    reason: str = ""


class CanonicalProjectEntry(BaseModel):
    project_id: str
    name: str
    tech_stack_line: str = ""
    locator_display: str = ""
    bullets: list[str] = Field(default_factory=list)


class CanonicalCredentialEntry(BaseModel):
    id: str
    label: str
    title: str
    text: str


class CanonicalSkillGroup(BaseModel):
    category: str
    items: list[str] = Field(default_factory=list)


class CanonicalResumeContent(BaseModel):
    header: dict[str, Any] = Field(default_factory=dict)
    education: list[dict[str, Any]] = Field(default_factory=list)
    experience: list[dict[str, Any]] = Field(default_factory=list)
    projects: list[CanonicalProjectEntry] = Field(default_factory=list)
    credentials_and_achievements: list[CanonicalCredentialEntry] = Field(default_factory=list)
    skills_grouped: list[CanonicalSkillGroup] = Field(default_factory=list)


class CrossValidationSelection(BaseModel):
    schema_version: str = SCHEMA_VERSION
    jd_id: Optional[str] = None
    requirements_updated_at: Optional[str] = None
    project_decisions: list[ProjectDecision] = Field(default_factory=list)
    achievement_decisions: list[SimpleDecision] = Field(default_factory=list)
    credential_decisions: list[SimpleDecision] = Field(default_factory=list)
    canonical_content: CanonicalResumeContent = Field(default_factory=CanonicalResumeContent)


class TemplateSlot(BaseModel):
    section: str
    start_marker: str = ""
    end_marker: str = ""
    macro_example: str = ""


class LatexTemplateManifest(BaseModel):
    schema_version: str = SCHEMA_VERSION
    template_id: str = Field(default_factory=lambda: new_id("tpl"))
    name: str
    filename: str
    origin: Literal["builtin", "uploaded"] = "builtin"
    is_default: bool = False
    engine: Literal["pdflatex", "xelatex", "lualatex"] = "pdflatex"
    render_mode: Literal["jinja_structured", "llm_slot_mapped"] = "jinja_structured"
    required_packages: list[str] = Field(default_factory=list)
    supported_sections: list[str] = Field(default_factory=list)
    slot_schema: Optional[list[TemplateSlot]] = None
    paper_size: str = "letterpaper"
    created_at: str = Field(default_factory=utc_now_iso)


class CompilationLogError(BaseModel):
    line: Optional[int] = None
    message: str
    context: str = ""


class CompilationResult(BaseModel):
    status: Literal["success", "error", "timeout"] = "success"
    engine_used: str = "pdflatex"
    duration_ms: int = 0
    page_count: int = 0
    overfull_hbox_count: int = 0
    underfull_hbox_count: int = 0
    pdf_url: Optional[str] = None
    pdf_path: Optional[str] = None
    log_errors: list[CompilationLogError] = Field(default_factory=list)
    log_warnings: list[str] = Field(default_factory=list)


class JDSnapshot(BaseModel):
    source_url: Optional[str] = None
    source_filename: Optional[str] = None
    company_name: str = ""
    role_title: str = ""
    raw_text: str = ""
    requirements_md: str = ""
    research_dossier: Optional[dict[str, Any]] = None


class ResumeVersionSnapshot(BaseModel):
    version_id: str = Field(default_factory=lambda: new_id("ver"))
    version_label: str = "v1.0"
    parent_version_id: Optional[str] = None
    origin: Literal["assembly", "manual_edit", "agent_patch", "template_switch", "auto_fit"] = "assembly"
    template_id: str
    template_name: Optional[str] = None
    latex_source: str
    latex_dirty_manual_edit: bool = False
    selection_snapshot: CrossValidationSelection = Field(default_factory=CrossValidationSelection)
    jd_snapshot: JDSnapshot = Field(default_factory=JDSnapshot)
    compilation: Optional[CompilationResult] = None
    created_at: str = Field(default_factory=utc_now_iso)


class ResumeBuildRecord(BaseModel):
    schema_version: str = SCHEMA_VERSION
    resume_id: str = Field(default_factory=lambda: new_id("rsm"))
    title: str
    company_name: str = ""
    role_title: str = ""
    jd_id: Optional[str] = None
    current_version_id: Optional[str] = None
    current_version_label: str = "v1.0"
    active_version: Optional[ResumeVersionSnapshot] = None
    versions_summary: list[dict[str, Any]] = Field(default_factory=list)


class AgentToolTrace(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    summary: str = ""


class AgentDiffProposal(BaseModel):
    proposal_id: str = Field(default_factory=lambda: new_id("prp"))
    base_version_id: str
    title: str = "Proposed LaTeX diff"
    verified_source_labels: list[str] = Field(default_factory=list)
    summary: str
    unified_diff: str
    proposed_latex_source: str
    dry_run_compile: dict[str, Any] = Field(default_factory=dict)
    grounding_warnings: list[str] = Field(default_factory=list)
    status: Literal["pending", "applied", "dismissed", "superseded"] = "pending"


class AgentChatTurn(BaseModel):
    schema_version: str = SCHEMA_VERSION
    message_id: str = Field(default_factory=lambda: new_id("msg"))
    resume_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    tool_trace: list[AgentToolTrace] = Field(default_factory=list)
    proposal: Optional[AgentDiffProposal] = None
    created_at: str = Field(default_factory=utc_now_iso)
