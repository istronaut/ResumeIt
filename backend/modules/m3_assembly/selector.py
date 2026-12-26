"""Module 3 — Deterministic cross-validation scorer, exclusion rules, and canonical AST builder."""

from __future__ import annotations

import re
from typing import Optional

from backend.models.jd_research import ParsedJD, RequirementsSpec
from backend.models.profile import UserProfile
from backend.models.projects import ProjectIndexRecord
from backend.models.resume import (
    CanonicalCredentialEntry,
    CanonicalProjectEntry,
    CanonicalResumeContent,
    CanonicalSkillGroup,
    CrossValidationSelection,
    ProjectDecision,
    ScoreBreakdown,
    SimpleDecision,
)


def _norm_set(items: list[str]) -> set[str]:
    return {re.sub(r"[^a-z0-9+.#]", "", x.lower()) for x in items if x.strip()}


def _format_date_range(start: str, end: str) -> str:
    if start and end:
        return f"{start} -- {end}"
    return end or start or ""


def build_cross_validation_selection(
    projects: list[ProjectIndexRecord],
    profile: UserProfile,
    parsed_jd: Optional[ParsedJD] = None,
    req_spec: Optional[RequirementsSpec] = None,
    override_project_ids: Optional[list[str]] = None,
    override_achievement_ids: Optional[list[str]] = None,
    override_credential_ids: Optional[list[str]] = None,
    max_projects: int = 3,
) -> CrossValidationSelection:
    """Cross-validate requirements.md + JD against Projects DB & UserProfile."""
    target_domains = set(parsed_jd.target_domains) if parsed_jd else set()
    req_keywords: set[str] = set()
    metric_terms: set[str] = set()
    exclude_domain_only: set[str] = set()
    require_code_verified = False

    if parsed_jd:
        req_keywords |= _norm_set(parsed_jd.required_skills + parsed_jd.preferred_skills)
        metric_terms |= _norm_set(parsed_jd.emphasized_metrics)
    if req_spec:
        for dom_req in req_spec.must_include_domains:
            target_domains |= set(dom_req.domains)
            req_keywords |= _norm_set(dom_req.keywords)
        for rule in req_spec.exclude_from_assembly:
            if rule.rule_type == "domain_only":
                exclude_domain_only |= set(rule.match_domains_only)
            elif rule.rule_type == "require_code_verified":
                require_code_verified = True

    target_domains_low = {d.lower() for d in target_domains}
    exclude_low = {d.lower() for d in exclude_domain_only}

    project_decisions: list[ProjectDecision] = []
    for proj in projects:
        proj_doms_low = {d.lower() for d in proj.domains}
        matched_doms = [d for d in proj.domains if d.lower() in target_domains_low]

        # Domain overlap (0..0.40)
        if target_domains_low:
            dom_ratio = len(proj_doms_low & target_domains_low) / max(min(len(target_domains_low), 3), 1)
            dom_score = round(min(1.0, dom_ratio) * 0.40, 3)
        else:
            dom_score = 0.25

        # Keyword match (0..0.30)
        bullet_blob = " ".join(b.text for b in proj.stage3_bullets)
        proj_tokens = _norm_set(proj.tech_stack + proj.domains) | set(re.findall(r"[a-z0-9+.#]{2,}", bullet_blob.lower()))
        if req_keywords:
            kw_ratio = len(req_keywords & proj_tokens) / max(min(len(req_keywords), 6), 1)
            kw_score = round(min(1.0, kw_ratio) * 0.30, 3)
        else:
            kw_score = 0.18

        # Verification quality (0..0.15)
        if proj.index_status == "code_verified":
            ver_score = 0.15
        elif proj.index_status == "manual":
            ver_score = 0.12
        elif any(b.verification_tier.startswith("code_verified") for b in proj.stage3_bullets):
            ver_score = 0.11
        else:
            ver_score = 0.07

        # Metric alignment (0..0.15)
        has_metrics = any(bool(b.metrics_mentioned) for b in proj.stage3_bullets)
        metric_score = 0.15 if has_metrics else 0.04
        if metric_terms and has_metrics:
            low_b = bullet_blob.lower()
            if any(m in low_b for m in metric_terms):
                metric_score = 0.15

        total_score = round(dom_score + kw_score + ver_score + metric_score, 3)

        # Hard exclusion checks
        is_excluded_domain_only = bool(exclude_low and proj_doms_low and proj_doms_low.issubset(exclude_low))
        usable_bullets = [
            b for b in proj.stage3_bullets
            if b.verification_tier != "unverified_blocked"
            and (
                not require_code_verified
                or b.verification_tier == "user_entered"
                or b.verification_tier != "readme_only"
                or proj.index_status != "code_verified"
            )
        ]
        if not usable_bullets:
            usable_bullets = proj.stage3_bullets

        # Prefer bullets matching target domains for multi-domain repos
        if target_domains_low and len(usable_bullets) > 2:
            domain_matched = [b for b in usable_bullets if any(dt.lower() in target_domains_low for dt in b.domain_tags)]
            ordered_bullets = domain_matched + [b for b in usable_bullets if b not in domain_matched]
        else:
            ordered_bullets = usable_bullets
        chosen_bullets = ordered_bullets[:2]

        user_override: Optional[str] = None
        if override_project_ids is not None:
            user_override = "include" if proj.project_id in override_project_ids else "exclude"

        if user_override == "include":
            status = "included"
            reason = "Explicitly included via user selection."
        elif user_override == "exclude":
            status = "filtered_out"
            reason = "Deselected by user."
        elif is_excluded_domain_only:
            status = "filtered_out"
            reason = f"Filtered out: matches exclusion rule ({', '.join(exclude_domain_only)} only)."
        else:
            status = "ready"
            reason = (
                f"Matched {', '.join(matched_doms)}" if matched_doms else "Indexed project ready for inclusion."
            )

        project_decisions.append(
            ProjectDecision(
                project_id=proj.project_id,
                name=proj.name,
                score=total_score,
                score_breakdown=ScoreBreakdown(
                    domain_overlap=dom_score,
                    skill_keyword_match=kw_score,
                    verification_quality=ver_score,
                    metric_alignment=metric_score,
                ),
                status=status,  # type: ignore[arg-type]
                selected_bullet_ids=[b.bullet_id for b in chosen_bullets],
                matched_domains=matched_doms,
                reason=reason,
                user_override=user_override,  # type: ignore[arg-type]
            )
        )

    # Auto-promote top-N ready projects if user did not pass an explicit override list
    project_decisions.sort(key=lambda d: (0 if d.user_override == "include" else (2 if d.status == "filtered_out" else 1), -d.score))
    if override_project_ids is None:
        included_count = 0
        for dec in project_decisions:
            if dec.status == "ready" and included_count < max_projects:
                dec.status = "included"
                included_count += 1

    # Achievements & Credentials scoring
    preferred_cred_types = set(req_spec.preferred_credentials) if req_spec else {"patent", "research_paper", "certification"}
    achievement_decisions: list[SimpleDecision] = []
    for ach in profile.achievements:
        ov = None
        if override_achievement_ids is not None:
            ov = "include" if ach.id in override_achievement_ids else "exclude"
        if ach.category == "hackathon":
            score = 0.85
        elif ach.category == "scholastic":
            score = 0.72
        elif ach.category == "co_curricular":
            score = 0.55
        else:
            score = 0.35
        if any(t.lower() in target_domains_low for t in ach.domain_tags):
            score += 0.2
        status = "included" if ov == "include" else ("filtered_out" if ov == "exclude" else ("included" if score >= 0.7 else "ready"))
        achievement_decisions.append(
            SimpleDecision(
                id=ach.id,
                title=ach.title,
                category=ach.category.replace("_", "-").title(),
                status=status,  # type: ignore[arg-type]
                score=round(min(1.0, score), 2),
                reason=f"{ach.category.replace('_', ' ').title()} achievement",
            )
        )

    credential_decisions: list[SimpleDecision] = []
    for crd in profile.credentials:
        ov = None
        if override_credential_ids is not None:
            ov = "include" if crd.id in override_credential_ids else "exclude"
        score = 0.90 if crd.type in preferred_cred_types else 0.60
        if any(t.lower() in target_domains_low for t in crd.domain_tags):
            score += 0.08
        status = "included" if ov == "include" else ("filtered_out" if ov == "exclude" else ("included" if score >= 0.8 else "ready"))
        credential_decisions.append(
            SimpleDecision(
                id=crd.id,
                title=crd.title,
                category=crd.type.replace("_", " ").title(),
                status=status,  # type: ignore[arg-type]
                score=round(min(1.0, score), 2),
                reason=f"{crd.type.replace('_', ' ').title()} credential aligned with requirements.md",
            )
        )

    # Assemble CanonicalResumeContent (contact PII stays strictly local here)
    contact = profile.contact
    contact_parts = [
        p for p in [
            contact.location,
            contact.email,
            contact.phone,
            contact.github.replace("https://", "").replace("http://", ""),
            contact.linkedin.replace("https://", "").replace("http://", ""),
            (contact.portfolio or "").replace("https://", "").replace("http://", ""),
            (contact.leetcode or "").replace("https://", "").replace("http://", ""),
        ]
        if p
    ]
    links_parts = [
        p for p in [
            contact.github.replace("https://", "").replace("http://", ""),
            contact.linkedin.replace("https://", "").replace("http://", ""),
            (contact.portfolio or "").replace("https://", "").replace("http://", ""),
            (contact.leetcode or "").replace("https://", "").replace("http://", ""),
        ]
        if p
    ]

    proj_map = {p.project_id: p for p in projects}
    canonical_projects: list[CanonicalProjectEntry] = []
    for dec in project_decisions:
        if dec.status != "included":
            continue
        proj = proj_map.get(dec.project_id)
        if not proj:
            continue
        bmap = {b.bullet_id: b.text for b in proj.stage3_bullets}
        selected_texts = [bmap[bid] for bid in dec.selected_bullet_ids if bid in bmap]
        if not selected_texts:
            selected_texts = [b.text for b in proj.stage3_bullets[:2]]
        canonical_projects.append(
            CanonicalProjectEntry(
                project_id=proj.project_id,
                name=proj.name,
                tech_stack_line=", ".join(proj.tech_stack[:4]),
                locator_display=proj.display_locator,
                bullets=selected_texts,
            )
        )

    canonical_creds: list[CanonicalCredentialEntry] = []
    for crd in profile.credentials:
        if any(d.id == crd.id and d.status == "included" for d in credential_decisions):
            text = f"{crd.title}" + (f" — {crd.description}" if crd.description else "")
            canonical_creds.append(
                CanonicalCredentialEntry(
                    id=crd.id,
                    label=crd.type.replace("_", " ").title(),
                    title=crd.title,
                    text=text,
                )
            )
    for ach in profile.achievements:
        if any(d.id == ach.id and d.status == "included" for d in achievement_decisions):
            text = f"{ach.title}" + (f" — {ach.description}" if ach.description else "")
            canonical_creds.append(
                CanonicalCredentialEntry(
                    id=ach.id,
                    label=ach.category.replace("_", "-").title(),
                    title=ach.title,
                    text=text,
                )
            )

    edu_entries = [
        {
            "institution": e.institution,
            "degree": e.degree,
            "location": e.location,
            "gpa": e.gpa,
            "date_range": _format_date_range(e.start_date, e.end_date),
            "highlights": e.highlights,
            "highlights_line": " · ".join(e.highlights),
        }
        for e in profile.education
    ]
    exp_entries = [
        {
            "company": w.company,
            "role": w.role,
            "location": w.location,
            "date_range": _format_date_range(w.start_date, w.end_date),
            "bullets": w.bullets,
        }
        for w in profile.work_experience
    ]

    def _dedup(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for it in items:
            clean = it.strip()
            key = clean.lower()
            if clean and key not in seen:
                seen.add(key)
                out.append(clean)
        return out

    raw_skill_groups: list[tuple[str, list[str], set[str]]] = [
        ("Languages", _dedup(profile.skills.languages), {"backend", "frontend", "ai", "devops", "cloud", "systems", "data", "game"}),
        ("Frameworks & Libraries", _dedup(profile.skills.frameworks), {"frontend", "backend", "ai", "game"}),
        ("Databases", _dedup(profile.skills.databases), {"backend", "systems", "data", "cloud"}),
        ("Cloud", _dedup(profile.skills.cloud), {"cloud", "devops", "backend", "systems"}),
        ("DevOps & Infra", _dedup(profile.skills.devops + profile.skills.infrastructure), {"devops", "cloud", "systems", "backend"}),
        ("AI / ML", _dedup(profile.skills.ai_ml), {"ai", "data"}),
        ("Game & Graphics", _dedup(profile.skills.game_graphics), {"game", "frontend"}),
        ("Tools", _dedup(profile.skills.tools + profile.skills.other), {"backend", "frontend", "devops", "systems"}),
    ]

    # Prioritize groups and items matching the target JD's domains & required skills
    def _group_priority(entry: tuple[str, list[str], set[str]]) -> tuple[int, int]:
        label, items, doms = entry
        if label == "Languages":
            return (0, 0)
        dom_hit = 1 if (not target_domains_low or bool(doms & target_domains_low)) else 0
        kw_hits = sum(1 for it in items if re.sub(r"[^a-z0-9+.#]", "", it.lower()) in req_keywords)
        return (1 if dom_hit else 2, -kw_hits)

    skills_grouped: list[CanonicalSkillGroup] = []
    for label, items, _ in sorted(raw_skill_groups, key=_group_priority):
        if not items:
            continue
        if req_keywords:
            items = sorted(
                items,
                key=lambda it: 0 if re.sub(r"[^a-z0-9+.#]", "", it.lower()) in req_keywords else 1,
            )
        skills_grouped.append(CanonicalSkillGroup(category=label, items=items))

    canonical = CanonicalResumeContent(
        header={
            "full_name": contact.full_name or "Your Name",
            "location": contact.location,
            "email": contact.email,
            "phone": contact.phone,
            "contact_line": " · ".join(contact_parts) or "Email · Phone · GitHub · LinkedIn",
            "links_line": " · ".join(links_parts),
        },
        education=edu_entries,
        experience=exp_entries,
        projects=canonical_projects,
        credentials_and_achievements=canonical_creds,
        skills_grouped=skills_grouped,
    )

    return CrossValidationSelection(
        jd_id=parsed_jd.jd_id if parsed_jd else None,
        requirements_updated_at=req_spec.updated_at if req_spec else None,
        project_decisions=project_decisions,
        achievement_decisions=achievement_decisions,
        credential_decisions=credential_decisions,
        canonical_content=canonical,
    )
