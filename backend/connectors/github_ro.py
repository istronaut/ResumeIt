"""Strictly read-only GitHub REST API connector with scope auditing."""

from __future__ import annotations

import base64
import hashlib
import json
import subprocess
from typing import Any, Optional

from backend.config import ENV_GITHUB_TOKEN, SECRETS_PATH
from backend.models.common import utc_now_iso
from backend.models.profile import GitHubSourceConfig
from backend.security.http_guard import ReadOnlyGitHubClient

WRITE_SCOPE_PREFIXES = ("write:", "delete:", "admin:", "delete_repo", "workflow", "codespace", "project", "gist")


def _load_secrets() -> dict[str, str]:
    if not SECRETS_PATH.exists():
        return {}
    try:
        return json.loads(SECRETS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_secrets(secrets: dict[str, str]) -> None:
    SECRETS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SECRETS_PATH.write_text(json.dumps(secrets, indent=2), encoding="utf-8")
    try:
        SECRETS_PATH.chmod(0o600)
    except OSError:
        pass


def get_stored_github_token() -> Optional[str]:
    secrets = _load_secrets()
    tok = secrets.get("github_token", "").strip()
    if tok:
        return tok
    if ENV_GITHUB_TOKEN and "your_" not in ENV_GITHUB_TOKEN.lower():
        return ENV_GITHUB_TOKEN
    return None


def clear_stored_github_token() -> None:
    secrets = _load_secrets()
    secrets.pop("github_token", None)
    _save_secrets(secrets)


def detect_gh_cli_token() -> Optional[str]:
    """Optionally read an existing gh CLI token if the user explicitly opts in."""
    try:
        proc = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except Exception:
        pass
    return None


def _token_last4(token: str) -> str:
    return token[-4:] if len(token) >= 4 else "****"


def _analyze_scopes(token: str, raw_scopes_header: str) -> tuple[list[str], bool, Optional[str]]:
    if token.startswith("github_pat_"):
        # Fine-grained PATs do not return X-OAuth-Scopes; permissions are scoped per-repo on GitHub.
        return ["fine_grained (client GET-only)"], False, None

    scopes = [s.strip() for s in raw_scopes_header.split(",") if s.strip()]
    if not scopes:
        return ["public_repo:read"], False, None

    write_found = [
        s for s in scopes if s == "repo" or s == "public_repo" or s.startswith(WRITE_SCOPE_PREFIXES)
    ]
    if write_found:
        return (
            scopes,
            True,
            f"Classic token carries write-capable scope(s): {', '.join(write_found)}. "
            "Prefer a fine-grained PAT with Contents: Read-only. Client enforces GET-only.",
        )
    return scopes, False, None


async def verify_and_connect_github(
    auth_mode: str,
    token: Optional[str] = None,
    include_private: bool = False,
    include_forks: bool = False,
) -> GitHubSourceConfig:
    """Verify GitHub credentials via GET /user and store token strictly outside SQLite."""
    resolved_token = (token or "").strip()
    if auth_mode == "gh_cli" and not resolved_token:
        resolved_token = detect_gh_cli_token() or ""
    if not resolved_token:
        raise ValueError("No GitHub token provided (and no gh CLI token detected).")

    client = ReadOnlyGitHubClient(resolved_token)
    resp = await client.get("/user")
    if resp.status_code != 200:
        raise ValueError(f"GitHub authentication failed (HTTP {resp.status_code}). Verify your read-only token.")

    user_data = resp.json()
    username = user_data.get("login", "")
    raw_scopes = resp.headers.get("X-OAuth-Scopes", "")
    scopes, write_detected, warning = _analyze_scopes(resolved_token, raw_scopes)

    secrets = _load_secrets()
    secrets["github_token"] = resolved_token
    _save_secrets(secrets)

    return GitHubSourceConfig(
        connected=True,
        auth_mode="fine_grained_pat" if resolved_token.startswith("github_pat_") else (
            "gh_cli" if auth_mode == "gh_cli" else "classic_pat"
        ),
        username=username,
        token_configured=True,
        token_last4=_token_last4(resolved_token),
        verified_scopes=scopes,
        write_access_detected=write_detected,
        read_only_warning=warning,
        include_private=include_private,
        include_forks=include_forks,
        last_verified_at=utc_now_iso(),
    )


class GitHubReadOnlyConnector:
    """Enumerates repositories and reads trees/files strictly via GET."""

    def __init__(self, token: Optional[str] = None):
        self.token = token or get_stored_github_token()
        self.client = ReadOnlyGitHubClient(self.token)

    async def list_repositories(
        self,
        username: Optional[str] = None,
        include_private: bool = False,
        include_forks: bool = False,
        max_repos: int = 50,
    ) -> list[dict[str, Any]]:
        repos: list[dict[str, Any]] = []
        if self.token and include_private:
            endpoint = "/user/repos?per_page=100&sort=updated&affiliation=owner,collaborator"
        elif username:
            endpoint = f"/users/{username}/repos?per_page=100&sort=updated&type=owner"
        else:
            endpoint = "/user/repos?per_page=100&sort=updated&type=owner"

        resp = await self.client.get(endpoint)
        if resp.status_code != 200:
            return []
        for item in resp.json():
            if not include_forks and item.get("fork"):
                continue
            if item.get("archived"):
                continue
            repos.append(
                {
                    "repo_full_name": item["full_name"],
                    "name": item["name"],
                    "default_branch": item.get("default_branch", "main"),
                    "html_url": item.get("html_url", ""),
                    "description": item.get("description") or "",
                    "language": item.get("language"),
                    "pushed_at": item.get("pushed_at"),
                }
            )
            if len(repos) >= max_repos:
                break
        return repos

    async def get_fingerprint(self, repo_full_name: str, branch: str = "main") -> dict[str, str]:
        resp = await self.client.get(f"/repos/{repo_full_name}/commits/{branch}")
        if resp.status_code != 200:
            return {"commit_sha": "", "tree_sha": "", "fingerprint_hash": hashlib.sha256(repo_full_name.encode()).hexdigest()}
        data = resp.json()
        commit_sha = data.get("sha", "")
        tree_sha = (data.get("commit") or {}).get("tree", {}).get("sha", "")
        fp_hash = hashlib.sha256(f"{commit_sha}:{tree_sha}".encode()).hexdigest()
        return {"commit_sha": commit_sha, "tree_sha": tree_sha, "fingerprint_hash": fp_hash}

    async def get_tree(self, repo_full_name: str, tree_sha_or_branch: str) -> tuple[list[str], bool]:
        resp = await self.client.get(f"/repos/{repo_full_name}/git/trees/{tree_sha_or_branch}?recursive=1")
        if resp.status_code != 200:
            return [], False
        data = resp.json()
        files = [entry["path"] for entry in data.get("tree", []) if entry.get("type") == "blob"]
        return files, bool(data.get("truncated", False))

    async def read_file(self, repo_full_name: str, path: str, ref: Optional[str] = None, max_bytes: int = 256 * 1024) -> Optional[str]:
        query = f"?ref={ref}" if ref else ""
        resp = await self.client.get(f"/repos/{repo_full_name}/contents/{path.lstrip('/')}{query}")
        if resp.status_code != 200:
            return None
        data = resp.json()
        if isinstance(data, list):
            return None
        if data.get("size", 0) > max_bytes:
            return None
        content = data.get("content", "")
        encoding = data.get("encoding", "")
        if encoding == "base64" and content:
            try:
                raw = base64.b64decode(content)
                if b"\x00" in raw[:1024]:
                    return None
                return raw.decode("utf-8", errors="replace")
            except Exception:
                return None
        return None
