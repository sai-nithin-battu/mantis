"""Fail if a tracked file contains a credential marker.

The markers are split so this file does not contain a complete token prefix
as one literal. A match is printed and the process exits 1. This is not a
substitute for a hosted secret scanner.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKERS = (
    "gh" + "p_",
    "github_" + "pat_",
    "AK" + "IA",
    "BEGIN " + "RSA PRIVATE KEY",
    "BEGIN " + "OPENSSH PRIVATE KEY",
    "x-access-" + "token",
)


def main() -> int:
    tracked = subprocess.check_output(
        ["git", "ls-files"],
        cwd=ROOT,
        text=True,
    ).splitlines()
    hits: list[str] = []
    for relative in tracked:
        path = ROOT / relative
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            data = path.read_bytes()
            for marker in MARKERS:
                if marker.encode() in data:
                    hits.append(f"{relative}: {marker}")
            continue
        for marker in MARKERS:
            if marker in text:
                hits.append(f"{relative}: {marker}")
    if hits:
        print("Secret markers found:", file=sys.stderr)
        for hit in hits:
            print(hit, file=sys.stderr)
        return 1
    print(f"secret scan passed for {len(tracked)} tracked files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
