"""Logging setup for the API process.

Plain text is the local default. Set ``MANTIS_LOG_FORMAT=json`` in ECS so
CloudWatch receives one JSON object per line.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    """Emit one structured object per log record."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=True)


def configure_logging() -> None:
    """Attach one handler to the Mantis logger. Safe to call more than once."""
    logger = logging.getLogger("mantis")
    logger.handlers.clear()
    logger.propagate = False
    handler = logging.StreamHandler()
    if (os.getenv("MANTIS_LOG_FORMAT") or "").strip().lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
    level_name = (os.getenv("MANTIS_LOG_LEVEL") or "INFO").upper()
    logger.setLevel(getattr(logging, level_name, logging.INFO))
