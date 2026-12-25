"""Module 1 Stage 4 — Pure-Python deterministic quote & URL post-verifier (NO LLM)."""

from __future__ import annotations

import re

from backend.models.jd_research import CompanyResearchDossier, ResearchSource, VerifiedClaim


def _normalize_text(text: str) -> str:
    """Normalize whitespace, quotes, dashes, and casing for robust verbatim matching."""
    t = text.lower()
    t = t.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    t = t.replace("—", "-").replace("–", "-")
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def _quote_matches_source(quote: str, source_text: str) -> bool:
    norm_quote = _normalize_text(quote)
    norm_source = _normalize_text(source_text)
    if len(norm_quote) < 12 or not norm_source:
        return False
    if norm_quote in norm_source:
        return True

    # Fallback: >= 0.85 token overlap within source for minor punctuation differences
    q_tokens = re.findall(r"[a-z0-9]+", norm_quote)
    if len(q_tokens) < 4:
        return False
    s_tokens = set(re.findall(r"[a-z0-9]+", norm_source))
    overlap = sum(1 for tok in q_tokens if tok in s_tokens) / len(q_tokens)
    return overlap >= 0.88


def verify_dossier(
    dossier: CompanyResearchDossier,
    full_source_texts: dict[str, str],
) -> CompanyResearchDossier:
    """Deterministically drop any claim whose source_id was not fetched or quote does not match."""
    source_map: dict[str, ResearchSource] = {s.source_id: s for s in dossier.sources}
    omitted = dossier.omitted_unverified_claims_count

    def _filter_claims(claims: list[VerifiedClaim]) -> list[VerifiedClaim]:
        nonlocal omitted
        kept: list[VerifiedClaim] = []
        for claim in claims:
            src = source_map.get(claim.source_id)
            if not src:
                omitted += 1
                continue
            full_text = full_source_texts.get(claim.source_id) or src.retrieved_excerpt
            if not _quote_matches_source(claim.exact_quote, full_text):
                omitted += 1
                continue
            claim.quote_verified = True
            claim.source_display = src.display_url
            claim.source_url = src.url
            kept.append(claim)
        return kept

    dossier.what_they_prefer = _filter_claims(dossier.what_they_prefer)
    dossier.why_they_prefer_it = _filter_claims(dossier.why_they_prefer_it)
    dossier.profiles_that_succeed = _filter_claims(dossier.profiles_that_succeed)
    dossier.omitted_unverified_claims_count = omitted

    non_empty_sections = sum(
        1
        for section in (dossier.what_they_prefer, dossier.why_they_prefer_it, dossier.profiles_that_succeed)
        if len(section) > 0
    )
    if non_empty_sections == 3:
        dossier.grounding_status = "verified"
    elif non_empty_sections >= 1:
        dossier.grounding_status = "partially_verified"
    else:
        dossier.grounding_status = "insufficient_verified_data"

    return dossier
