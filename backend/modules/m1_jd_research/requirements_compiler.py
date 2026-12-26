"""Module 1 — Deterministic requirements.md compiler & bidirectional Markdown parser."""

from __future__ import annotations

import re
from typing import Optional

from backend.models.common import utc_now_iso
from backend.models.jd_research import (
    CompanyResearchDossier,
    DomainRequirement,
    ExclusionRule,
    ParsedJD,
    RecommendedFormat,
    RequirementsSpec,
)


def _render_markdown(spec: RequirementsSpec) -> str:
    lines: list[str] = [
        f"# Target: {spec.target_header}",
        f"format: {spec.recommended_format.max_pages}-page {spec.recommended_format.style}",
        "",
        "## Must-Include Domains",
    ]
    for dom in spec.must_include_domains:
        mark = "x" if dom.required else " "
        lines.append(f"- [{mark}] {dom.label}")

    lines.extend(["", "## Evidence & Metrics"])
    for item in spec.evidence_and_metrics:
        lines.append(f"- {item}")

    lines.extend(["", "## Exclude from Assembly"])
    for rule in spec.exclude_from_assembly:
        lines.append(f"- {rule.label}")

    return "\n".join(lines).strip() + "\n"


def compile_requirements(
    parsed_jd: ParsedJD,
    dossier: Optional[CompanyResearchDossier] = None,
) -> RequirementsSpec:
    """Deterministically compile RequirementsSpec + requirements.md from ParsedJD + verified dossier."""
    company = parsed_jd.company_name or "Target Company"
    short_role = parsed_jd.role_title.split(",")[0].strip() if parsed_jd.role_title else "Software Engineer"
    target_header = f"{company} — {short_role}"

    domains = parsed_jd.target_domains or ["Backend"]
    skills = parsed_jd.required_skills + parsed_jd.preferred_skills

    must_include: list[DomainRequirement] = []
    if len(domains) >= 1:
        primary_weight = round(0.85 / min(len(domains), 3), 2)
        for idx, dom in enumerate(domains[:4]):
            kw_hint = [s for s in skills if len(s) <= 24][:4] if idx == 0 else []
            label = f"{dom} ({', '.join(kw_hint[:2])})" if kw_hint else dom
            must_include.append(
                DomainRequirement(
                    label=label,
                    domains=[dom],
                    keywords=kw_hint or skills[:6],
                    required=(idx < 2),
                    weight=primary_weight if idx < 3 else 0.15,
                )
            )

    evidence: list[str] = []
    if parsed_jd.emphasized_metrics:
        evidence.append(f"Quantify {', '.join(parsed_jd.emphasized_metrics[:3])}")
    else:
        evidence.append("Quantify concrete impact, latency, scale, or test coverage where verified")

    if dossier and dossier.grounding_status in ("verified", "partially_verified"):
        for c in (dossier.what_they_prefer + dossier.profiles_that_succeed)[:2]:
            snippet = c.claim_text.split(".")[0].strip()
            if snippet and snippet not in evidence:
                evidence.append(snippet)

    preferred_creds: list[str] = ["hackathon", "research_paper", "patent"]
    raw_low = parsed_jd.raw_text.lower()
    if any(k in raw_low for k in ("patent", "ip", "research", "paper", "publication", "systems")):
        evidence.append("Include relevant patents, research papers, or technical hackathons")

    excludes: list[ExclusionRule] = []
    if "frontend-only" in parsed_jd.excluded_signals or (
        ("Backend" in domains or "Systems" in domains) and "Frontend" not in domains
    ):
        excludes.append(
            ExclusionRule(
                label="Frontend-only UI demos",
                match_domains_only=["Frontend"],
                rule_type="domain_only",
            )
        )
    excludes.append(
        ExclusionRule(
            label="Unverified README claims",
            rule_type="require_code_verified",
        )
    )

    spec = RequirementsSpec(
        jd_id=parsed_jd.jd_id,
        research_id=dossier.research_id if dossier else None,
        target_header=target_header,
        recommended_format=RecommendedFormat(max_pages=1, style="ATS LaTeX (Jake's / Deedy)"),
        must_include_domains=must_include,
        evidence_and_metrics=evidence[:5],
        preferred_credentials=preferred_creds,
        exclude_from_assembly=excludes,
        criteria_count=len(must_include) + len(evidence[:5]),
        user_edited=False,
        updated_at=utc_now_iso(),
    )
    spec.rendered_markdown = _render_markdown(spec)
    return spec


def parse_edited_markdown(markdown: str, existing: RequirementsSpec) -> RequirementsSpec:
    """Sync user edits in requirements.md back into structured Must-Include, Evidence, and Exclusions."""
    section = ""
    target_header = existing.target_header
    must_include: list[DomainRequirement] = []
    evidence: list[str] = []
    excludes: list[ExclusionRule] = []

    known_domains = ("Backend", "Frontend", "AI", "DevOps", "CI/CD", "Cloud", "Systems", "Data", "Game")

    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# Target:"):
            target_header = line.removeprefix("# Target:").strip() or target_header
            continue
        if line.startswith("## "):
            header = line.removeprefix("## ").strip().lower()
            if "must-include" in header or "domain" in header:
                section = "domains"
            elif "evidence" in header or "metric" in header:
                section = "evidence"
            elif "exclude" in header:
                section = "exclude"
            else:
                section = ""
            continue

        if line.startswith(("-", "*")):
            item = re.sub(r"^[-*]\s*(?:\[[xX ]\]\s*)?", "", line).strip()
            required = not line.startswith(("- [ ]", "* [ ]"))
            if not item:
                continue
            if section == "domains":
                matched_doms = [d for d in known_domains if d.lower() in item.lower()]
                keywords = [tok for tok in re.findall(r"[A-Za-z][A-Za-z0-9+.#/\-]{1,20}", item)]
                must_include.append(
                    DomainRequirement(label=item, domains=matched_doms or ["Backend"], keywords=keywords, required=required)
                )
            elif section == "evidence":
                evidence.append(item)
            elif section == "exclude":
                low = item.lower()
                if "unverified" in low:
                    excludes.append(ExclusionRule(label=item, rule_type="require_code_verified"))
                elif "frontend" in low:
                    excludes.append(ExclusionRule(label=item, match_domains_only=["Frontend"], rule_type="domain_only"))
                else:
                    excludes.append(ExclusionRule(label=item, rule_type="custom"))

    existing.target_header = target_header
    if must_include:
        existing.must_include_domains = must_include
    if evidence:
        existing.evidence_and_metrics = evidence
    existing.exclude_from_assembly = excludes
    existing.criteria_count = len(existing.must_include_domains) + len(existing.evidence_and_metrics)
    existing.user_edited = True
    existing.rendered_markdown = markdown.strip() + "\n"
    existing.updated_at = utc_now_iso()
    return existing
