"""Module 3 — Unified diff builder for Agent LaTeX edit proposals."""

from __future__ import annotations

import difflib


def build_unified_diff(original: str, proposed: str, filename: str = "resume.tex") -> str:
    diff_lines = difflib.unified_diff(
        original.splitlines(keepends=True),
        proposed.splitlines(keepends=True),
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
        n=2,
    )
    return "".join(diff_lines)
