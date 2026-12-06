"""Provider-independent model selection.

The default execution mode is the offline rules reviewer. Hosted inference
runs only when ``MANTIS_LIVE_INFERENCE=1``, the provider is ``groq``, the
model is on the allowlist, and ``GROQ_API_KEY`` is set. A missing key, a
quota error, or an unknown provider does not switch to another hosted model.

LiteLLM is not used. A second abstraction would add telemetry defaults and a
proxy option this desk does not need. Ollama is accepted as a provider name
only when a local server is already running. This module does not download
a model and does not claim an Ollama call succeeded unless that call returns.

Application limits do not stop a provider from billing an account. A Groq
project still needs its own spend cap and key restriction.
"""

from __future__ import annotations

import os
from typing import Any

from app.tokens import measure

PROVIDERS = frozenset({"offline", "groq", "mock", "ollama"})
GROQ_MODELS = frozenset({"openai/gpt-oss-120b", "openai/gpt-oss-20b"})
_PRIMARY = "openai/gpt-oss-120b"
_SECONDARY = "openai/gpt-oss-20b"

_calls = 0
_audit_calls: dict[str, int] = {}
_circuit_open = False
_circuit_reason = ""


class GatewayError(RuntimeError):
    """A model call was refused or failed before a response was accepted."""

    def __init__(self, failure: str, message: str) -> None:
        super().__init__(message)
        self.failure = failure


def reset_for_tests() -> None:
    """Clear process counters and the circuit. Tests call this."""
    global _calls, _circuit_open, _circuit_reason
    _calls = 0
    _audit_calls.clear()
    _circuit_open = False
    _circuit_reason = ""


def circuit_open() -> bool:
    return _circuit_open


