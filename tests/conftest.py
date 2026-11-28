"""Keep the suite offline. CI does not provide model or vector-store keys."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.pop("GROQ_API_KEY", None)
os.environ.pop("PINECONE_API_KEY", None)

from app import graph

# A developer .env must not restore those keys while tests are collected.
graph._ENV_FILE = Path(__file__).resolve().parents[1] / ".ci-no-env"
