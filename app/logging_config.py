"""Logging setup for the API process.

JSON is the default. Each record is one line on stderr. This process does
not open a log file. Set ``MANTIS_LOG_FORMAT=text`` for a single-line text
record during local debugging. Collectors should cap volume and retain logs
for a short window, such as 14 days. Do not log exception tracebacks here:
provider and parser messages can echo document text.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

from app import __version__
from app.observe import sanitise


class JsonFormatter(logging.Formatter):
    """Emit one structured object per log record."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "event": sanitise(record.getMessage()),
            "service": "mantis",
            "version": __version__,
        }
        extra = getattr(record, "mantis", None)
        if isinstance(extra, dict):
            for key, value in extra.items():
                if value is not None:
                    payload[str(key)] = value
        return json.dumps(payload, ensure_ascii=True)


class _RedactFilter(logging.Filter):
    """Strip control characters and bearer values from records this process emits."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            return True
        cleaned = str(sanitise(rendered))
        if cleaned != rendered:
            record.msg = cleaned
            record.args = ()
        return True


def configure_logging() -> None:
    """Attach one stderr handler to the Mantis logger. Safe to call more than once.

    SDK loggers stay at WARNING so request bodies are not emitted at DEBUG.
    A handler error is reported by the logging module and is not re-raised,
    so a logging fault cannot replace the audit error.
    """
    logger = logging.getLogger("mantis")
    logger.handlers.clear()
    logger.propagate = False
    handler = logging.StreamHandler()
    handler.addFilter(_RedactFilter())
    if (os.getenv("MANTIS_LOG_FORMAT") or "json").strip().lower() == "text":
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    else:
        handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    level_name = (os.getenv("MANTIS_LOG_LEVEL") or "INFO").upper()
    logger.setLevel(getattr(logging, level_name, logging.INFO))
    for name in (
        "uvicorn.access",
        "httpx",
        "httpcore",
        "openai",
        "langchain",
        "langchain_groq",
        "groq",
        "pinecone",
        "urllib3",
    ):
        external = logging.getLogger(name)
        external.setLevel(logging.WARNING)
        if not any(isinstance(item, _RedactFilter) for item in external.filters):
            external.addFilter(_RedactFilter())
