"""Module 3 — Jinja2 LaTeX renderer with strict escaping and custom template validation."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from jinja2 import Environment

from backend.llm.router import llm_router
from backend.models.resume import CanonicalResumeContent, LatexTemplateManifest, TemplateSlot

_LATEX_SPECIAL_MAP = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}

_UNICODE_REPLACEMENTS = {
    "—": "---",
    "–": "--",
    "“": "``",
    "”": "''",
    "’": "'",
    "‘": "`",
    "·": r"$\cdot$",
    "•": r"$\bullet$",
    "µ": r"$\mu$",
    "≤": r"$\leq$",
    "≥": r"$\geq$",
    "→": r"$\rightarrow$",
    "×": r"$\times$",
}

_DANGEROUS_TEX_PATTERNS = [
    re.compile(r"\\write18\b", re.IGNORECASE),
    re.compile(r"\\immediate\s*\\write", re.IGNORECASE),
    re.compile(r"\\directlua\b", re.IGNORECASE),
    re.compile(r"\\openout\b", re.IGNORECASE),
    re.compile(r"\\(?:input|include)\s*\{\s*/", re.IGNORECASE),
]


def escape_latex(value: object) -> str:
    """Escape arbitrary text safely for LaTeX compilation."""
    if value is None:
        return ""
    text = str(value)
    # Escape special LaTeX chars first (before introducing math-mode unicode commands)
    out_chars: list[str] = []
    for ch in text:
        if ch in _LATEX_SPECIAL_MAP:
            out_chars.append(_LATEX_SPECIAL_MAP[ch])
        elif ch in _UNICODE_REPLACEMENTS:
            out_chars.append(_UNICODE_REPLACEMENTS[ch])
        else:
            out_chars.append(ch)
    return "".join(out_chars)


def validate_safe_latex_source(tex_source: str) -> list[str]:
    """Return list of safety violations found in a LaTeX source file."""
    issues: list[str] = []
    for pat in _DANGEROUS_TEX_PATTERNS:
        if pat.search(tex_source):
            issues.append(f"Blocked unsafe LaTeX directive matching {pat.pattern!r}.")
    return issues


def detect_template_engine(tex_source: str) -> str:
    if re.search(r"\\usepackage(\[[^\]]*\])?\{fontspec\}", tex_source):
        return "xelatex"
    return "pdflatex"


def extract_required_packages(tex_source: str) -> list[str]:
    pkgs: list[str] = []
    for match in re.finditer(r"\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}", tex_source):
        for name in match.group(1).split(","):
            clean = name.strip()
            if clean and clean not in pkgs:
                pkgs.append(clean)
    return pkgs


def inspect_custom_template(tex_source: str) -> tuple[str, list[str], list[TemplateSlot], list[str]]:
    """Inspect an uploaded .tex file: return (engine, packages, slots, missing_packages)."""
    engine = detect_template_engine(tex_source)
    packages = extract_required_packages(tex_source)
    slots: list[TemplateSlot] = []
    for match in re.finditer(r"\\section\*?\{([^}]+)\}", tex_source):
        slots.append(TemplateSlot(section=match.group(1).strip(), start_marker=match.group(0)))

    missing: list[str] = []
    kpsewhich = shutil.which("kpsewhich")
    if kpsewhich:
        import subprocess

        for pkg in packages:
            proc = subprocess.run([kpsewhich, f"{pkg}.sty"], capture_output=True, text=True, timeout=3, check=False)
            if proc.returncode != 0:
                missing.append(pkg)
    return engine, packages, slots, missing


def _make_jinja_env() -> Environment:
    env = Environment(
        block_start_string=r"\BLOCK{",
        block_end_string="}",
        variable_start_string=r"\VAR{",
        variable_end_string="}",
        comment_start_string=r"\#{",
        comment_end_string="}",
        line_statement_prefix="%%",
        line_comment_prefix="%#",
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
    )
    env.filters["latex"] = escape_latex
    return env


def render_jinja_template(template_source: str, content: CanonicalResumeContent) -> str:
    """Populate a built-in Jinja2-annotated .tex template cleanly."""
    env = _make_jinja_env()
    tpl = env.from_string(template_source)

    skills_ctx = [
        {"category": g.category, "items": g.items, "items_line": ", ".join(g.items)}
        for g in content.skills_grouped
    ]
    return tpl.render(
        header=content.header,
        education=content.education,
        experience=content.experience,
        projects=[p.model_dump() for p in content.projects],
        credentials_and_achievements=[c.model_dump() for c in content.credentials_and_achievements],
        skills_grouped=skills_ctx,
    )


async def render_template(
    manifest: LatexTemplateManifest,
    template_path: Path,
    content: CanonicalResumeContent,
) -> str:
    """Render either a structured Jinja2 built-in template or a custom uploaded .tex template."""
    template_source = template_path.read_text(encoding="utf-8")
    if manifest.render_mode == "jinja_structured":
        return render_jinja_template(template_source, content)

    if await llm_router.has_any_provider():
        prompt = (
            "Populate the uploaded LaTeX template below with ONLY the verified JSON content provided. "
            "Preserve the template's exact preamble, macros, and layout structure. "
            "Do NOT invent facts, projects, dates, or metrics. Properly escape LaTeX special characters. "
            "Return ONLY the complete raw .tex source with no markdown fences.\n\n"
            f"TEMPLATE:\n{template_source}\n\n"
            f"VERIFIED_CONTENT_JSON:\n{content.model_dump_json(indent=2)}"
        )
        res = await llm_router.generate_text(
            prompt,
            system_prompt="You are a LaTeX template populator. Return only valid, compilable LaTeX.",
            temperature=0.0,
        )
        raw = res["text"].strip()
        raw = re.sub(r"^```(?:latex|tex)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw).strip()
        return raw

    raise RuntimeError(
        "Custom uploaded .tex templates without Jinja markers require an active LLM provider to map slots."
    )
