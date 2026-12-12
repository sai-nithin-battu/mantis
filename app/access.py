"""Local and network access for one Mantis process.

Local mode does not authenticate callers. It is safe only when the process
is bound to 127.0.0.1. Localhost is not an authentication boundary.

Network mode requires a shared secret. That secret is not a user identity,
not RBAC, and not tenant isolation. Anyone who has it can upload, read every
audit, and spend the model quota.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import threading
import time
from collections.abc import Mapping

_MIN_TOKEN_LENGTH = 43
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "testserver", "::1"})
_LOOPBACK_BINDS = frozenset({"127.0.0.1", "localhost", "::1"})
_PLACEHOLDER_MARKERS = (
    "changeme",
    "placeholder",
    "replace-me",
    "replace_me",
    "your-token",
    "your_token",
    "insert-token",
    "example-token",
    "password",
)
_MAX_REQUEST_BYTES = 16 * 1024 * 1024 + 64 * 1024
_PROTECTED_PREFIXES = ("/api/",)
_PUBLIC_API = frozenset({"/health", "/health/operations"})
_DOC_PATHS = frozenset({"/docs", "/redoc", "/openapi.json"})
_RATE_LOCK = threading.Lock()
_RATE_HITS: list[float] = []
_BUDGET_LOCK = threading.Lock()
_AUDITS_STARTED = 0


class AccessConfigurationError(RuntimeError):
    """Network mode is not safe to start."""


def exposure() -> str:
    """Return local, demo, or network. Any other value refuses to run."""
    raw = (os.getenv("MANTIS_EXPOSURE") or "local").strip().lower()
    if raw not in {"local", "demo", "network"}:
        raise AccessConfigurationError("MANTIS_EXPOSURE must be local, demo, or network.")
    return raw


def token_is_acceptable(token: str) -> bool:
    """True for a long, varied secret that is not an obvious placeholder.

    Length does not prove entropy. ``secrets.token_urlsafe(32)`` is the
    supported way to generate the value. This check only rejects shapes that
    are clearly not that kind of secret.
    """
    if len(token) < _MIN_TOKEN_LENGTH or token != token.strip():
        return False
    if len(set(token)) < 8:
        return False
    folded = token.casefold()
    return not any(marker in folded for marker in _PLACEHOLDER_MARKERS)


def assert_configuration() -> None:
    """Fail closed before serving when network mode or the desk cap is misconfigured."""
    from app.database import desk_byte_cap

    try:
        desk_byte_cap()
    except ValueError as exc:
        raise AccessConfigurationError(str(exc)) from exc
    if exposure() != "network":
        return
    token = os.getenv("MANTIS_API_TOKEN") or ""
    if not token_is_acceptable(token):
        raise AccessConfigurationError(
            "Network mode requires MANTIS_API_TOKEN from secrets.token_urlsafe(32). "
            "Length alone is not enough: placeholders and low-variety values are refused. "
            "Refusing to start."
        )


def bind_is_loopback(host: str) -> bool:
    """True for the addresses the supported launcher may use in local mode."""
    return host.strip().lower() in _LOOPBACK_BINDS


def validate_launch(host: str) -> None:
    """Refuse an unsafe bind before the supported launcher starts Uvicorn.

    This runs only for ``python -m app.serve``. An independently launched
    ASGI server is not inspected or stopped by this function.
    """
    if exposure() == "local" and not bind_is_loopback(host):
        raise AccessConfigurationError(
            "Local mode is unauthenticated. The supported launcher only binds "
            "to 127.0.0.1, localhost, or ::1. Refusing to start."
        )
    assert_configuration()


def content_length_allows(raw: str | None, *, limit: int = _MAX_REQUEST_BYTES) -> bool:
    """False when Content-Length is unreadable or above the request cap.

    A missing header is allowed. The upload reader still stops at the per-file cap.
    """
    if raw is None or raw == "":
        return True
    try:
        size = int(raw)
    except ValueError:
        return False
    return 0 <= size <= limit


def reset_limits() -> None:
    """Clear in-process counters. Tests use this. It is not a quota reset."""
    global _AUDITS_STARTED
    with _RATE_LOCK:
        _RATE_HITS.clear()
    with _BUDGET_LOCK:
        _AUDITS_STARTED = 0


def caller_is_authorised(headers: Mapping[str, str]) -> bool:
    """True when network mode presents the shared secret.

    The comparison is constant time over SHA-256 digests. The secret is never
    read from the query string. Local mode does not call this.
    """
    header = headers.get("authorization") or headers.get("Authorization") or ""
    scheme, separator, presented = header.partition(" ")
    if separator != " " or scheme != "Bearer" or not presented or " " in presented:
        return False
    expected = os.getenv("MANTIS_API_TOKEN") or ""
    if not token_is_acceptable(expected):
        return False
    return hmac.compare_digest(
        hashlib.sha256(presented.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


def origin_is_allowed(origin: str | None, *, scheme: str, netloc: str, host: str) -> bool:
    """Allow a missing Origin, or an Origin that matches this response host.

    The port is kept, so ``http://127.0.0.1:8000`` matches a desk on that
    port. A browser on another site sends its own Origin. Refusing that does
    not authenticate the caller. Curl on the same machine sends no Origin.
    """
    if not origin:
        return True
    presented = origin.rstrip("/")
    allowed = {
        f"{scheme}://{netloc}".rstrip("/"),
        f"{scheme}://{host}".rstrip("/"),
    }
    return presented in allowed


def https_is_required(*, scheme: str, hostname: str | None) -> bool:
    """Network mode on a non-local host must be HTTPS.

    127.0.0.1, localhost, and the test client may use HTTP. A deployed name
    may not.
    """
    if exposure() not in {"network", "demo"}:
        return False
    host = (hostname or "").lower()
    if host in _LOCAL_HOSTS:
        return False
    return scheme != "https"


def rate_limit_allows() -> bool:
    """Count one API call against the in-process per-minute limit.

    The limit is not shared across machines and it does not guarantee a
    provider free-tier quota.
    """
    try:
        limit = int(os.getenv("MANTIS_RATE_LIMIT_PER_MINUTE") or "30")
    except ValueError:
        limit = 30
    if limit < 1:
        return False
    now = time.monotonic()
    with _RATE_LOCK:
        while _RATE_HITS and now - _RATE_HITS[0] >= 60:
            _RATE_HITS.pop(0)
        if len(_RATE_HITS) >= limit:
            return False
        _RATE_HITS.append(now)
    return True


def audit_budget_allows() -> bool:
    """Reserve one audit against MANTIS_MAX_AUDITS, when that cap is set."""
    global _AUDITS_STARTED
    raw = (os.getenv("MANTIS_MAX_AUDITS") or "").strip()
    if not raw:
        return True
    try:
        limit = int(raw)
    except ValueError:
        return False
    if limit < 1:
        return False
    with _BUDGET_LOCK:
        if _AUDITS_STARTED >= limit:
            return False
        _AUDITS_STARTED += 1
    return True


_DEMO_PUBLIC_API = frozenset({"/api/audit", "/api/audit/sample", "/api/metrics"})


def path_requires_auth(path: str) -> bool:
    """Protected API routes. Health, the desk, and static files stay public."""
    if path in _PUBLIC_API or path in _DOC_PATHS:
        return False
    return path.startswith(_PROTECTED_PREFIXES)


def request_needs_token(path: str) -> bool:
    """True when this path needs the shared secret.

    Network mode protects every API path. Demo mode protects stored audits,
    jobs, and any other API path. The synchronous audit routes and the
    aggregate metrics stay open so the public desk can run without placing
    the secret in the page.
    """
    mode = exposure()
    if mode == "local" or not path_requires_auth(path):
        return False
    if mode == "demo" and path in _DEMO_PUBLIC_API:
        return False
    return mode in {"demo", "network"}


def docs_are_hidden(path: str) -> bool:
    """Network and demo modes do not publish the generated API schema."""
    return exposure() in {"network", "demo"} and path in _DOC_PATHS


def _host_only(value: str) -> str:
    """Return a hostname without a port or brackets."""
    text = value.strip().lower()
    if text.startswith("["):
        end = text.find("]")
        return text[1:end] if end > 1 else text
    if text.count(":") == 1:
        return text.split(":", 1)[0]
    return text


def on_render() -> bool:
    """True when Render set ``RENDER=true``. Do not set this locally."""
    return (os.getenv("RENDER") or "").strip().lower() == "true"


def on_azure() -> bool:
    """True when Azure Container Apps injected its hostname.

    Do not set ``CONTAINER_APP_HOSTNAME`` on a laptop. The platform sets it.
    A caller cannot change it by sending a header.
    """
    return bool((os.getenv("CONTAINER_APP_HOSTNAME") or "").strip())


def platform_https() -> bool:
    """True when the platform's own public URL is HTTPS.

    The container still receives plain HTTP from the platform proxy. Render
    uses ``RENDER_EXTERNAL_URL``. Azure Container Apps uses
    ``CONTAINER_APP_HOSTNAME`` and terminates TLS at the ingress. A
    caller-supplied ``X-Forwarded-Proto`` stays ignored unless
    ``MANTIS_TRUSTED_PROXIES`` names the immediate peer.
    """
    if on_render():
        return (os.getenv("RENDER_EXTERNAL_URL") or "").strip().lower().startswith("https://")
    return on_azure()


def allowed_hosts() -> set[str]:
    """Hosts this process will answer.

    Loopback and the test client are always included. Add public names with
    ``MANTIS_ALLOWED_HOSTS``. Render's own hostname is included when
    ``RENDER_EXTERNAL_HOSTNAME`` is set. A name that is not listed is rejected.
    """
    hosts = set(_LOCAL_HOSTS)
    render_host = _host_only(os.getenv("RENDER_EXTERNAL_HOSTNAME") or "")
    if render_host:
        hosts.add(render_host)
    azure_host = _host_only(os.getenv("CONTAINER_APP_HOSTNAME") or "")
    if azure_host:
        hosts.add(azure_host)
    extra = os.getenv("MANTIS_ALLOWED_HOSTS") or ""
    for item in extra.split(","):
        host = _host_only(item)
        if host:
            hosts.add(host)
    return hosts


def trusted_proxy_peers() -> set[str]:
    """Immediate client addresses whose forwarding headers may be read.

    The set comes from ``MANTIS_TRUSTED_PROXIES``. It is empty by default, so
    a caller-supplied ``X-Forwarded-*`` or ``Forwarded`` header is ignored.
    """
    raw = os.getenv("MANTIS_TRUSTED_PROXIES") or ""
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def effective_transport(
    *,
    scheme: str,
    hostname: str | None,
    netloc: str,
    peer: str | None,
    headers: Mapping[str, str],
) -> tuple[str, str, str]:
    """Return scheme, hostname, and origin netloc.

    Forwarding headers count only when the immediate peer is trusted. Only
    the first value is read, and the scheme must be http or https. The
    ``Forwarded`` header is not read.
    """
    seen_scheme = (scheme or "").lower()
    host = _host_only(hostname or "")
    origin_netloc = netloc
    peer_name = (peer or "").strip().lower()
    if peer_name and peer_name in trusted_proxy_peers():
        proto = headers.get("x-forwarded-proto") or headers.get("X-Forwarded-Proto") or ""
        proto = proto.split(",")[0].strip().lower()
        if proto in {"http", "https"}:
            seen_scheme = proto
        forwarded = headers.get("x-forwarded-host") or headers.get("X-Forwarded-Host") or ""
        forwarded_value = forwarded.split(",")[0].strip()
        forwarded_host = _host_only(forwarded_value)
        if forwarded_host:
            host = forwarded_host
            origin_netloc = forwarded_value
    if platform_https() and seen_scheme == "http":
        seen_scheme = "https"
    return seen_scheme, host, origin_netloc


def host_is_allowed(host: str, *, path: str | None = None) -> bool:
    """True when this host is loopback, the test client, or explicitly allowed.

    Internal health probes may send a replica IP as Host. That is accepted
    only for the public health paths.
    """
    name = _host_only(host)
    if name in allowed_hosts():
        return True
    if path in _PUBLIC_API:
        try:
            ipaddress.ip_address(name)
            return True
        except ValueError:
            return False
    return False
