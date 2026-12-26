"""Module 3 — Grounded Resume Agent with mandatory dry-run compile gate before proposing diffs."""

from __future__ import annotations

import json
import re
from typing import Optional

from pydantic import BaseModel, Field

from backend.db.database import get_conn
from backend.llm.router import llm_router
from backend.models.common import new_id, utc_now_iso
from backend.models.projects import ProjectIndexRecord
from backend.models.resume import (
    AgentChatTurn,
    AgentDiffProposal,
    AgentToolTrace,
    ResumeVersionSnapshot,
)
from backend.modules.m3_assembly.diff_engine import build_unified_diff
from backend.modules.m3_assembly.latex_compiler import compile_latex_sandboxed


class _AgentLLMProposal(BaseModel):
    reply_text: str
    should_propose_diff: bool = False
    proposal_title: str = "Proposed LaTeX diff"
    proposal_summary: str = ""
    verified_source_labels: list[str] = Field(default_factory=list)
    proposed_latex_source: Optional[str] = None


def _check_grounding_warnings(proposed_latex: str, original_latex: str, known_corpus: str) -> list[str]:
    """Flag newly introduced numbers/percentages absent from both original .tex and verified Projects DB/Profile."""
    orig_nums = set(re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|ms|us|k|M|x)\b", original_latex, re.IGNORECASE))
    corpus_nums = set(re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|ms|us|k|M|x)\b", known_corpus, re.IGNORECASE))
    prop_nums = set(re.findall(r"\b\d+(?:\.\d+)?\s*(?:%|ms|us|k|M|x)\b", proposed_latex, re.IGNORECASE))

    ungrounded = sorted(n for n in prop_nums if n not in orig_nums and n not in corpus_nums)
    warnings: list[str] = []
    if ungrounded:
        warnings.append(
            f"Verify metric(s) not found in Projects DB or Profile: {', '.join(ungrounded[:5])}"
        )
    return warnings


def _load_projects_context(resume_id: str) -> tuple[list[dict], str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT project_id, name, display_locator, domains_json, tech_stack_json, index_status FROM projects ORDER BY updated_at DESC LIMIT 20"
        ).fetchall()
        out = []
        corpus_parts = []
        for r in rows:
            bullets = conn.execute(
                "SELECT text, domain_tags_json, verification_tier FROM project_bullets WHERE project_id = ?",
                (r["project_id"],),
            ).fetchall()
            b_list = [
                {"text": b["text"], "domains": json.loads(b["domain_tags_json"] or "[]"), "tier": b["verification_tier"]}
                for b in bullets
            ]
            corpus_parts.extend(b["text"] for b in b_list)
            out.append(
                {
                    "project_id": r["project_id"],
                    "name": r["name"],
                    "locator": r["display_locator"],
                    "domains": json.loads(r["domains_json"] or "[]"),
                    "tech_stack": json.loads(r["tech_stack_json"] or "[]"),
                    "status": r["index_status"],
                    "bullets": b_list,
                }
            )
    return out, "\n".join(corpus_parts)


