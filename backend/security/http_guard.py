"""HTTP security guards: GET-only GitHub client and SSRF-safe public URL fetcher."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpx

from backend.config import MAX_WEB_FETCH_BYTES, WEB_FETCH_TIMEOUT_SECONDS


class ReadOnlyViolationError(PermissionError):
    """Raised when code attempts a non-read-only HTTP operation on a source."""


class UnsafeUrlError(ValueError):
    """Raised when a URL fails SSRF validation."""


class ReadOnlyGitHubClient:
    """Strict GET/HEAD-only HTTP wrapper for GitHub REST API requests."""

    def __init__(self, token: str | None = None, base_url: str = "https://api.github.com"):
        self.base_url = base_url.rstrip("/")
        self._headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ResumeIt-ReadOnly-Indexer/0.1",
        }
        if token:
            self._headers["Authorization"] = f"Bearer {token}"

    async def request(self, method: str, path_or_url: str, **kwargs) -> httpx.Response:
        upper = method.upper()
        if upper not in ("GET", "HEAD"):
            raise ReadOnlyViolationError(
                f"Blocked non-read-only GitHub request: {upper} {path_or_url}. "
                "ResumeIt enforces strictly read-only source access."
            )
        url = path_or_url if path_or_url.startswith("http") else f"{self.base_url}/{path_or_url.lstrip('/')}"
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc.endswith(("api.github.com", "raw.githubusercontent.com")):
            raise UnsafeUrlError(f"Refusing GitHub client request to unexpected host: {parsed.netloc}")
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            return await client.request(upper, url, headers=self._headers, **kwargs)

    async def get(self, path_or_url: str, **kwargs) -> httpx.Response:
        return await self.request("GET", path_or_url, **kwargs)


def validate_public_url(url: str) -> str:
    """Block non-HTTP(S) schemes and private/loopback/link-local IP targets (SSRF protection)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise UnsafeUrlError(f"Unsupported URL scheme: {parsed.scheme!r}. Only http/https allowed.")
    host = parsed.hostname
    if not host:
        raise UnsafeUrlError("URL is missing a hostname.")
    if host.lower() in ("localhost", "localhost.localdomain"):
        raise UnsafeUrlError("Refusing to fetch localhost URL.")

    try:
        addr_info = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise UnsafeUrlError(f"Could not resolve hostname: {host}") from exc

    for entry in addr_info:
        ip_str = entry[4][0]
        ip = ipaddress.ip_address(ip_str)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise UnsafeUrlError(f"Refusing to fetch non-public IP address ({ip_str}) for host {host}.")
    return url.strip()


async def safe_public_get(
    url: str,
    timeout: float = WEB_FETCH_TIMEOUT_SECONDS,
    max_bytes: int = MAX_WEB_FETCH_BYTES,
    headers: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    """Perform an SSRF-checked HTTPS/HTTP GET returning (status_code, final_url, text_body)."""
    checked_url = validate_public_url(url)
    req_headers = {
        "User-Agent": "Mozilla/5.0 (compatible; ResumeIt-Research/0.1; +https://localhost)",
        "Accept": "text/html,application/json,text/plain;q=0.9,*/*;q=0.5",
    }
    if headers:
        req_headers.update(headers)

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        current = checked_url
        for _ in range(4):
            validate_public_url(current)
            async with client.stream("GET", current, headers=req_headers) as resp:
                if resp.status_code in (301, 302, 303, 307, 308) and "location" in resp.headers:
                    from urllib.parse import urljoin

                    current = urljoin(current, resp.headers["location"])
                    continue
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        chunks.append(chunk[: max(0, max_bytes - (total - len(chunk)))])
                        break
                    chunks.append(chunk)
                raw = b"".join(chunks)
                encoding = resp.encoding or "utf-8"
                return resp.status_code, str(resp.url), raw.decode(encoding, errors="replace")
        raise UnsafeUrlError("Too many redirects while fetching URL.")
