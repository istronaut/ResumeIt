"""Local filesystem allowlist, symlink escape guard, and secret-file blocklist."""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path

FORBIDDEN_SYSTEM_ROOTS = {
    Path("/"),
    Path("/etc"),
    Path("/usr"),
    Path("/var"),
    Path("/proc"),
    Path("/sys"),
    Path("/dev"),
    Path("/boot"),
    Path("/root"),
}

SECRET_FILENAME_PATTERNS = [
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.keystore",
    "*.jks",
    "id_rsa",
    "id_rsa.*",
    "id_ed25519",
    "id_ed25519.*",
    "id_ecdsa*",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "credentials.json",
    "service-account*.json",
    "*.tfstate",
    "*.tfstate.*",
    "*.kdbx",
]

SECRET_RELATIVE_PATH_PATTERNS = [
    ".git/config",
    ".aws/credentials",
    ".ssh/*",
]


class PathSecurityError(ValueError):
    """Raised when a path violates read-only allowlist or safety rules."""


def validate_allowlist_root(raw_path: str) -> str:
    """Validate and return the canonical realpath for a user-specified directory."""
    if not raw_path or not raw_path.strip():
        raise PathSecurityError("Directory path cannot be empty.")

    expanded = os.path.expanduser(raw_path.strip())
    candidate = Path(expanded)
    if not candidate.exists():
        raise PathSecurityError(f"Directory does not exist: {raw_path}")
    if not candidate.is_dir():
        raise PathSecurityError(f"Path is not a directory: {raw_path}")

    canonical = Path(os.path.realpath(candidate))
    if canonical in FORBIDDEN_SYSTEM_ROOTS:
        raise PathSecurityError(f"Refusing broad system root as source: {canonical}")

    home = Path(os.path.realpath(os.path.expanduser("~")))
    if canonical == home:
        raise PathSecurityError("Refusing bare home directory; select a specific projects folder instead.")

    if not os.access(canonical, os.R_OK | os.X_OK):
        raise PathSecurityError(f"Directory is not readable: {canonical}")

    return str(canonical)


def ensure_within_root(target_path: str | Path, canonical_root: str | Path) -> Path:
    """Verify target_path resolves strictly inside canonical_root (blocks symlink escapes)."""
    root = Path(os.path.realpath(canonical_root))
    target = Path(os.path.realpath(target_path))
    try:
        common = os.path.commonpath([str(root), str(target)])
    except ValueError as exc:
        raise PathSecurityError("Path crosses filesystem roots.") from exc
    if common != str(root):
        raise PathSecurityError(f"Symlink or path escape blocked: {target_path}")
    return target


def is_secret_file(relative_path: str) -> bool:
    """Return True if a relative path matches the secret-file blocklist."""
    norm = relative_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    basename = os.path.basename(norm)
    lowered_base = basename.lower()
    lowered_norm = norm.lower()

    # Explicitly allow safe example env files
    if lowered_base in (".env.example", ".env.sample", ".env.template"):
        return False

    for pat in SECRET_FILENAME_PATTERNS:
        if fnmatch.fnmatch(lowered_base, pat):
            return True
    for pat in SECRET_RELATIVE_PATH_PATTERNS:
        if fnmatch.fnmatch(lowered_norm, pat):
            return True
    return False


def is_ignored_path(relative_path: str, ignore_globs: list[str]) -> bool:
    """Check if any segment or full relative path matches ignore_globs."""
    norm = relative_path.replace("\\", "/").strip("/")
    if not norm:
        return False
    parts = norm.split("/")
    for pattern in ignore_globs:
        pat = pattern.strip().strip("/")
        if not pat:
            continue
        if "/" in pat:
            if fnmatch.fnmatch(norm, pat) or fnmatch.fnmatch(norm, f"{pat}/*") or f"/{pat}/" in f"/{norm}/":
                return True
        else:
            if any(fnmatch.fnmatch(part, pat) for part in parts):
                return True
    return False


def safe_read_text(target_path: str | Path, canonical_root: str | Path, max_bytes: int = 256 * 1024) -> str:
    """Strictly read-only file reader enforcing root containment and secret blocklist."""
    root = Path(os.path.realpath(canonical_root))
    raw_target = Path(target_path)
    if raw_target.is_symlink():
        resolved = ensure_within_root(raw_target, root)
    else:
        resolved = ensure_within_root(raw_target, root)

    rel = os.path.relpath(str(resolved), str(root))
    if is_secret_file(rel):
        raise PathSecurityError(f"Blocked secret file from reading: {rel}")
    if not resolved.is_file():
        raise PathSecurityError(f"Not a regular file: {rel}")

    with open(resolved, "rb") as fh:
        data = fh.read(max_bytes)
    if b"\x00" in data[:1024]:
        raise PathSecurityError(f"Skipped binary file: {rel}")
    return data.decode("utf-8", errors="replace")
