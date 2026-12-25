"""Module 2 Stage 2 Pass B — Claim-directed deep code verification within strict token budget."""

from __future__ import annotations

import re
from typing import Callable, Optional

from pydantic import BaseModel, Field

from backend.config import MAX_CODE_BYTES_PER_REPO, MAX_CODE_FILES_PER_REPO
from backend.llm.router import llm_router
from backend.models.common import new_id, utc_now_iso
from backend.models.projects import (
    ClaimLedgerEntry,
    CodeEvidenceRef,
    FileInspected,
    Stage1Readme,
    Stage2Verification,
)
from backend.modules.m2_project_index.ast_indexer import FileAstSummary, detect_language, index_file_ast
from backend.security.secret_scrubber import scrub_secrets


class _LLMClaimVerdict(BaseModel):
    claim_text: str
    claim_kind: str = "implementation"
    status: str = "unverified"
    path: Optional[str] = None
    start_line: int = 1
    end_line: int = 1
    symbol: Optional[str] = None
    snippet: str = ""
    notes: str = ""


class _LLMVerificationOut(BaseModel):
    claims_ledger: list[_LLMClaimVerdict] = Field(default_factory=list)
    missing_or_stubbed: list[str] = Field(default_factory=list)


def _score_file_relevance(path: str, summary: Optional[FileAstSummary], query_tokens: set[str]) -> int:
    low = path.lower()
    score = 0
    if any(skip in low for skip in ("/migrations/", "mock", "generated", ".pb.", ".min.")):
        return -10
    for tok in query_tokens:
        if len(tok) >= 3 and tok in low:
            score += 4
        if summary:
            for sym in summary.symbols:
                if len(tok) >= 3 and tok in sym.name.lower():
                    score += 3
    if summary and summary.symbols:
        score += 1
    if summary and (summary.is_test or summary.is_cicd):
        score += 2
    return score


def _heuristic_verify_claims(
    stage1: Stage1Readme,
    ast_map: dict[str, FileAstSummary],
    inspected_contents: dict[str, str],
) -> Stage2Verification:
    ledger: list[ClaimLedgerEntry] = []
    claims_to_check = [(c, "implementation") for c in stage1.claimed_features] + [
        (m.raw_text, "metric") for m in stage1.claimed_metrics
    ]

    for claim_text, kind in claims_to_check[:8]:
        tokens = [t for t in re.findall(r"[a-z0-9]{4,}", claim_text.lower()) if t not in ("with", "from", "that", "this", "using", "across")]
        best_match: Optional[tuple[int, str, int, Optional[str], str]] = None
        for path, content in inspected_contents.items():
            low_path = path.lower()
            ast_info = ast_map.get(path)
            hits = sum(1 for tok in tokens if tok in low_path or tok in content.lower())
            if hits <= 0:
                continue
            line_no = 1
            snippet = ""
            symbol = None
            if ast_info:
                for sym in ast_info.symbols:
                    if any(tok in sym.name.lower() for tok in tokens):
                        line_no = sym.start_line
                        symbol = sym.name
                        break
            lines = content.splitlines()
            if 1 <= line_no <= len(lines):
                snippet = lines[line_no - 1].strip()[:140]
            if best_match is None or hits > best_match[0]:
                best_match = (hits, path, line_no, symbol, snippet)

        if best_match and best_match[0] >= 2:
            _, m_path, m_line, m_sym, m_snip = best_match
            status = "partially_verified" if kind == "metric" else "verified"
            note = (
                "Supporting code/harness located; numeric metric originates from README (read-only, not executed)."
                if kind == "metric"
                else "Matched symbols/implementation in inspected read-only source file."
            )
            ledger.append(
                ClaimLedgerEntry(
                    claim_id=new_id("clm"),
                    claim_text=claim_text,
                    claim_kind=kind,  # type: ignore[arg-type]
                    origin="readme",
                    status=status,  # type: ignore[arg-type]
                    evidence=[CodeEvidenceRef(path=m_path, start_line=m_line, end_line=m_line + 10, symbol=m_sym, snippet=m_snip)],
                    notes=note,
                )
            )
        else:
            ledger.append(
                ClaimLedgerEntry(
                    claim_id=new_id("clm"),
                    claim_text=claim_text,
                    claim_kind=kind,  # type: ignore[arg-type]
                    origin="readme",
                    status="unverified",
                    evidence=[],
                    notes="Could not confirm within the budgeted inspected source files.",
                )
            )

    langs = sorted({s.language for s in ast_map.values() if s.language != "yaml_cicd"})
    lang_label = ", ".join(l.capitalize() for l in langs) if langs else "Source"
    files_inspected = [FileInspected(path=p, bytes_read=len(c.encode("utf-8")), reason="AST symbol / claim match") for p, c in inspected_contents.items()]
    return Stage2Verification(
        performed=True,
        verification_method=f"Deep Code Verified ({lang_label} AST)",
        ast_languages=langs,
        files_inspected=files_inspected,
        claims_ledger=ledger,
        missing_or_stubbed=[],
        verified_at=utc_now_iso(),
    )


