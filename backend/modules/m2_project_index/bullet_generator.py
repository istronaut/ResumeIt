"""Module 2 Stage 3 — Evidence-rich, 2-pass self-critiqued multi-domain resume bullet generator."""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field

from backend.llm.router import llm_router
from backend.models.common import new_id, utc_now_iso
from backend.models.projects import ProjectBullet, Stage1Readme, Stage2Verification

BANNED_FILLER_TERMS = (
    "utilized",
    "leveraged",
    "worked on",
    "helped",
    "responsible for",
    "various",
    "cutting-edge",
    "robust",
    "seamless",
    "seamlessly",
    "synergy",
    "state-of-the-art",
)

_BULLET_SYSTEM_PROMPT = """You write elite, strictly factual engineering resume bullets for technical hiring managers.

STYLE RUBRIC (Mechanism-First / XYZ):
- Formula: [Strong Action Verb] + [Specific architectural mechanism, algorithm, or design] + [Concrete tech/library] + [Verified metric OR concrete engineering guarantee (e.g., zero-copy, idempotent, read-only sandbox, sub-ms cold start)].
- Length: 14–26 words per bullet (1–2 crisp lines on a 1-page resume).
- NEVER use vague filler words: utilized, leveraged, worked on, helped, responsible for, various, cutting-edge, robust, seamless, state-of-the-art.
- NEVER invent numbers, percentages, user counts, latencies, or technologies absent from the provided grounded evidence.

CONTRASTING EXAMPLES:
- BAD: "Built a backend API using Python and FastAPI to manage user resumes efficiently."
- GOOD: "Engineered an async FastAPI backend with WAL-mode SQLite FTS5 indexing, SSE job streaming, and sandboxed -no-shell-escape LaTeX compilation."
- BAD: "Worked on a React frontend for evaluating AI models with various features."
- GOOD: "Implemented a virtualized React diff viewer rendering 10k-token RAG retrieval comparisons at 60fps with recall@5 citation grounding."
- BAD: "Developed a 3D game in C++ using OpenGL and shaders."
- GOOD: "Architected an OpenGL deferred rendering pipeline in C++ with GLSL shadow mapping and spatial-hash collision culling."
"""


class _DraftBullet(BaseModel):
    domain_tags: list[str]
    text: str
    metrics_mentioned: list[str] = Field(default_factory=list)
    tech_keywords: list[str] = Field(default_factory=list)
    evidence_claim_ids: list[str] = Field(default_factory=list)


class _DraftBulletBank(BaseModel):
    bullets: list[_DraftBullet] = Field(default_factory=list)


def _extract_metrics(text: str) -> list[str]:
    return re.findall(
        r"\b\d+(?:\.\d+)?\s*(?:ms|us|µs|%|x|k|M|req/s|ops/s|spans/sec|fps|node|nodes)\b",
        text,
        re.IGNORECASE,
    )


def find_banned_filler(text: str) -> list[str]:
    low = text.lower()
    return [term for term in BANNED_FILLER_TERMS if re.search(rf"\b{re.escape(term)}\b", low)]


def _build_evidence_context(
    stage1: Stage1Readme,
    stage2: Optional[Stage2Verification],
    manifest_contents: Optional[dict[str, str]] = None,
) -> tuple[str, set[str]]:
    """Build a rich grounded evidence block combining Stage 2 code evidence, README metrics, and manifests."""
    sections: list[str] = []
    valid_claim_ids: set[str] = set()

    if stage2 and stage2.claims_ledger:
        usable = [c for c in stage2.claims_ledger if c.status in ("verified", "partially_verified")]
        claim_lines: list[str] = []
        for c in usable:
            valid_claim_ids.add(c.claim_id)
            ev_parts: list[str] = []
            for ev in c.evidence[:2]:
                loc = f"{ev.path}:L{ev.start_line}-{ev.end_line}"
                sym = f" `{ev.symbol}`" if ev.symbol else ""
                snip = f" | snippet: `{ev.snippet[:120]}`" if ev.snippet else ""
                ev_parts.append(f"{loc}{sym}{snip}")
            ev_str = " ; ".join(ev_parts) if ev_parts else "no direct line ref"
            note_str = f" | note: {c.notes[:140]}" if c.notes else ""
            claim_lines.append(
                f"- [{c.claim_id}] ({c.status}, origin={c.origin}, kind={c.claim_kind}): {c.claim_text}\n"
                f"  evidence: {ev_str}{note_str}"
            )
        if claim_lines:
            sections.append("VERIFIED CODE & AST EVIDENCE:\n" + "\n".join(claim_lines))

    if not valid_claim_ids and stage1.claimed_features:
        sections.append(
            "README FEATURES (not yet deep-code verified):\n"
            + "\n".join(f"- {f}" for f in stage1.claimed_features[:8])
        )

    if stage1.claimed_metrics:
        sections.append(
            "README QUANTIFIED METRICS (cite only if supported, never invent new numbers):\n"
            + "\n".join(f"- {m.raw_text}" for m in stage1.claimed_metrics[:5])
        )

    if manifest_contents:
        manifest_lines: list[str] = []
        for path, content in list(manifest_contents.items())[:4]:
            compact = re.sub(r"\s+", " ", content.strip())[:320]
            if compact:
                manifest_lines.append(f"- {path}: {compact}")
        if manifest_lines:
            sections.append("MANIFEST & WORKFLOW SIGNALS:\n" + "\n".join(manifest_lines))
    elif stage1.manifests_found:
        sections.append(f"MANIFESTS PRESENT: {', '.join(stage1.manifests_found[:8])}")

    return "\n\n".join(sections), valid_claim_ids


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


