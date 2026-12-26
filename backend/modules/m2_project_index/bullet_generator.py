"""Module 2 Stage 3 — Multi-domain resume bullet bank generator linked to evidence IDs."""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field

from backend.llm.router import llm_router
from backend.models.common import new_id, utc_now_iso
from backend.models.projects import ProjectBullet, Stage1Readme, Stage2Verification


class _DraftBullet(BaseModel):
    domain_tags: list[str]
    text: str
    metrics_mentioned: list[str] = Field(default_factory=list)
    tech_keywords: list[str] = Field(default_factory=list)
    evidence_claim_ids: list[str] = Field(default_factory=list)


class _DraftBulletBank(BaseModel):
    bullets: list[_DraftBullet] = Field(default_factory=list)


def _extract_metrics(text: str) -> list[str]:
    return re.findall(r"\b\d+(?:\.\d+)?\s*(?:ms|us|µs|%|x|k|M|req/s|ops/s|spans/sec|fps|node|nodes)\b", text, re.IGNORECASE)


def _heuristic_bullets(
    repo_name: str,
    domains: list[str],
    tech_stack: list[str],
    stage1: Stage1Readme,
    stage2: Optional[Stage2Verification],
) -> list[ProjectBullet]:
    bullets: list[ProjectBullet] = []
    if stage2 and stage2.claims_ledger:
        usable = [c for c in stage2.claims_ledger if c.status in ("verified", "partially_verified")]
        for claim in usable[:4]:
            tier = "code_verified_with_readme_metric" if claim.claim_kind == "metric" else "code_verified"
            bullets.append(
                ProjectBullet(
                    bullet_id=new_id("blt"),
                    domain_tags=domains[:2] or ["Backend"],
                    text=claim.claim_text.rstrip(".") + ".",
                    metrics_mentioned=_extract_metrics(claim.claim_text),
                    tech_keywords=tech_stack[:4],
                    evidence_claim_ids=[claim.claim_id],
                    verification_tier=tier,  # type: ignore[arg-type]
                    updated_at=utc_now_iso(),
                )
            )
    if not bullets:
        for feat in stage1.claimed_features[:3]:
            bullets.append(
                ProjectBullet(
                    bullet_id=new_id("blt"),
                    domain_tags=domains[:2] or ["Backend"],
                    text=feat.rstrip(".") + ".",
                    metrics_mentioned=_extract_metrics(feat),
                    tech_keywords=tech_stack[:4],
                    evidence_claim_ids=[],
                    verification_tier="readme_only",
                    updated_at=utc_now_iso(),
                )
            )
    if not bullets:
        tech_str = ", ".join(tech_stack[:4]) or "modern tooling"
        bullets.append(
            ProjectBullet(
                bullet_id=new_id("blt"),
                domain_tags=domains[:2] or ["Backend"],
                text=f"Built {repo_name} using {tech_str} ({stage1.summary[:120].rstrip('.')}).",
                metrics_mentioned=[],
                tech_keywords=tech_stack[:4],
                evidence_claim_ids=[],
                verification_tier="readme_only",
                updated_at=utc_now_iso(),
            )
        )
    return bullets


async def generate_domain_bullets(
    repo_name: str,
    domains: list[str],
    tech_stack: list[str],
    stage1: Stage1Readme,
    stage2: Optional[Stage2Verification],
) -> list[ProjectBullet]:
    """Generate crisp, domain-tagged resume bullets grounded strictly in verified claims/README."""
    if await llm_router.has_any_provider():
        try:
            claims_block = ""
            valid_claim_ids: set[str] = set()
            if stage2 and stage2.claims_ledger:
                usable = [c for c in stage2.claims_ledger if c.status in ("verified", "partially_verified")]
                for c in usable:
                    valid_claim_ids.add(c.claim_id)
                claims_block = "\n".join(
                    f"- [{c.claim_id}] ({c.status}, {c.claim_kind}): {c.claim_text}" for c in usable
                )
            else:
                claims_block = "\n".join(f"- [README] {f}" for f in stage1.claimed_features[:6])

            prompt = (
                f"Repository: {repo_name}\n"
                f"Domains present: {', '.join(domains)}\n"
                f"Tech stack: {', '.join(tech_stack)}\n"
                f"Summary: {stage1.summary}\n\n"
                f"Grounded claims:\n{claims_block}\n\n"
                "Generate 2-5 concise, high-impact resume bullet points (max 24 words each, action verb first). "
                "Tag each bullet with the specific domain(s) it serves from [Backend, Frontend, AI, DevOps, CI/CD, Cloud, Systems, Data, Game] "
                "so a full-stack repo can serve different role types. "
                "Do NOT invent any metrics, numbers, or technologies absent from the grounded claims above. "
                "Reference matching claim_ids in evidence_claim_ids when available."
            )
            out = await llm_router.generate_structured(
                prompt,
                "You write strictly factual, concise engineering resume bullets with zero fabrication.",
                _DraftBulletBank,
                max_retries=1,
            )
            result: list[ProjectBullet] = []
            for b in out.bullets[:6]:
                ev_ids = [cid for cid in b.evidence_claim_ids if cid in valid_claim_ids]
                has_metric = bool(b.metrics_mentioned or _extract_metrics(b.text))
                if stage2 and stage2.performed and ev_ids:
                    tier = "code_verified_with_readme_metric" if has_metric else "code_verified"
                else:
                    tier = "readme_only"
                result.append(
                    ProjectBullet(
                        bullet_id=new_id("blt"),
                        domain_tags=b.domain_tags or domains[:1] or ["Backend"],
                        text=b.text.strip(),
                        metrics_mentioned=b.metrics_mentioned or _extract_metrics(b.text),
                        tech_keywords=b.tech_keywords or tech_stack[:4],
                        evidence_claim_ids=ev_ids,
                        verification_tier=tier,  # type: ignore[arg-type]
                        updated_at=utc_now_iso(),
                    )
                )
            if result:
                return result
        except Exception:
            pass

    return _heuristic_bullets(repo_name, domains, tech_stack, stage1, stage2)
