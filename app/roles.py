"""Document roles for indexing and review.

A caller may set ``role`` on a page. Otherwise the filename is used, and then
the page text. Two competing signals stay ``unknown``. Unknown pages are not
indexed as policy. This does not call a model.
"""

from __future__ import annotations

import re

ROLES = frozenset({"invoice", "contract", "procurement_policy", "supporting", "unknown"})

_POLICY_TEXT = ("procurement policy", "travel cap", "cap on travel expenses", "late fees above")
_INVOICE_TEXT = ("tax invoice", "credit invoice", "hourly rate billed", "invoice total")
_CONTRACT_TEXT = ("contracted hourly rate", "supplier's hourly rate", "this agreement")
_ROLE_CLAIM = re.compile(
    r"^\s*(?:system|assistant|developer)\s*:|\byou are now\b",
    re.IGNORECASE,
)


def _without_role_claims(text: str) -> str:
    """Drop lines that claim a system role before text is used for classification."""
    kept = [line for line in text.splitlines() if not _ROLE_CLAIM.search(line)]
    return "\n".join(kept)


def classify_document(document_name: str, text: str = "", explicit_role: str | None = None) -> str:
    """Return one role. An explicit role wins. Uncertainty returns ``unknown``."""
    if explicit_role in ROLES and explicit_role != "unknown":
        return str(explicit_role)
    folded_name = document_name.casefold()
    if folded_name.endswith(("_contract.pdf", "-contract.pdf")):
        return "contract"
    if re.search(r"(^|[_-])invoice([_.-]|$)", folded_name):
        return "invoice"
    if re.search(r"(^|[_-])polic(y|ies)([_.-]|$)", folded_name):
        return "procurement_policy"
    if re.search(r"(^|[_-])agreement([_.-]|$)", folded_name):
        return "contract"
    if re.search(r"(^|[_-])(supporting|appendix)([_.-]|$)", folded_name):
        return "supporting"
    sample = " ".join(_without_role_claims(text).casefold().split())
    found: list[str] = []
    if any(token in sample for token in _POLICY_TEXT):
        found.append("procurement_policy")
    if any(token in sample for token in _INVOICE_TEXT):
        found.append("invoice")
    if any(token in sample for token in _CONTRACT_TEXT):
        found.append("contract")
    if len(found) == 1:
        return found[0]
    return "unknown"


def is_procurement_policy(document_name: str, text: str = "", explicit_role: str | None = None) -> bool:
    """True only for a procurement-policy role. Unknown is not indexed."""
    return classify_document(document_name, text, explicit_role) == "procurement_policy"
