"""Character budget and a separate token estimate for the auditor prompt.

The character ceilings are exact. The token figure divides characters by four.
It is not the tokeniser of any deployed model. A configured model token limit
is converted into a character ceiling with that same estimate, and both
numbers are kept on the result so they are not treated as the same measurement.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

_CHARS_PER_TOKEN = 4


@dataclass
class ContextPack:
    """One prompt fragment and the limits that shaped it."""

    text: str
    character_limited: bool
    incomplete: bool
    omitted: list[dict[str, object]] = field(default_factory=list)
    characters_used: int = 0
    character_soft_limit: int = 6000
    character_hard_limit: int = 12000
    estimated_tokens: int = 0
    model_token_limit: int = 8192
    token_count_method: str = "character_estimate"


def _positive(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name) or default)
    except ValueError:
        value = default
    return max(value, 1)


def limits() -> tuple[int, int, int]:
    """Soft characters, hard characters, and the configured model token limit."""
    soft = _positive("MANTIS_CONTEXT_CHARS", 6000)
    hard = _positive("MANTIS_CONTEXT_HARD_CHARS", 12000)
    tokens = _positive("MANTIS_MODEL_TOKEN_LIMIT", 8192)
    estimated_ceiling = tokens * _CHARS_PER_TOKEN
    hard = min(hard, estimated_ceiling)
    if soft > hard:
        soft = hard
    return soft, hard, tokens


def pack_clauses(clauses: list[dict[str, object]]) -> ContextPack:
    """Fit whole clauses under the hard ceiling.

    Monetary clauses are preferred, and they still stop at the hard ceiling.
    A clause that does not fit is omitted. Its document, page, and clause id
    are kept. Its text is not.
    """
    soft, hard, token_limit = limits()
    prepared: list[tuple[str, bool, dict[str, object]]] = []
    seen: set[str] = set()
    for clause in clauses:
        identity = str(clause.get("clause_id") or clause.get("text") or "")
        if identity in seen:
            continue
        text = str(clause.get("text") or "").strip()
        if not text:
            continue
        seen.add(identity)
        document_name = str(clause.get("doc_name") or "policy")
        try:
            page_number = int(clause.get("page_number") or 0)
        except (TypeError, ValueError):
            page_number = 0
        role = str(clause.get("role") or "procurement_policy")
        block = (
            f"[document: {document_name} | page: {page_number} | role: {role} | clause: {identity}]\n"
            f"{text}"
        )
        reference = {
            "clause_id": identity,
            "document_name": document_name,
            "page_number": page_number,
        }
        prepared.append((block, "£" in text, reference))

    monetary = [item for item in prepared if item[1]]
    other = [item for item in prepared if not item[1]]
    blocks: list[str] = []
    omitted: list[dict[str, object]] = []
    used = 0
    limited = False

    def _take(item: tuple[str, bool, dict[str, object]], *, required: bool) -> None:
        nonlocal used, limited
        block, _monetary, reference = item
        if used + len(block) > hard:
            omitted.append(reference)
            limited = True
            return
        if not required and used + len(block) > soft:
            omitted.append(reference)
            limited = True
            return
        blocks.append(block)
        used += len(block)
        if used > soft:
            limited = True

    for item in monetary:
        _take(item, required=True)
    for item in other:
        _take(item, required=False)

    amounts = set(re.findall(r"£\s*[0-9][0-9,]*(?:\.[0-9]+)?", "\n".join(blocks)))
    prefix = ""
    if len(amounts) > 1:
        prefix = "Conflicting amounts in the retrieved clauses are both kept.\n\n"
    body = prefix + "\n\n".join(blocks)
    incomplete = any(True for item in omitted)
    # A monetary clause that was dropped is essential evidence. Other omissions
    # are a character limit, which is already `character_limited`.
    monetary_ids = {item[2]["clause_id"] for item in monetary}
    essential_missing = any(item["clause_id"] in monetary_ids for item in omitted)
    return ContextPack(
        text=body,
        character_limited=limited,
        incomplete=essential_missing or (incomplete and not body),
        omitted=omitted,
        characters_used=len(body),
        character_soft_limit=soft,
        character_hard_limit=hard,
        estimated_tokens=(len(body) + _CHARS_PER_TOKEN - 1) // _CHARS_PER_TOKEN if body else 0,
        model_token_limit=token_limit,
    )