def _limit(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = default
    return max(0, value)


def requested_provider() -> str:
    """Return the configured provider. An unknown name is rejected."""
    name = (os.getenv("MANTIS_PROVIDER") or "offline").strip().lower()
    if name not in PROVIDERS:
        raise GatewayError("configuration", f"Unknown provider: {name}")
    return name


def live_enabled() -> bool:
    return (os.getenv("MANTIS_LIVE_INFERENCE") or "").strip() == "1"


def _allow_model(provider: str, model: str) -> None:
    if provider == "groq" and model not in GROQ_MODELS:
        raise GatewayError("configuration", "The Groq model is not on the allowlist.")
    if provider == "ollama" and not model:
        raise GatewayError("configuration", "An Ollama model name is required.")


def classify_failure(exc: BaseException) -> str:
    """Map a provider error to one failure class."""
    if isinstance(exc, GatewayError):
        return exc.failure
    if isinstance(exc, TimeoutError):
        return "timeout"
    status = getattr(exc, "status_code", None)
    if status is None:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
    text = str(exc).lower()
    if status in {401, 403} or "authentication" in text or "invalid api key" in text:
        return "authentication"
    if status == 402 or "quota" in text or "insufficient_quota" in text:
        return "quota"
    if status == 429 or "rate limit" in text:
        return "rate_limit"
    if status == 408 or "timeout" in text or "timed out" in text:
        return "timeout"
    if "invalid structured" in text or "schema" in text:
        return "invalid_response"
    return "unavailable"


def _open_circuit(reason: str) -> None:
    global _circuit_open, _circuit_reason
    _circuit_open = True
    _circuit_reason = reason


def _note(name: str) -> None:
    from app.observe import note_process

    note_process(name)


def _offline(degraded: bool, reason: str) -> Any:
    from app.offline import OfflineReviewer

    model = OfflineReviewer()
    model.execution_mode = "offline"
    model.provider = "offline"
    model.llm_inference = False
    model.degraded = degraded
    model.degrade_reason = reason
    model.active_model = "rules"
    return model


def _mock(failure: str) -> Any:
    from app.offline import OfflineReviewer

    class _Mock(OfflineReviewer):
        def invoke(self, messages: Any, **kwargs: Any) -> Any:
            if failure == "timeout":
                raise TimeoutError("mock timeout")
            if failure == "authentication":
                raise GatewayError("authentication", "mock authentication failure")
            if failure == "quota":
                raise GatewayError("quota", "mock quota exhaustion")
            if failure == "rate_limit":
                raise GatewayError("rate_limit", "mock rate limit")
            if failure == "invalid_response":
                raise GatewayError("invalid_response", "mock invalid structured response")
            if failure == "unavailable":
                raise GatewayError("unavailable", "mock provider unavailable")
            return super().invoke(messages, **kwargs)

    model = _Mock()
    model.execution_mode = "mock"
    model.provider = "mock"
    model.llm_inference = False
    model.degraded = False
    model.active_model = "mock"
    model.offline = False
    return model


def _ollama_reachable() -> bool:
    """True when a local Ollama process responds. No model is downloaded."""
    import urllib.request

    base = (os.getenv("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
    try:
        with urllib.request.urlopen(base + "/api/tags", timeout=0.3) as response:
            return response.status == 200
    except Exception:
        return False


def build_model(audit_id: str = "") -> Any:
    """Select a model for one audit. The default is the offline reviewer."""
    provider = requested_provider()
    if provider == "offline":
        return _offline(False, "")
    if provider == "mock":
        return _prepare_limited(_mock((os.getenv("MANTIS_MOCK_FAILURE") or "").strip()), audit_id)
    if provider == "ollama":
        model_name = (os.getenv("MANTIS_OLLAMA_MODEL") or "").strip()
        _allow_model("ollama", model_name)
        if not _ollama_reachable():
            raise GatewayError("unavailable", "Ollama is not running locally. No model was downloaded.")
        raise GatewayError(
            "unavailable",
            "A local Ollama server answered, but this build does not call it.",
        )
    if not live_enabled():
        return _offline(False, "live_inference_disabled")
    if _circuit_open:
        _note("fallbacks")
        return _offline(True, _circuit_reason or "circuit_open")
    key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not key:
        _note("auth_failures")
        raise GatewayError("authentication", "GROQ_API_KEY is not set.")
    model_name = (os.getenv("GROQ_MODEL") or _PRIMARY).strip()
    _allow_model("groq", model_name)
    from app.graph import GroqModelRouter, _build_groq

    fallback_name = None if model_name == _SECONDARY else _SECONDARY
    fallback = _build_groq(fallback_name, key) if fallback_name else None
    router = GroqModelRouter(_build_groq(model_name, key), fallback, model_name, fallback_name)
    router.execution_mode = "groq"
    router.provider = "groq"
    router.llm_inference = True
    router.degraded = False
    return _prepare_limited(router, audit_id)


def _prepare_limited(model: Any, audit_id: str) -> Any:
    """Wrap invoke so process and per-audit caps apply before a provider call."""
    original = model.invoke

    def invoke(messages: Any, **kwargs: Any) -> Any:
        _consume(audit_id, messages)
        attempts = _limit("MANTIS_MAX_RETRIES", 1)
        last: BaseException | None = None
        for attempt in range(attempts + 1):
            try:
                response = original(messages, **kwargs)
                _attach_usage(model, messages, response)
                return response
            except Exception as exc:
                last = exc
                failure = classify_failure(exc)
                _note("provider_failures")
                if failure == "authentication":
                    _note("auth_failures")
                    raise GatewayError("authentication", "Authentication failed.") from exc
                if failure == "quota":
                    _open_circuit("quota")
                    _note("fallbacks")
                    raise GatewayError("quota", "Quota exhaustion stopped hosted inference.") from exc
                if failure == "invalid_response":
                    raise GatewayError("invalid_response", "The structured response was rejected.") from exc
                if attempt >= attempts:
                    break
                _note("retries")
        assert last is not None
        failure = classify_failure(last)
        if failure in {"timeout", "rate_limit", "unavailable"}:
            _note("fallbacks")
            raise GatewayError(failure, "The provider did not return a usable response.") from last
        raise GatewayError(failure, "The model call failed.") from last

    model.invoke = invoke  # type: ignore[method-assign]
    return model


def _consume(audit_id: str, messages: Any) -> None:
    global _calls
    process_cap = _limit("MANTIS_MAX_PROCESS_CALLS", 100)
    audit_cap = _limit("MANTIS_MAX_MODEL_CALLS", 4)
    request_cap = _limit("MANTIS_MAX_REQUEST_CHARS", 12000)
    text = _message_text(messages)
    if len(text) > request_cap:
        raise GatewayError("limit", "The model request exceeds the configured size.")
    if _calls >= process_cap:
        raise GatewayError("limit", "The process model-call limit has been reached.")
    if audit_id:
        used = _audit_calls.get(audit_id, 0)
        if used >= audit_cap:
            raise GatewayError("limit", "The per-audit model-call limit has been reached.")
        _audit_calls[audit_id] = used + 1
    _calls += 1


def _message_text(messages: Any) -> str:
    if isinstance(messages, str):
        return messages
    parts: list[str] = []
    if isinstance(messages, list):
        for item in messages:
            content = getattr(item, "content", item)
            parts.append(str(content))
    return "\n".join(parts)


def _attach_usage(model: Any, messages: Any, response: Any) -> None:
    from app.observe import usage_from_message

    usage = usage_from_message(response)
    model.last_measurement = measure(_message_text(messages), provider_usage=usage)


def health() -> dict[str, Any]:
    """Operational view. It does not include secrets or document text."""
    try:
        provider = requested_provider()
    except GatewayError:
        provider = "rejected"
    return {
        "status": "ok",
        "execution_mode": "offline" if provider in {"offline", "rejected"} or not live_enabled() else provider,
        "configured_provider": provider,
        "live_inference": live_enabled(),
        "circuit_open": _circuit_open,
        "circuit_reason": _circuit_reason,
        "process_model_calls": _calls,
        "hosted_inference": "disabled" if not live_enabled() else "enabled",
    }
