"""Local FastEmbed cache check. This module does not download weights.

The desk embeds with ``BAAI/bge-small-en-v1.5`` through FastEmbed. The copy
observed in this workspace is the ONNX quantised snapshot published as
``Qdrant/bge-small-en-v1.5-onnx-Q``, revision
``aa8f8b060edb00e03bfdd08813a2949946c8ba55``. A different snapshot can still
load if FastEmbed accepts it. This check only looks for a non-empty snapshot
directory. It does not contact Hugging Face.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

MODEL_ID = "BAAI/bge-small-en-v1.5"
ONNX_REPO = "Qdrant/bge-small-en-v1.5-onnx-Q"
OBSERVED_REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"


def cache_path() -> Path:
    return Path(os.getenv("FASTEMBED_CACHE_PATH") or "/tmp/fastembed_cache")


def snapshot_dir() -> Path:
    return cache_path() / "models--Qdrant--bge-small-en-v1.5-onnx-Q" / "snapshots"


def available() -> bool:
    """True when a snapshot directory contains at least one file."""
    root = snapshot_dir()
    if not root.is_dir():
        return False
    return any(path.is_file() for path in root.rglob("*"))


def requirement_message() -> str:
    return (
        "INTEGRATION PREREQUISITE UNAVAILABLE: the local FastEmbed cache for "
        f"{MODEL_ID} ({ONNX_REPO}) is not at {cache_path()}. "
        "Dense retrieval was not executed. Weights were not downloaded. "
        "Copy an existing cache to FASTEMBED_CACHE_PATH and keep HF_HUB_OFFLINE=1. "
        f"The snapshot used for the local measurements is {OBSERVED_REVISION}."
    )


def main() -> int:
    if available():
        print(f"FastEmbed cache present at {cache_path()} for {MODEL_ID}")
        return 0
    print(requirement_message(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
