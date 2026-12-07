"""Token measurements. Estimates and provider counts stay separate.

``estimated_tokens`` is ``characters // 4``. ``actual_tokens`` is a local
``cl100k_base`` count when that encoding is already installed. Neither value
is the provider's context limit. Provider-reported counts stay null until a
response includes them. This module does not download a tokeniser.
"""

from __future__ import annotations

import os
from typing import Any

_encoder: Any = None
_encoder_error: str | None = None


def _encoder_or_none() -> Any:
    global _encoder, _encoder_error
    if _encoder is not None or _encoder_error is not None:
        return _encoder
    try:
        import tiktoken

        _encoder = tiktoken.get_encoding("cl100k_base")
    except Exception as exc:
        _encoder_error = exc.__class__.__name__
        _encoder = None
    return _encoder


def measure(text: str, *, provider_usage: dict[str, Any] | None = None) -> dict[str, Any]:
    """Count one string and attach provider usage when the provider sent it."""
    characters = len(text)
    estimated = characters // 4
    encoder = _encoder_or_none()
    actual = None if encoder is None else len(encoder.encode(text))
    usage = provider_usage or {}
    output_limit = (os.getenv("MANTIS_MAX_OUTPUT_TOKENS") or "1024").strip()
    try:
        configured_output_limit = int(output_limit)
    except ValueError:
        configured_output_limit = 1024
    return {
        "characters": characters,
        "estimated_tokens": estimated,
        "actual_tokens": actual,
        "token_count_method": "tiktoken_cl100k_base" if actual is not None else "character_estimate",
        "provider_input_tokens": usage.get("input_tokens") if isinstance(usage.get("input_tokens"), int) else None,
        "provider_output_tokens": usage.get("output_tokens") if isinstance(usage.get("output_tokens"), int) else None,
        "configured_output_limit": configured_output_limit,
        "estimate_is_provider_limit": False,
    }
