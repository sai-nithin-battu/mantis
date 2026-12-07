"""In-process traces. Nothing is exported to a collector.

The tracer uses an in-memory span exporter. ``OTEL_EXPORTER_OTLP_ENDPOINT``
is ignored. A span that fails to record is counted and then dropped. Span
attributes are request, job, and audit identifiers only. Prompts, page text,
model responses, and credentials are not attributes.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable, Iterator

_exporter: Any = None
_provider: Any = None
_ready = False

_ATTRIBUTES = frozenset({"request_id", "audit_id", "job_id", "stage", "provider", "execution_mode"})


def reset_for_tests() -> None:
    """Install a fresh in-memory exporter."""
    global _exporter, _provider, _ready
    _exporter = None
    _provider = None
    _ready = False
    _install()


def _install() -> None:
    global _exporter, _provider, _ready
    if _ready:
        return
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    raw_limit = (os.getenv("MANTIS_MAX_SPANS") or "200").strip()
    try:
        max_spans = max(1, int(raw_limit))
    except ValueError:
        max_spans = 200
    _exporter = InMemorySpanExporter(max_spans=max_spans)
    _provider = TracerProvider()
    _provider.add_span_processor(SimpleSpanProcessor(_exporter))
    _ready = True


def finished_spans() -> list[Any]:
    """Return spans the in-memory exporter has finished."""
    _install()
    return list(_exporter.get_finished_spans())


def traced(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Record one span around a function. Async functions stay async."""

    def wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
        if asyncio.iscoroutinefunction(fn):

            @wraps(fn)
            async def async_inner(*args: Any, **kwargs: Any) -> Any:
                with span(name):
                    return await fn(*args, **kwargs)

            return async_inner

        @wraps(fn)
        def inner(*args: Any, **kwargs: Any) -> Any:
            with span(name):
                return fn(*args, **kwargs)

        return inner

    return wrap


@contextmanager
def span(name: str, **attributes: object) -> Iterator[Any]:
    """Start a child of the current span. Export failures are swallowed.

    An exception from the wrapped work is not an exporter failure. It
    propagates to the caller.
    """
    try:
        _install()
        tracer = _provider.get_tracer("mantis")
        context = tracer.start_as_current_span(name)
    except Exception:
        from app.observe import note_process

        note_process("exporter_failures")
        yield None
        return
    with context as current:
        for key, value in attributes.items():
            if key in _ATTRIBUTES and isinstance(value, str) and value:
                try:
                    current.set_attribute(key, value[:64])
                except Exception:
                    from app.observe import note_process

                    note_process("exporter_failures")
        yield current
