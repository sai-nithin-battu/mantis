"""Structured logs and in-process counters.

Logs go to stderr as one JSON object per line. This module does not open a
log file, and it does not talk to Langfuse, OpenTelemetry, or Prometheus.

Request and audit ids live in ``contextvars``. A thread started without
``contextvars.copy_context()`` does not see them. The audit graph runs in the
request task, so the ids stay with that audit.
"""

from __future__ import annotations

import contextvars
import logging
import os
import re
import threading
import time
from typing import Any

from app import __version__

SERVICE = "mantis"
_REQUEST_ID = contextvars.ContextVar("mantis_request_id", default="")
_CLIENT_CORRELATION_ID = contextvars.ContextVar("mantis_client_correlation_id", default="")
_AUDIT_ID = contextvars.ContextVar("mantis_audit_id", default="")
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,32}$")
_ALLOWED = frozenset(
    {
        "request_id",
        "client_correlation_id",
        "audit_id",
        "stage",
        "duration_ms",
        "outcome",
        "error_category",
        "provider",
        "retrieval_backend",
        "fallback",
        "token_usage",
        "inference_requests",
        "http_status",
        "provider_code",
        "model",
        "attempt",
        "retry_eligible",
        "provider_request_id",
    }
)
_ERROR_CATEGORIES = frozenset(
    {
        "configuration",
        "authentication",
        "limit",
        "parse",
        "provider",
        "retrieval",
        "persistence",
        "cleanup",
        "internal",
    }
)
_LOCK = threading.RLock()
_GAUGE_SET: set[str] = set()
_DURATIONS: dict[str, list[int]] = {
    "job": [],
    "retrieval": [],
    "model": [],
    "verification": [],
    "parse": [],
}
_PROCESS = {
    "audits_started": 0,
    "audits_succeeded": 0,
    "audits_failed": 0,
    "provider_failures": 0,
    "fallbacks": 0,
    "auth_failures": 0,
    "rate_limit_rejections": 0,
    "limit_rejections": 0,
    "cleanup_failures": 0,
    "inference_requests": 0,
    "inferences_with_usage": 0,
    "input_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0,
    "expected_rejections": 0,
    "retries": 0,
    "verified_findings": 0,
    "unverified_findings": 0,
    "review_pending": 0,
    "context_limited": 0,
    "context_incomplete": 0,
    "lease_losses": 0,
    "interrupted_jobs": 0,
    "exporter_failures": 0,
    "queue_depth": 0,
}


def current_request_id() -> str:
    """Return the server request id bound to this task, or an empty string."""
    return _REQUEST_ID.get()


def current_client_correlation_id() -> str:
    """Return the caller's correlation id when it was accepted."""
    return _CLIENT_CORRELATION_ID.get()


def current_audit_id() -> str:
    """Return the audit id bound to this task, or an empty string."""
    return _AUDIT_ID.get()


def bind_request_id(value: str) -> contextvars.Token[str]:
    """Attach the server request id to the current task."""
    return _REQUEST_ID.set(value)


def bind_client_correlation_id(value: str) -> contextvars.Token[str]:
    """Attach an accepted client correlation id. Empty means none was accepted."""
    return _CLIENT_CORRELATION_ID.set(value)


def reset_client_correlation_id(token: contextvars.Token[str]) -> None:
    """Restore the previous client correlation id."""
    _CLIENT_CORRELATION_ID.reset(token)


def reset_request_id(token: contextvars.Token[str]) -> None:
    """Restore the previous request id."""
    _REQUEST_ID.reset(token)


def bind_audit_id(value: str) -> contextvars.Token[str]:
    """Attach one audit id to the current task."""
    return _AUDIT_ID.set(value)


def reset_audit_id(token: contextvars.Token[str]) -> None:
    """Restore the previous audit id."""
    _AUDIT_ID.reset(token)


def client_correlation_id(raw: str | None) -> str:
    """Return a client correlation id only when it is a short safe token.

    Newlines, spaces, and long values are rejected so a caller cannot forge
    a second log line. The result is never used as the server request id.
    """
    if raw and _REQUEST_ID_PATTERN.fullmatch(raw):
        return raw
    return ""


def secrets_token() -> str:
    """Mint a server request id. Split out so tests can see the shape."""
    import secrets

    return secrets.token_hex(8)


def mint_request_id() -> str:
    """Return a new server request id for one incoming request."""
    return secrets_token()


