"""Human review records. They sit beside the automated finding and do not replace it.

The shared-secret deployment mode does not identify a person. ``reviewer`` is
therefore ``unattributed`` unless a caller supplies a label that is still not
an authenticated identity.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any

_REASONS = frozenset(
    {
        "conflicting_evidence",
        "unsupported_relationship",
        "missing_quantity",
        "insufficient_context",
        "uncertain_role",
        "ambiguous_identity",
        "insufficient_evidence",
    }
)
_STATES = frozenset({"pending_review", "approved", "rejected", "needs_more_evidence"})


def review_db_path() -> str:
    return os.getenv("MANTIS_REVIEW_DB") or "/tmp/mantis-reviews.sqlite"


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(review_db_path())
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS review_decision (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            audit_id TEXT NOT NULL,
            finding_key TEXT NOT NULL,
            automated_state TEXT NOT NULL,
            review_state TEXT NOT NULL,
            reason TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            decided_at TEXT NOT NULL,
            packet TEXT NOT NULL
        )
        """
    )
    return connection


def review_packet(state: dict[str, Any]) -> dict[str, Any]:
    """A copy of the automated outcome. The finding text is not rewritten."""
    findings = []
    for item in state.get("verified_discrepancies") or []:
        if hasattr(item, "model_dump"):
            payload = item.model_dump()
        elif isinstance(item, dict):
            payload = dict(item)
        else:
            continue
        if payload.get("finding_state") == "verified" and not state.get("context_incomplete"):
            continue
        findings.append(
            {
                "summary": payload.get("summary"),
                "automated_state": payload.get("finding_state") or "unverified",
                "review_reason": payload.get("review_reason"),
                "citations": payload.get("citations") or [],
            }
        )
    reason = "insufficient_context" if state.get("context_incomplete") else "conflicting_evidence"
    if state.get("workflow_status") == "model_failed":
        reason = "insufficient_evidence"
    if state.get("retrieval_status") == "unavailable":
        reason = "insufficient_evidence"
    if reason not in _REASONS:
        reason = "insufficient_evidence"
    return {
        "audit_id": state.get("audit_id"),
        "reason": reason,
        "findings": findings,
        "omitted_evidence": list(state.get("omitted_evidence") or []),
        "automated_preserved": True,
    }


def store_review(audit_id: str, packet: dict[str, Any], *, reviewer: str = "unattributed") -> dict[str, Any]:
    """Append a review row. Approval does not set the automated state to verified."""
    state = str(packet.get("state") or "pending_review")
    if state not in _STATES or state == "verified":
        state = "pending_review"
    reason = str(packet.get("reason") or "insufficient_evidence")
    if reason not in _REASONS:
        reason = "insufficient_evidence"
    automated = "unverified"
    findings = packet.get("findings") or []
    if findings and isinstance(findings[0], dict):
        automated = str(findings[0].get("automated_state") or "unverified")
    if automated == "verified":
        automated = "verified"
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    stored = {
        "audit_id": audit_id,
        "review_state": state,
        "reason": reason,
        "reviewer": reviewer or "unattributed",
        "decided_at": stamp,
        "automated_state": automated,
    }
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO review_decision (
                audit_id, finding_key, automated_state, review_state, reason, reviewer, decided_at, packet
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                str(packet.get("finding_key") or reason),
                automated,
                state,
                reason,
                stored["reviewer"],
                stamp,
                json.dumps(packet, default=str),
            ),
        )
    return stored


def list_reviews(audit_id: str) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT review_state, reason, reviewer, decided_at, automated_state
            FROM review_decision WHERE audit_id = ? ORDER BY id
            """,
            (audit_id,),
        ).fetchall()
    return [
        {
            "review_state": row[0],
            "reason": row[1],
            "reviewer": row[2],
            "decided_at": row[3],
            "automated_state": row[4],
        }
        for row in rows
    ]
