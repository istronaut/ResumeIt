"""Canonical Pydantic models for Module 1 (JD Parsing, Research, requirements.md)."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

from .common import SCHEMA_VERSION, new_id, utc_now_iso


class ParsedJD(BaseModel):
    schema_version: str = SCHEMA_VERSION
    jd_id: str = Field(default_factory=lambda: new_id("jd"))
    input_mode: Literal["pdf", "url", "raw_text", "url_and_text", "pdf_and_text"] = "raw_text"
    source_url: Optional[str] = None
    source_filename: Optional[str] = None
    raw_text: str = ""
    raw_text_hash: str = ""
    company_name: str = ""
    company_domain: Optional[str] = None
    role_title: str = ""
    seniority: Literal["intern", "junior", "mid", "senior", "staff", "lead", "unknown"] = "unknown"
    location: Optional[str] = None
    summary: str = ""
    key_takeaways: list[str] = Field(default_factory=list)
    target_domains: list[str] = Field(default_factory=list)
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    emphasized_metrics: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    excluded_signals: list[str] = Field(default_factory=list)
    extracted_tags: list[str] = Field(default_factory=list)
    parse_warnings: list[str] = Field(default_factory=list)
    parsed_at: str = Field(default_factory=utc_now_iso)


class ResearchSource(BaseModel):
    source_id: str
    url: str
    display_url: str
    title: str
    source_type: Literal["engineering_blog", "official_docs", "careers_page", "article", "other"] = "article"
    fetched_at: str = Field(default_factory=utc_now_iso)
    content_hash: str = ""
    retrieved_excerpt: str = ""


class VerifiedClaim(BaseModel):
    claim_id: str = Field(default_factory=lambda: new_id("rc"))
    claim_text: str
    source_id: str
    source_display: str = ""
    source_url: str = ""
    exact_quote: str
    quote_verified: bool = False
    confidence: Literal["high", "medium", "low"] = "medium"


class CompanyResearchDossier(BaseModel):
    schema_version: str = SCHEMA_VERSION
    research_id: str = Field(default_factory=lambda: new_id("res"))
    jd_id: str
    company_name: str
    company_domain: Optional[str] = None
    grounding_status: Literal["verified", "partially_verified", "insufficient_verified_data"] = "insufficient_verified_data"
    search_provider_used: str = "none"
    sources: list[ResearchSource] = Field(default_factory=list)
    what_they_prefer: list[VerifiedClaim] = Field(default_factory=list)
    why_they_prefer_it: list[VerifiedClaim] = Field(default_factory=list)
    profiles_that_succeed: list[VerifiedClaim] = Field(default_factory=list)
    omitted_unverified_claims_count: int = 0
    notes: Optional[str] = None
    cache_expires_at: str = ""
    generated_at: str = Field(default_factory=utc_now_iso)


class RecommendedFormat(BaseModel):
    max_pages: int = 1
    style: str = "ATS LaTeX"
    suggested_templates: list[str] = Field(default_factory=lambda: ["tpl_jakes_resume", "tpl_deedy_minimal"])


class DomainRequirement(BaseModel):
    label: str
    domains: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    required: bool = True
    weight: float = 0.25


class ExclusionRule(BaseModel):
    label: str
    match_domains_only: list[str] = Field(default_factory=list)
    rule_type: Literal["domain_only", "require_code_verified", "keyword_exclude", "custom"] = "custom"


class RequirementsSpec(BaseModel):
    schema_version: str = SCHEMA_VERSION
    jd_id: str
    research_id: Optional[str] = None
    target_header: str = ""
    recommended_format: RecommendedFormat = Field(default_factory=RecommendedFormat)
    must_include_domains: list[DomainRequirement] = Field(default_factory=list)
    evidence_and_metrics: list[str] = Field(default_factory=list)
    preferred_credentials: list[str] = Field(default_factory=list)
    exclude_from_assembly: list[ExclusionRule] = Field(default_factory=list)
    criteria_count: int = 0
    user_edited: bool = False
    rendered_markdown: str = ""
    updated_at: str = Field(default_factory=utc_now_iso)