def sanitise(value: object) -> object:
    """Drop control characters and known secrets from one log value."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float):
        return value
    text = str(value)
    cleaned = "".join(character if character.isprintable() else " " for character in text)
    cleaned = " ".join(cleaned.split())
    for secret in _secret_values():
        if secret and secret in cleaned:
            cleaned = cleaned.replace(secret, "[redacted]")
    if "bearer " in cleaned.casefold():
        cleaned = re.sub(r"(?i)bearer\s+\S+", "Bearer [redacted]", cleaned)
    return cleaned[:180]


def _secret_values() -> tuple[str, ...]:
    names = ("MANTIS_API_TOKEN", "GROQ_API_KEY", "PINECONE_API_KEY")
    return tuple(os.getenv(name) or "" for name in names)


def log_event(
    event: str,
    *,
    level: int = logging.INFO,
    stage: str | None = None,
    duration_ms: int | None = None,
    outcome: str | None = None,
    error_category: str | None = None,
    provider: str | None = None,
    retrieval_backend: str | None = None,
    fallback: str | None = None,
    token_usage: str | None = None,
    inference_requests: int | None = None,
    http_status: int | None = None,
    provider_code: str | None = None,
    model: str | None = None,
    attempt: int | None = None,
    retry_eligible: bool | None = None,
    provider_request_id: str | None = None,
) -> None:
    """Write one structured event. The event name is the message.

    Fields that are not relevant are omitted. Exception text is not accepted.
    Provider failures pass a category, status, code, model, attempt, retry
    flag, and request id. They do not pass the provider message.
    """
    if error_category is not None and error_category not in _ERROR_CATEGORIES:
        error_category = "internal"
    fields: dict[str, object] = {
        "stage": stage,
        "duration_ms": duration_ms,
        "outcome": outcome,
        "error_category": error_category,
        "provider": provider,
        "retrieval_backend": retrieval_backend,
        "fallback": fallback,
        "token_usage": token_usage,
        "inference_requests": inference_requests,
        "http_status": http_status,
        "provider_code": provider_code,
        "model": model,
        "attempt": attempt,
        "retry_eligible": retry_eligible,
        "provider_request_id": provider_request_id,
    }
    payload = {
        key: sanitise(value)
        for key, value in fields.items()
        if value is not None and key in _ALLOWED
    }
    request_id = current_request_id()
    correlation = current_client_correlation_id()
    audit_id = current_audit_id()
    if request_id:
        payload["request_id"] = sanitise(request_id)
    if correlation:
        payload["client_correlation_id"] = sanitise(correlation)
    if audit_id:
        payload["audit_id"] = sanitise(audit_id)
    try:
        logging.getLogger("mantis").log(level, str(sanitise(event)), extra={"mantis": payload})
    except Exception:
        return


def elapsed_ms(started: float) -> int:
    """Milliseconds since a ``time.perf_counter`` reading. Never negative."""
    return max(0, int(round((time.perf_counter() - started) * 1000)))


def note_process(name: str, amount: int = 1) -> None:
    """Increment one in-process counter. Unknown names are ignored."""
    if name not in _PROCESS or amount < 1:
        return
    with _LOCK:
        _PROCESS[name] += amount


def note_duration(name: str, duration_ms: int) -> None:
    """Record one stage duration. An empty list means no measurement, not zero."""
    if name not in _DURATIONS or duration_ms < 0:
        return
    with _LOCK:
        bucket = _DURATIONS[name]
        bucket.append(duration_ms)
        if len(bucket) > 200:
            del bucket[0]


def set_gauge(name: str, value: int) -> None:
    """Set a process gauge such as queue depth. This is not a counter."""
    if name not in _PROCESS or value < 0:
        return
    with _LOCK:
        _GAUGE_SET.add(name)
        _PROCESS[name] = value


def duration_summary(name: str) -> dict[str, object]:
    """Summarise one duration list. No samples stay null rather than zero."""
    with _LOCK:
        values = list(_DURATIONS.get(name, []))
    if not values:
        return {"count": 0, "median_ms": None, "note": "no measurements in this process"}
    ordered = sorted(values)
    median = ordered[(len(ordered) - 1) // 2]
    note = "sample below 20; do not treat this as a service level"
    if len(values) >= 20:
        note = "process sample"
    return {"count": len(values), "median_ms": median, "note": note}


def record_usage(usage: dict[str, Any] | None, *, provider: str) -> str:
    """Count one inference. Missing usage stays unavailable, not zero."""
    note_process("inference_requests")
    if not usage:
        return "unavailable"
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    total_tokens = usage.get("total_tokens")
    if not any(isinstance(item, int) for item in (input_tokens, output_tokens, total_tokens)):
        return "unavailable"
    with _LOCK:
        _PROCESS["inferences_with_usage"] += 1
        if isinstance(input_tokens, int):
            _PROCESS["input_tokens"] += input_tokens
        if isinstance(output_tokens, int):
            _PROCESS["output_tokens"] += output_tokens
        if isinstance(total_tokens, int):
            _PROCESS["total_tokens"] += total_tokens
    return "measured"


def measured_token_total() -> int:
    """Return provider-reported tokens accumulated in this process."""
    with _LOCK:
        return int(_PROCESS["total_tokens"])


def usage_coverage() -> dict[str, int]:
    """Count hosted calls that did and did not report token usage."""
    with _LOCK:
        requests = int(_PROCESS["inference_requests"])
        reported = int(_PROCESS["inferences_with_usage"])
    return {
        "requests": requests,
        "reported": reported,
        "unavailable": max(0, requests - reported),
    }


def reset_process_metrics() -> None:
    """Clear in-process counters. Tests use this. It does not touch SQLite."""
    with _LOCK:
        for key in _PROCESS:
            _PROCESS[key] = 0
        for key in _DURATIONS:
            _DURATIONS[key].clear()
        _GAUGE_SET.clear()


def process_snapshot() -> dict[str, object]:
    """Return counters since this process started, plus how to read them.

    Token totals are null when no inference reported usage. A null is not a
    measured zero and it is not the provider's remaining quota.
    """
    with _LOCK:
        values = dict(_PROCESS)
        gauges = set(_GAUGE_SET)
    started = int(values["audits_started"])
    succeeded = int(values["audits_succeeded"])
    reported = int(values["inferences_with_usage"])
    inferences = int(values["inference_requests"])
    if reported == 0 or reported != inferences:
        token_state = "unavailable"
        input_tokens = None
        output_tokens = None
        total_tokens = None
    else:
        token_state = "measured"
        input_tokens = int(values["input_tokens"])
        output_tokens = int(values["output_tokens"])
        total_tokens = int(values["total_tokens"])
    success_rate = None if started == 0 else succeeded / started
    return {
        "window": "process",
        "source": "memory",
        "audits_started": started,
        "audits_succeeded": succeeded,
        "audits_failed": int(values["audits_failed"]),
        "success_rate": success_rate,
        "provider_failures": int(values["provider_failures"]),
        "fallbacks": int(values["fallbacks"]),
        "auth_failures": int(values["auth_failures"]),
        "rate_limit_rejections": int(values["rate_limit_rejections"]),
        "limit_rejections": int(values["limit_rejections"]),
        "cleanup_failures": int(values["cleanup_failures"]),
        "inference_requests": inferences,
        "token_usage": token_state,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "expected_rejections": int(values["expected_rejections"]),
        "retries": int(values["retries"]),
        "verified_findings": int(values["verified_findings"]),
        "unverified_findings": int(values["unverified_findings"]),
        "review_pending": int(values["review_pending"]),
        "context_limited": int(values["context_limited"]),
        "context_incomplete": int(values["context_incomplete"]),
        "lease_losses": int(values["lease_losses"]),
        "interrupted_jobs": int(values["interrupted_jobs"]),
        "exporter_failures": int(values["exporter_failures"]),
        "queue_depth": None if "queue_depth" not in gauges else int(values["queue_depth"]),
        "durations": {name: duration_summary(name) for name in ("job", "retrieval", "model", "verification", "parse")},
        "note": (
            "These counters die with the process. "
            "They are not the provider's remaining free-tier quota. "
            "token_usage is unavailable unless every inference in this process reported tokens. "
            "A duration with no samples is missing, not a measured zero. "
            "Samples below 20 are too small for a latency target."
        ),
    }


def usage_from_message(message: object) -> dict[str, Any] | None:
    """Read provider-reported token counts. Missing fields stay absent."""
    metadata = getattr(message, "usage_metadata", None)
    if isinstance(metadata, dict):
        found = {
            key: metadata.get(key)
            for key in ("input_tokens", "output_tokens", "total_tokens")
            if isinstance(metadata.get(key), int)
        }
        if found:
            return found
    response_metadata = getattr(message, "response_metadata", None)
    if isinstance(response_metadata, dict):
        token_usage = response_metadata.get("token_usage")
        if isinstance(token_usage, dict):
            mapping = {
                "input_tokens": token_usage.get("prompt_tokens", token_usage.get("input_tokens")),
                "output_tokens": token_usage.get("completion_tokens", token_usage.get("output_tokens")),
                "total_tokens": token_usage.get("total_tokens"),
            }
            found = {key: value for key, value in mapping.items() if isinstance(value, int)}
            if found:
                return found
    return None
