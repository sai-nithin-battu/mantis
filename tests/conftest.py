"""Keep the suite offline. CI does not provide model or vector-store keys."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ.pop("GROQ_API_KEY", None)
os.environ.pop("PINECONE_API_KEY", None)
os.environ["MANTIS_EXPOSURE"] = "local"
os.environ.pop("MANTIS_API_TOKEN", None)
os.environ.pop("MANTIS_MAX_AUDITS", None)
os.environ.pop("MANTIS_RATE_LIMIT_PER_MINUTE", None)
os.environ.setdefault(
    "MANTIS_INDEX_REGISTRY",
    str(Path(tempfile.mkdtemp(prefix="mantis-registry-")) / "inflight.json"),
)

from app import graph

# A developer .env must not restore those keys while tests are collected.
graph._ENV_FILE = Path(__file__).resolve().parents[1] / ".ci-no-env"
