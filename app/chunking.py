"""Clause-aware chunks for policy pages.

A chunk is a whole paragraph, or a run of whole lines when a paragraph is long.
A line that holds a rate, a cap, a date, or an identifier is never split.
The page number is the one the parser recorded. This module does not invent one.
"""

from __future__ import annotations

import hashlib
import re

_MAX_CHARS = 480
_HEADING = re.compile(r"^.{1,80}:\s*$")
_FIELD = re.compile(
    r"(£|gbp|hourly rate|day rate|cap|invoice|clause|effective|currency|contract)",
    re.IGNORECASE,
)


def clause_id(audit_id: str, doc_name: str, page_number: int, text: str) -> str:
    """Stable id for one chunk. The rank is not part of the id."""
    identity = "|".join(
        (
            audit_id,
            doc_name,
            str(page_number),
            hashlib.sha256(text.encode("utf-8")).hexdigest(),
        )
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]


def chunk_page(
    text: str,
    *,
    audit_id: str,
    doc_name: str,
    page_number: int,
    role: str,
) -> list[dict[str, object]]:
    """Split one page into chunks that keep a financial line intact."""
    if page_number < 1 or not text.strip():
        return []
    chunks: list[dict[str, object]] = []
    heading = ""
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        lines = [line.strip() for line in paragraph.splitlines() if line.strip()]
        if not lines:
            continue
        if len(lines) == 1 and _HEADING.match(lines[0]):
            heading = lines[0]
            continue
        body_lines = lines
        if heading:
            body_lines = [heading, *lines]
            heading = ""
        for piece in _pack(body_lines):
            chunks.append(
                {
                    "text": piece,
                    "doc_name": doc_name,
                    "page_number": page_number,
                    "audit_id": audit_id,
                    "role": role,
                    "clause_id": clause_id(audit_id, doc_name, page_number, piece),
                }
            )
    return chunks


def _pack(lines: list[str]) -> list[str]:
    """Group lines. A field line is packed with the line before it when one exists."""
    pieces: list[str] = []
    current: list[str] = []
    size = 0
    for line in lines:
        extra = len(line) + 1
        if current and size + extra > _MAX_CHARS and not _FIELD.search(line):
            pieces.append("\n".join(current))
            overlap = current[-1] if _FIELD.search(current[-1]) else ""
            current = [overlap] if overlap else []
            size = len(overlap)
        if current and size + extra > _MAX_CHARS and _FIELD.search(line):
            # Keep the field line with the previous label when both still fit.
            # When they do not, the field line stays whole in the next chunk
            # and the previous field line is repeated so the label is not lost.
            pieces.append("\n".join(current))
            overlap = current[-1] if _FIELD.search(current[-1]) else ""
            current = [overlap, line] if overlap else [line]
            size = sum(len(part) + 1 for part in current)
            continue
        current.append(line)
        size += extra
    if current:
        pieces.append("\n".join(current))
    return pieces
