"""The audit workflow the n8n definition describes.

n8n itself is not started here. This module performs the same steps over the
existing job API: submit a synthetic PDF, poll with a bound number of
attempts, classify the result, and record either completion or human review.
It does not send email, move money, or call an external system.
"""

from __future__ import annotations

from typing import Any

TERMINAL = frozenset({"completed", "failed"})


def classify_result(state: str, findings: list[dict[str, Any]]) -> str:
    """Return one label. Verified and unverified findings stay distinct."""
    if state == "failed":
        return "failed"
    if state not in TERMINAL:
        return "interrupted"
    verified = [item for item in findings if item.get("finding_state") == "verified"]
    unverified = [item for item in findings if item.get("finding_state") != "verified"]
    if unverified or not verified:
        return "human_review"
    return "completed"


def run_submission(
    client: Any,
    files: list[tuple[str, bytes]],
    idempotency_key: str,
    *,
    run_worker: Any,
    max_polls: int = 3,
) -> dict[str, Any]:
    """Submit, poll, and classify. ``run_worker`` performs at most one job step."""
    if max_polls < 1:
        raise ValueError("max_polls must be at least 1")
    response = client.post(
        "/api/jobs",
        files=[("files", (name, content, "application/pdf")) for name, content in files],
        headers={"Idempotency-Key": idempotency_key},
    )
    if response.status_code not in {200, 202}:
        return {
            "classification": "failed",
            "status_code": response.status_code,
            "polls": 0,
            "notification": None,
        }
    view = response.json()
    job_id = str(view["id"])
    polls = 0
    for _attempt in range(max_polls):
        polls += 1
        run_worker()
        view = client.get(f"/api/jobs/{job_id}").json()
        if view.get("state") in TERMINAL:
            break
    findings = _findings_for(view)
    classification = classify_result(str(view.get("state") or ""), findings)
    notification = None
    if classification == "human_review":
        notification = {
            "channel": "local-record",
            "job_id": job_id,
            "unverified": sum(1 for item in findings if item.get("finding_state") != "verified"),
        }
    return {
        "classification": classification,
        "job_id": job_id,
        "state": view.get("state"),
        "polls": polls,
        "findings": findings,
        "notification": notification,
        "verified_count": sum(1 for item in findings if item.get("finding_state") == "verified"),
        "unverified_count": sum(1 for item in findings if item.get("finding_state") != "verified"),
    }


def _findings_for(view: dict[str, Any]) -> list[dict[str, Any]]:
    audit_id = view.get("audit_id")
    if not audit_id or view.get("state") != "completed":
        return []
    from app.persistence.repository import published_audit

    published = published_audit(str(audit_id))
    if published is None:
        return []
    return list(published.get("findings") or [])