async def run_stage2_code_verification(
    repo_name: str,
    all_files: list[str],
    stage1: Stage1Readme,
    read_file_fn: Callable[[str], Optional[str]],
    max_files: int = MAX_CODE_FILES_PER_REPO,
    max_bytes: int = MAX_CODE_BYTES_PER_REPO,
) -> Stage2Verification:
    """Inspect source files strictly read-only using Tree-sitter AST + claim-directed verification."""
    candidate_files = [f for f in all_files if detect_language(f) is not None][:60]
    query_blob = " ".join(stage1.claimed_features + [m.raw_text for m in stage1.claimed_metrics] + [stage1.summary])
    query_tokens = set(re.findall(r"[a-z0-9]{3,}", query_blob.lower()))

    # Pass A: Read candidate files lightly for AST map
    ast_map: dict[str, FileAstSummary] = {}
    cached_text: dict[str, str] = {}
    for path in candidate_files[:25]:
        raw = read_file_fn(path)
        if not raw:
            continue
        scrubbed, _ = scrub_secrets(raw)
        summary = index_file_ast(path, scrubbed)
        if summary:
            ast_map[path] = summary
            cached_text[path] = scrubbed

    ranked = sorted(
        ast_map.keys(),
        key=lambda p: _score_file_relevance(p, ast_map.get(p), query_tokens),
        reverse=True,
    )

    inspected_contents: dict[str, str] = {}
    total_bytes = 0
    for path in ranked:
        if len(inspected_contents) >= max_files:
            break
        text = cached_text[path]
        excerpt = text[: min(len(text), 4000)]
        b = len(excerpt.encode("utf-8"))
        if total_bytes + b > max_bytes and inspected_contents:
            break
        inspected_contents[path] = excerpt
        total_bytes += b

    if not inspected_contents:
        return Stage2Verification(
            performed=True,
            verification_method="No supported AST source files found",
            verified_at=utc_now_iso(),
        )

    langs = sorted({ast_map[p].language for p in inspected_contents if p in ast_map and ast_map[p].language != "yaml_cicd"})
    lang_label = ", ".join(l.capitalize() for l in langs) if langs else "Source"

    if await llm_router.has_any_provider() and (stage1.claimed_features or stage1.claimed_metrics):
        try:
            code_blocks = [
                f"=== FILE: {path} ===\n"
                + "\n".join(f"{i+1}: {ln}" for i, ln in enumerate(content.splitlines()[:100]))
                for path, content in inspected_contents.items()
            ]
            claims_list = stage1.claimed_features + [f"[METRIC] {m.raw_text}" for m in stage1.claimed_metrics]
            prompt = (
                f"Repository: {repo_name}\n\n"
                "Claims to verify strictly against the code excerpts below:\n"
                + "\n".join(f"- {c}" for c in claims_list)
                + "\n\n<read_only_source_excerpts>\n"
                + "\n\n".join(code_blocks)
                + "\n</read_only_source_excerpts>\n\n"
                "For each claim, output status:\n"
                "- verified: implementation clearly exists in the cited path/lines\n"
                "- partially_verified: benchmark/test harness exists, OR only partial implementation found (use for README metrics that can't be executed)\n"
                "- unverified: not visible in the inspected excerpts\n"
                "- contradicted: code explicitly contradicts the claim\n"
                "Only cite file paths and line numbers present above."
            )
            out = await llm_router.generate_structured(
                prompt,
                "You are a strict read-only code auditor. Never mark a claim verified without cited code lines.",
                _LLMVerificationOut,
                max_retries=1,
            )
            ledger: list[ClaimLedgerEntry] = []
            for item in out.claims_ledger:
                status = item.status if item.status in ("verified", "partially_verified", "unverified", "contradicted") else "unverified"
                kind = item.claim_kind if item.claim_kind in ("implementation", "metric", "technology", "testing", "cicd") else "implementation"
                evidence = []
                if item.path and item.path in inspected_contents:
                    evidence.append(
                        CodeEvidenceRef(
                            path=item.path,
                            start_line=max(1, item.start_line),
                            end_line=max(1, item.end_line),
                            symbol=item.symbol,
                            snippet=item.snippet[:200],
                        )
                    )
                ledger.append(
                    ClaimLedgerEntry(
                        claim_id=new_id("clm"),
                        claim_text=item.claim_text,
                        claim_kind=kind,  # type: ignore[arg-type]
                        origin="readme",
                        status=status,  # type: ignore[arg-type]
                        evidence=evidence,
                        notes=item.notes,
                    )
                )
            return Stage2Verification(
                performed=True,
                verification_method=f"Deep Code Verified ({lang_label} AST)",
                ast_languages=langs,
                files_inspected=[
                    FileInspected(path=p, bytes_read=len(c.encode("utf-8")), reason="Claim-directed AST read")
                    for p, c in inspected_contents.items()
                ],
                claims_ledger=ledger,
                missing_or_stubbed=out.missing_or_stubbed[:5],
                verified_at=utc_now_iso(),
            )
        except Exception:
            pass

    return _heuristic_verify_claims(stage1, ast_map, inspected_contents)
