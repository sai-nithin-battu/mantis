"""Sanitised provider failures.

The record keeps a category, an HTTP status, a short provider code, the
stage, the model id, the attempt, whether another attempt is allowed, and a
provider request id. It does not keep the exception text. Provider messages
can repeat prompts, document lines, and credentials.
"""

from __future__ import annotations

import re
from typing import Any

from app.gateway import classify_failure

_CODE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_REQUEST = re.compile(r"^[A-Za-z0-9_-]{6,80}$")
_MODELS = frozenset({"openai/gpt-oss-120b", "openai/gpt-oss-20b", "rules", "mock", "unknown"})
_STAGES = frozenset({"extractor", "auditor", "pipeline"})
_CATEGORIES = frozenset(
    {
        "authentication",
        "quota",
        "rate_limit",
        "timeout",
        "unavailable",
        "invalid_response",
        "limit",
        "provider",
    }
)
_RETRYABLE = frozenset({"timeout", "rate_limit", "unavailable"})


def describe_provider_failure(
    exc: BaseException,
    *,
    stage: str,
    model: str,
    attempt: int,
) -> dict[str, Any]:
    """Return one failure record. The exception text is not copied."""
    category = classify_failure(exc)
    if category not in _CATEGORIES:
        category = "provider"
    safe_stage = stage if stage in _STAGES else "pipeline"
    safe_model = model if model in _MODELS else "unknown"
    safe_attempt = attempt if isinstance(attempt, int) and 1 <= attempt <= 8 else 1
    return {
        "category": category,
        "http_status": _http_status(exc),
        "provider_code": _provider_code(exc),
        "stage": safe_stage,
        "model": safe_model,
        "attempt": safe_attempt,
        "retry_eligible": category in _RETRYABLE,
        "provider_request_id": _request_id(exc),
    }


def _http_status(exc: BaseException) -> int | None:
    for candidate in (exc, exc.__cause__):
        if candidate is None:
            continue
        status = getattr(candidate, "status_code", None)
        if isinstance(status, int) and 100 <= status <= 599:
            return status
        response = getattr(candidate, "response", None)
        status = getattr(response, "status_code", None)
        if isinstance(status, int) and 100 <= status <= 599:
            return status
    return None


def _provider_code(exc: BaseException) -> str | None:
    for candidate in (exc, exc.__cause__):
        if candidate is None:
            continue
        code = getattr(candidate, "code", None)
        body = getattr(candidate, "body", None)
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict) and error.get("code"):
                code = error.get("code")
        if isinstance(code, str) and _CODE.fullmatch(code):
            return code
    return None


def _request_id(exc: BaseException) -> str | None:
    for candidate in (exc, exc.__cause__):
        if candidate is None:
            continue
        response = getattr(candidate, "response", None)
        headers = getattr(response, "headers", None)
        if headers is None or not hasattr(headers, "get"):
            continue
        value = headers.get("x-request-id")
        if isinstance(value, str) and _REQUEST.fullmatch(value):
            return value
    return None