async def _critique_and_refine_bullets(
    repo_name: str,
    domains: list[str],
    evidence_block: str,
    draft: _DraftBulletBank,
) -> _DraftBulletBank:
    """Pass 2 self-critique: eliminate filler, deduplicate angles, sharpen mechanisms, verify zero fabrication."""
    if not draft.bullets:
        return draft
    draft_lines = []
    for idx, b in enumerate(draft.bullets, start=1):
        fillers = find_banned_filler(b.text)
        flag = f" [FLAGGED FILLER: {', '.join(fillers)}]" if fillers else ""
        draft_lines.append(
            f"{idx}. [{', '.join(b.domain_tags)}] {b.text} (claims={b.evidence_claim_ids}){flag}"
        )

    critique_prompt = (
        f"Repository: {repo_name}\n"
        f"Domains: {', '.join(domains)}\n\n"
        f"GROUNDED EVIDENCE:\n{evidence_block}\n\n"
        f"DRAFT BULLETS TO AUDIT:\n" + "\n".join(draft_lines) + "\n\n"
        "Audit and refine these bullets into the final 2–5 bullets:\n"
        "1. Replace any vague phrasing or flagged filler words with the concrete architectural mechanism/symbol from GROUNDED EVIDENCE.\n"
        "2. Remove or merge redundant bullets so each bullet highlights a distinct subsystem or domain lens.\n"
        "3. STRICT GROUNDING: Strip any metric, percentage, latency, or technology not directly present in GROUNDED EVIDENCE.\n"
        "4. Preserve accurate evidence_claim_ids and domain_tags from [Backend, Frontend, AI, DevOps, CI/CD, Cloud, Systems, Data, Game]."
    )
    try:
        refined = await llm_router.generate_structured(
            critique_prompt,
            _BULLET_SYSTEM_PROMPT,
            _DraftBulletBank,
            max_retries=1,
            temperature=0.1,
        )
        if refined.bullets:
            return refined
    except Exception:
        pass
    return draft


async def generate_domain_bullets(
    repo_name: str,
    domains: list[str],
    tech_stack: list[str],
    stage1: Stage1Readme,
    stage2: Optional[Stage2Verification],
    manifest_contents: Optional[dict[str, str]] = None,
) -> list[ProjectBullet]:
    """Generate crisp, domain-tagged resume bullets via evidence-rich 2-pass generation & self-critique."""
    if await llm_router.has_any_provider():
        try:
            evidence_block, valid_claim_ids = _build_evidence_context(stage1, stage2, manifest_contents)
            prompt = (
                f"Repository: {repo_name}\n"
                f"Domains present: {', '.join(domains)}\n"
                f"Tech stack: {', '.join(tech_stack)}\n"
                f"Summary: {stage1.summary}\n\n"
                f"{evidence_block}\n\n"
                "Generate 3–5 high-signal, mechanism-first resume bullets grounded strictly in the evidence above. "
                "For multi-domain repos, ensure distinct domain lenses so the project can serve different target roles. "
                "Tag each bullet with domain_tags from [Backend, Frontend, AI, DevOps, CI/CD, Cloud, Systems, Data, Game] "
                "and populate evidence_claim_ids with matching [clm_...] IDs from VERIFIED CODE & AST EVIDENCE."
            )
            draft = await llm_router.generate_structured(
                prompt,
                _BULLET_SYSTEM_PROMPT,
                _DraftBulletBank,
                max_retries=1,
                temperature=0.15,
            )
            refined = await _critique_and_refine_bullets(repo_name, domains, evidence_block, draft)

            result: list[ProjectBullet] = []
            for b in refined.bullets[:6]:
                text = b.text.strip()
                if not text:
                    continue
                ev_ids = [cid for cid in b.evidence_claim_ids if cid in valid_claim_ids]
                has_metric = bool(b.metrics_mentioned or _extract_metrics(text))
                if stage2 and stage2.performed and ev_ids:
                    tier = "code_verified_with_readme_metric" if has_metric else "code_verified"
                else:
                    tier = "readme_only"
                result.append(
                    ProjectBullet(
                        bullet_id=new_id("blt"),
                        domain_tags=b.domain_tags or domains[:1] or ["Backend"],
                        text=text,
                        metrics_mentioned=b.metrics_mentioned or _extract_metrics(text),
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
