"""Server-generated identity for one audit request.

The audit id is the retrieval boundary. It is not a user id and it is not a
tenant id. Callers cannot choose it, and PDF text is never copied into it.

New ids use 128 bits from ``secrets.token_hex(16)`` (32 hex characters).
Historical SQLite rows used 12 hex characters. Those rows are still valid
audit records. ``AuditScope`` accepts both lengths so a leftover namespace
from the shorter id can be deleted, and so reading an old row never depends
on the new length. ``new_audit_id`` only creates the 128-bit form.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass

# 32 hex characters is 128 bits. 12 hex characters is the historical id length.
_AUDIT_ID = re.compile(r"^aud_(?:[0-9a-f]{32}|[0-9a-f]{12})$")
_PRINCIPALS = frozenset({"local", "demo", "shared-secret"})


def new_audit_id() -> str:
    """Return an id this process created. It is not taken from the request."""
    return f"aud_{secrets.token_hex(16)}"


def is_legacy_audit_id(audit_id: str) -> bool:
    """True for a stored v1 id. Those rows are not rewritten."""
    return bool(re.fullmatch(r"aud_[0-9a-f]{12}", audit_id))


@dataclass(frozen=True)
class AuditScope:
    """The only handle indexing and retrieval will accept.

    ``document_names`` are the files on this request. A clause whose file is
    not in that list is dropped when the list is non-empty. ``owner_principal``
    is ``local``, ``demo``, or ``shared-secret``. It does not identify a person.
    """

    audit_id: str
    owner_principal: str = "local"
    document_names: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.audit_id, str) or _AUDIT_ID.fullmatch(self.audit_id) is None:
            raise ValueError("The audit id must be a server-generated aud_ identifier.")
        if self.owner_principal not in _PRINCIPALS:
            raise ValueError("The owner principal is not a known deployment principal.")
        object.__setattr__(self, "document_names", tuple(self.document_names))

    @property
    def namespace(self) -> str:
        """Pinecone namespace. Always the server audit id, never request text."""
        return self.audit_id
