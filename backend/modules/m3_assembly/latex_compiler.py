"""Module 3 — Sandboxed TeX Live compiler with structured log parsing and page-count inspection."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

from pypdf import PdfReader

from backend.config import LATEX_COMPILE_TIMEOUT_SECONDS
from backend.models.resume import CompilationLogError, CompilationResult
from backend.modules.m3_assembly.latex_renderer import validate_safe_latex_source

_ERROR_LINE_RE = re.compile(r"^(.+?\.tex):(\d+):\s*(.+)$", re.MULTILINE)
_FALLBACK_ERROR_RE = re.compile(r"^!\s*(.+)$", re.MULTILINE)
_OVERFULL_RE = re.compile(r"Overfull \\hbox", re.MULTILINE)
_UNDERFULL_RE = re.compile(r"Underfull \\hbox", re.MULTILINE)


def parse_latex_log(log_text: str) -> tuple[list[CompilationLogError], list[str], int, int]:
    errors: list[CompilationLogError] = []
    warnings: list[str] = []

    for match in _ERROR_LINE_RE.finditer(log_text):
        line_no = int(match.group(2))
        msg = match.group(3).strip()
        errors.append(CompilationLogError(line=line_no, message=msg))

    if not errors:
        for match in _FALLBACK_ERROR_RE.finditer(log_text):
            errors.append(CompilationLogError(line=None, message=match.group(1).strip()))

    overfull = len(_OVERFULL_RE.findall(log_text))
    underfull = len(_UNDERFULL_RE.findall(log_text))
    for line in log_text.splitlines():
        if "Warning:" in line and len(warnings) < 12:
            warnings.append(line.strip()[:220])
    return errors[:10], warnings, overfull, underfull


def compile_latex_sandboxed(
    latex_source: str,
    engine: str = "pdflatex",
    output_pdf_path: Optional[Path] = None,
    timeout: float = LATEX_COMPILE_TIMEOUT_SECONDS,
) -> CompilationResult:
    """Compile LaTeX source inside an isolated temp directory with -no-shell-escape."""
    t0 = time.monotonic()
    safety_issues = validate_safe_latex_source(latex_source)
    if safety_issues:
        return CompilationResult(
            status="error",
            engine_used=engine,
            duration_ms=int((time.monotonic() - t0) * 1000),
            log_errors=[CompilationLogError(line=1, message=msg) for msg in safety_issues],
        )

    binary = shutil.which(engine) or shutil.which("pdflatex")
    if not binary:
        return CompilationResult(
            status="error",
            engine_used=engine,
            duration_ms=int((time.monotonic() - t0) * 1000),
            log_errors=[CompilationLogError(message=f"TeX engine '{engine}' is not installed on PATH.")],
        )

    env = os.environ.copy()
    env["openin_any"] = "p"
    env["openout_any"] = "p"
    env["shell_escape"] = "0"

    with tempfile.TemporaryDirectory(prefix="resumeit_tex_") as tmpdir:
        tmp = Path(tmpdir)
        tex_file = tmp / "resume.tex"
        pdf_file = tmp / "resume.pdf"
        log_file = tmp / "resume.log"
        tex_file.write_text(latex_source, encoding="utf-8")

        cmd = [
            binary,
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-no-shell-escape",
            "-file-line-error",
            "-output-directory",
            str(tmp),
            str(tex_file),
        ]

        stdout_text = ""
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(tmp),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            stdout_text = proc.stdout or ""
            # Second pass only when cross-references / rerun requested and pass 1 succeeded
            if proc.returncode == 0 and pdf_file.exists():
                log_p1 = log_file.read_text(encoding="utf-8", errors="replace") if log_file.exists() else stdout_text
                if "Rerun to get" in log_p1:
                    proc = subprocess.run(
                        cmd,
                        cwd=str(tmp),
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=timeout,
                        check=False,
                    )
        except subprocess.TimeoutExpired:
            return CompilationResult(
                status="timeout",
                engine_used=Path(binary).name,
                duration_ms=int((time.monotonic() - t0) * 1000),
                log_errors=[CompilationLogError(message=f"LaTeX compilation timed out after {timeout:.0f}s.")],
            )

        log_text = log_file.read_text(encoding="utf-8", errors="replace") if log_file.exists() else stdout_text
        errors, warnings, overfull, underfull = parse_latex_log(log_text)

        if proc.returncode != 0 or not pdf_file.exists():
            if not errors:
                errors = [CompilationLogError(message="LaTeX compilation failed without producing a PDF.")]
            return CompilationResult(
                status="error",
                engine_used=Path(binary).name,
                duration_ms=int((time.monotonic() - t0) * 1000),
                overfull_hbox_count=overfull,
                underfull_hbox_count=underfull,
                log_errors=errors,
                log_warnings=warnings,
            )

        page_count = 1
        try:
            page_count = len(PdfReader(str(pdf_file)).pages)
        except Exception:
            pass

        saved_pdf_path: Optional[str] = None
        if output_pdf_path is not None:
            output_pdf_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pdf_file, output_pdf_path)
            saved_pdf_path = str(output_pdf_path)

        return CompilationResult(
            status="success",
            engine_used=Path(binary).name,
            duration_ms=int((time.monotonic() - t0) * 1000),
            page_count=page_count,
            overfull_hbox_count=overfull,
            underfull_hbox_count=underfull,
            pdf_path=saved_pdf_path,
            log_errors=[],
            log_warnings=warnings,
        )