async def run_agent_turn(
    resume_id: str,
    user_message: str,
    active_version: ResumeVersionSnapshot,
    engine: str = "pdflatex",
) -> AgentChatTurn:
    """Process a Resume Agent instruction, returning an answer and optionally a dry-run-verified diff card."""
    trace: list[AgentToolTrace] = []
    projects_ctx, corpus_text = _load_projects_context(resume_id)
    trace.append(
        AgentToolTrace(
            tool="search_projects_db",
            args={"limit": 20},
            summary=f"Loaded {len(projects_ctx)} indexed project(s) from Projects DB",
        )
    )

    if not await llm_router.has_any_provider():
        return AgentChatTurn(
            resume_id=resume_id,
            role="assistant",
            content=(
                "No LLM provider is currently active. Configure `GEMINI_API_KEY`, `NVIDIA_API_KEY`, "
                "or start local Ollama to ask the Resume Agent for grounded LaTeX edits. "
                "You can still switch to the LaTeX Code tab and edit manually anytime."
            ),
            tool_trace=trace,
            created_at=utc_now_iso(),
        )

    system_prompt = (
        "You are Resume Agent, a calm, factual LaTeX resume editor inside ResumeIt. "
        "STRICT RULES:\n"
        "1. Only use verified facts from CURRENT_LATEX, PROJECTS_DB, and REQUIREMENTS_MD.\n"
        "2. Never fabricate metrics, tools, patents, or achievements.\n"
        "3. If proposing a LaTeX change, set should_propose_diff=true and provide the COMPLETE compilable .tex document in proposed_latex_source.\n"
        "4. Escape LaTeX special characters (%, &, $, _, #) properly.\n"
        "5. Keep the resume concise and ideally 1 page."
    )
    base_prompt = (
        f"USER INSTRUCTION:\n{user_message}\n\n"
        f"REQUIREMENTS_MD:\n{active_version.jd_snapshot.requirements_md[:2500]}\n\n"
        f"PROJECTS_DB (verified bullets & locators):\n{json.dumps(projects_ctx[:10], indent=1)[:6000]}\n\n"
        f"CURRENT_LATEX (page_count={active_version.compilation.page_count if active_version.compilation else '?'}):\n"
        f"{active_version.latex_source}"
    )

    # Mandatory dry-run compile gate (up to 2 repair attempts)
    current_prompt = base_prompt
    proposal: Optional[AgentDiffProposal] = None
    reply_text = ""

    for attempt in range(3):
        draft = await llm_router.generate_structured(current_prompt, system_prompt, _AgentLLMProposal, max_retries=1)
        reply_text = draft.reply_text
        if not draft.should_propose_diff or not draft.proposed_latex_source:
            break

        candidate_tex = draft.proposed_latex_source.strip()
        dry_run = compile_latex_sandboxed(candidate_tex, engine=engine)
        trace.append(
            AgentToolTrace(
                tool="dry_run_compile",
                args={"engine": engine, "attempt": attempt + 1},
                summary=(
                    f"Compiled OK · {dry_run.page_count} page(s) · 0 errors"
                    if dry_run.status == "success"
                    else f"Failed ({len(dry_run.log_errors)} error(s))"
                ),
            )
        )
        if dry_run.status == "success":
            unified = build_unified_diff(active_version.latex_source, candidate_tex)
            grounding_warnings = _check_grounding_warnings(
                candidate_tex, active_version.latex_source, corpus_text
            )
            proposal = AgentDiffProposal(
                proposal_id=new_id("prp"),
                base_version_id=active_version.version_id,
                title=draft.proposal_title or "Proposed LaTeX diff",
                verified_source_labels=draft.verified_source_labels[:4],
                summary=draft.proposal_summary or reply_text[:200],
                unified_diff=unified,
                proposed_latex_source=candidate_tex,
                dry_run_compile={
                    "status": "success",
                    "page_count": dry_run.page_count,
                    "overfull_hbox_count": dry_run.overfull_hbox_count,
                    "error_count": 0,
                },
                grounding_warnings=grounding_warnings,
                status="pending",
            )
            break

        err_summary = "; ".join(
            f"line {e.line}: {e.message}" if e.line else e.message for e in dry_run.log_errors[:5]
        )
        current_prompt = (
            f"{base_prompt}\n\n"
            f"YOUR PREVIOUS proposed_latex_source FAILED TO COMPILE:\n{err_summary}\n\n"
            "Fix the LaTeX syntax error and return the complete compilable .tex source."
        )

    if not reply_text:
        reply_text = "I could not produce a valid, compilable LaTeX diff for that request. Try rephrasing or editing directly in LaTeX Code."

    return AgentChatTurn(
        resume_id=resume_id,
        role="assistant",
        content=reply_text,
        tool_trace=trace,
        proposal=proposal,
        created_at=utc_now_iso(),
    )
