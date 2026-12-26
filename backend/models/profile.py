"""Canonical Pydantic models for DataSourcesConfig and UserProfile."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

from .common import SCHEMA_VERSION, new_id, utc_now_iso

DEFAULT_IGNORE_GLOBS = [
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".next",
    ".git/objects",
    "vendor",
]


class GitHubSourceConfig(BaseModel):
    connected: bool = False
    auth_mode: Literal["fine_grained_pat", "classic_pat", "gh_cli", "none"] = "none"
    username: Optional[str] = None
    token_configured: bool = False
    token_last4: Optional[str] = None
    verified_scopes: list[str] = Field(default_factory=list)
    write_access_detected: bool = False
    read_only_warning: Optional[str] = None
    include_private: bool = False
    include_forks: bool = False
    last_verified_at: Optional[str] = None


class LocalDirectoryEntry(BaseModel):
    id: str = Field(default_factory=lambda: new_id("src"))
    label: str
    path: str
    canonical_path: str
    discovery_mode: Literal["single_repo", "parent_directory_repos"] = "parent_directory_repos"
    read_only_enforced: bool = True
    ignore_globs: list[str] = Field(default_factory=lambda: list(DEFAULT_IGNORE_GLOBS))
    discovered_repo_count: int = 0
    last_scanned_at: Optional[str] = None


class DataSourcesConfig(BaseModel):
    schema_version: str = SCHEMA_VERSION
    github: GitHubSourceConfig = Field(default_factory=GitHubSourceConfig)
    local_directories: list[LocalDirectoryEntry] = Field(default_factory=list)


class SocialLink(BaseModel):
    label: str
    url: str


class ContactInfo(BaseModel):
    full_name: str = ""
    location: str = ""
    email: str = ""
    phone: str = ""
    linkedin: str = ""
    github: str = ""
    portfolio: Optional[str] = None
    leetcode: Optional[str] = None
    other_links: list[SocialLink] = Field(default_factory=list)


class EducationItem(BaseModel):
    id: str = Field(default_factory=lambda: new_id("edu"))
    institution: str
    degree: str
    location: str = ""
    gpa: Optional[str] = None
    start_date: str = ""
    end_date: str = ""
    highlights: list[str] = Field(default_factory=list)


class WorkExperienceItem(BaseModel):
    id: str = Field(default_factory=lambda: new_id("exp"))
    company: str
    role: str
    location: str = ""
    start_date: str = ""
    end_date: str = ""
    bullets: list[str] = Field(default_factory=list)
    domain_tags: list[str] = Field(default_factory=list)


class AchievementItem(BaseModel):
    id: str = Field(default_factory=lambda: new_id("ach"))
    category: Literal["scholastic", "non_scholastic", "co_curricular", "hackathon"] = "scholastic"
    title: str
    organization: str = ""
    date: str = ""
    description: str = ""
    domain_tags: list[str] = Field(default_factory=list)
    url: Optional[str] = None


class CredentialItem(BaseModel):
    id: str = Field(default_factory=lambda: new_id("crd"))
    type: Literal["patent", "research_paper", "certification", "other", "hackathon"] = "patent"
    title: str
    issuer_or_venue: str = ""
    date: str = ""
    description: str = ""
    domain_tags: list[str] = Field(default_factory=list)
    reference_url: Optional[str] = None


class SkillsGroup(BaseModel):
    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    databases: list[str] = Field(default_factory=list)
    cloud: list[str] = Field(default_factory=list)
    devops: list[str] = Field(default_factory=list)
    ai_ml: list[str] = Field(default_factory=list)
    game_graphics: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    # Legacy fields kept for backwards-compatible deserialization
    infrastructure: list[str] = Field(default_factory=list)
    other: list[str] = Field(default_factory=list)


class UserProfile(BaseModel):
    schema_version: str = SCHEMA_VERSION
    contact: ContactInfo = Field(default_factory=ContactInfo)
    education: list[EducationItem] = Field(default_factory=list)
    work_experience: list[WorkExperienceItem] = Field(default_factory=list)
    achievements: list[AchievementItem] = Field(default_factory=list)
    credentials: list[CredentialItem] = Field(default_factory=list)
    skills: SkillsGroup = Field(default_factory=SkillsGroup)
    updated_at: str = Field(default_factory=utc_now_iso)
