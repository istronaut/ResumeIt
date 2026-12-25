"""Pre-LLM regex secret redaction for source code, READMEs, and configs."""

from __future__ import annotations

import re

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----")),
    ("GITHUB_PAT", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("GITHUB_FINE_PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}\b")),
    ("GOOGLE_API_KEY", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("OPENAI_LIKE_KEY", re.compile(r"\bsk-[A-Za-z0-9\-_]{20,}\b")),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b")),
    (
        "GENERIC_ASSIGNED_SECRET",
        re.compile(
            r"(?i)(api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|password|passwd)\s*[:=]\s*['\"]([^'\"]{12,})['\"]"
        ),
    ),
]


def scrub_secrets(text: str) -> tuple[str, int]:
    """Redact potential secrets from text before sending to an LLM. Returns (scrubbed_text, count)."""
    if not text:
        return text, 0
    total = 0
    out = text
    for label, pattern in _SECRET_PATTERNS:
        if label == "GENERIC_ASSIGNED_SECRET":
            def _repl(match: re.Match[str]) -> str:
                nonlocal total
                val = match.group(2)
                if "your_" in val.lower() or "example" in val.lower():
                    return match.group(0)
                total += 1
                return f'{match.group(1)}="[REDACTED_SECRET]"'

            out = pattern.sub(_repl, out)
        else:
            out, count = pattern.subn(f"[REDACTED_{label}]", out)
            total += count
    return out, total
