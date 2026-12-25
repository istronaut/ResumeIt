"""Strictly read-only local directory scanner, repo discovery, and fingerprinting."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Optional

from backend.config import MAX_LOCAL_FILE_READ_BYTES
from backend.models.profile import DEFAULT_IGNORE_GLOBS, LocalDirectoryEntry
from backend.security.path_guard import (
    PathSecurityError,
    ensure_within_root,
    is_ignored_path,
    is_secret_file,
    safe_read_text,
    validate_allowlist_root,
)

REPO_MARKERS = {
    ".git",
    "package.json",
    "go.mod",
    "Cargo.toml",
    "pyproject.toml",
    "requirements.txt",
    "pom.xml",
    "build.gradle",
    "CMakeLists.txt",
    "Makefile",
}


def is_repo_root(directory: Path) -> bool:
    try:
        for entry in os.scandir(directory):
            if entry.name in REPO_MARKERS:
                return True
    except OSError:
        return False
    return False


def discover_local_repos(canonical_root: str, ignore_globs: Optional[list[str]] = None) -> tuple[str, list[Path]]:
    """Return (discovery_mode, [repo_paths]) strictly inside canonical_root."""
    root = Path(validate_allowlist_root(canonical_root))
    ignores = ignore_globs or DEFAULT_IGNORE_GLOBS

    if is_repo_root(root):
        return "single_repo", [root]

    discovered: list[Path] = []
    try:
        for entry in sorted(os.scandir(root), key=lambda e: e.name.lower()):
            if entry.name.startswith(".") or not entry.is_dir(follow_symlinks=False):
                continue
            if is_ignored_path(entry.name, ignores):
                continue
            child = Path(entry.path)
            if is_repo_root(child):
                discovered.append(child)
            else:
                # Scan 1 extra level for grouped workspace layouts (e.g., ~/dev/systems/go/raft)
                try:
                    for sub in sorted(os.scandir(child), key=lambda e: e.name.lower()):
                        if sub.name.startswith(".") or not sub.is_dir(follow_symlinks=False):
                            continue
                        if is_ignored_path(f"{entry.name}/{sub.name}", ignores):
                            continue
                        sub_path = Path(sub.path)
                        if is_repo_root(sub_path):
                            discovered.append(sub_path)
                except OSError:
                    continue
    except OSError:
        pass

    if not discovered:
        return "single_repo", [root]
    return "parent_directory_repos", discovered


def _run_ro_git(repo_path: Path, args: list[str]) -> Optional[str]:
    """Invoke git strictly with read-only flags, disabling hooks and fsmonitor."""
    cmd = [
        "git",
        "--no-optional-locks",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.hooksPath=/dev/null",
        "-C",
        str(repo_path),
        *args,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return None


def compute_local_fingerprint(repo_path: Path, canonical_root: str, ignore_globs: list[str]) -> dict[str, Optional[str]]:
    """Compute a fast fingerprint (git HEAD+status or sorted file manifest Merkle hash)."""
    ensure_within_root(repo_path, canonical_root)
    if (repo_path / ".git").exists():
        head_sha = _run_ro_git(repo_path, ["rev-parse", "HEAD"])
        if head_sha:
            status_out = _run_ro_git(repo_path, ["status", "--porcelain"]) or ""
            status_hash = hashlib.sha256(status_out.encode()).hexdigest()[:16]
            dirty_mtime_parts: list[str] = []
            for line in status_out.splitlines()[:50]:
                rel = line[3:].strip()
                if not rel or is_secret_file(rel):
                    continue
                target = repo_path / rel
                try:
                    st = target.stat()
                    dirty_mtime_parts.append(f"{rel}:{st.st_size}:{st.st_mtime_ns}")
                except OSError:
                    continue
            combined = f"{head_sha}:{status_hash}:{';'.join(sorted(dirty_mtime_parts))}"
            return {
                "method": "local_git_sha",
                "commit_sha": head_sha,
                "merkle_hash": None,
                "fingerprint_hash": hashlib.sha256(combined.encode()).hexdigest(),
            }

    hasher = hashlib.sha256()
    file_count = 0
    for dirpath, dirnames, filenames in os.walk(repo_path, followlinks=False):
        rel_dir = os.path.relpath(dirpath, repo_path)
        dirnames[:] = sorted(
            d for d in dirnames
            if d != ".git" and not is_ignored_path(d if rel_dir == "." else f"{rel_dir}/{d}", ignore_globs)
        )
        for fname in sorted(filenames):
            rel = fname if rel_dir == "." else f"{rel_dir}/{fname}"
            if is_ignored_path(rel, ignore_globs) or is_secret_file(rel):
                continue
            full = Path(dirpath) / fname
            if full.is_symlink():
                continue
            try:
                st = full.stat()
                hasher.update(f"{rel}:{st.st_size}:{st.st_mtime_ns}\n".encode())
                file_count += 1
            except OSError:
                continue
            if file_count >= 5000:
                break
        if file_count >= 5000:
            break

    digest = hasher.hexdigest()
    return {
        "method": "local_merkle_hash",
        "commit_sha": None,
        "merkle_hash": digest,
        "fingerprint_hash": digest,
    }


def list_local_repo_files(repo_path: Path, canonical_root: str, ignore_globs: list[str], max_files: int = 2000) -> list[str]:
    """Enumerate relative file paths inside a local repo safely (read-only, no secret files)."""
    ensure_within_root(repo_path, canonical_root)
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(repo_path, followlinks=False):
        rel_dir = os.path.relpath(dirpath, repo_path)
        dirnames[:] = sorted(
            d for d in dirnames
            if d != ".git" and not is_ignored_path(d if rel_dir == "." else f"{rel_dir}/{d}", ignore_globs)
        )
        for fname in sorted(filenames):
            rel = fname if rel_dir == "." else f"{rel_dir}/{fname}"
            rel = rel.replace("\\", "/")
            if is_ignored_path(rel, ignore_globs) or is_secret_file(rel):
                continue
            full = Path(dirpath) / fname
            if full.is_symlink():
                try:
                    ensure_within_root(full, canonical_root)
                except PathSecurityError:
                    continue
            files.append(rel)
            if len(files) >= max_files:
                return files
    return files


def read_local_repo_file(repo_path: Path, rel_path: str, canonical_root: str, max_bytes: int = MAX_LOCAL_FILE_READ_BYTES) -> Optional[str]:
    """Read a single relative file safely via path_guard."""
    try:
        return safe_read_text(repo_path / rel_path, canonical_root, max_bytes=max_bytes)
    except (PathSecurityError, OSError):
        return None


def make_display_locator(repo_path: Path, root_entry: LocalDirectoryEntry) -> str:
    """Format a compact readable locator matching Folio cards (e.g., local/systems/raft-kv)."""
    root = Path(root_entry.canonical_path)
    try:
        rel = os.path.relpath(str(repo_path), str(root))
    except ValueError:
        rel = repo_path.name
    root_name = root.name
    if rel in (".", ""):
        return f"local/{root_name}"
    return f"local/{root_name}/{rel.replace(os.sep, '/')}"
