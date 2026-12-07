"""Job and audit persistence. Callers do not write SQL in the API layer."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.persistence.models import (
    Job,
    StoredAudit,
    StoredCalculation,
    StoredDocument,
    StoredEvent,
    StoredEvidence,
    StoredFinding,
    StoredReview,
)
from app.persistence.session import ensure_schema, session_scope
from app.telemetry import traced

ALLOWED: dict[str, set[str]] = {
    "queued": {"running"},
    "running": {"completed", "failed", "interrupted"},
    "interrupted": {"queued"},
    "failed": {"queued"},
    "completed": set(),
}


class TransitionError(ValueError):
    """The requested job state is not a legal next step."""


class IdempotencyConflict(ValueError):
    """The same idempotency key was sent with different upload bytes."""


class FenceError(PermissionError):
    """The worker no longer holds the lease that produced this result."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _require(current: str, target: str) -> None:
    if target not in ALLOWED.get(current, set()):
        raise TransitionError(f"Cannot move a job from {current} to {target}.")


@traced("job.submission")
def enqueue(
    idempotency_key: str | None = None,
    content_sha256: str | None = None,
    *,
    url: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Insert a queued job. The same key and the same bytes return the existing row.

    A repeated key with different bytes raises ``IdempotencyConflict``. The
    unique key also stops two concurrent requests from inserting two rows.
    """
    ensure_schema(url)
    with session_scope(url) as session:
        if idempotency_key:
            existing = session.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
            if existing is not None:
                _same_content(existing, content_sha256)
                return _public(existing), False
        stamp = _now()
        job = Job(
            id=uuid4().hex,
            idempotency_key=idempotency_key,
            content_sha256=content_sha256,
            state="queued",
            attempt=0,
            fence=0,
            max_attempts=3,
            created_at=stamp,
            updated_at=stamp,
        )
        session.add(job)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            raced = session.scalar(select(Job).where(Job.idempotency_key == idempotency_key))
            if raced is None:
                raise
            _same_content(raced, content_sha256)
            return _public(raced), False
        return _public(job), True


def _same_content(job: Job, content_sha256: str | None) -> None:
    if content_sha256 and job.content_sha256 and job.content_sha256 != content_sha256:
        raise IdempotencyConflict("This idempotency key was already used for different files.")
    if content_sha256 and not job.content_sha256:
        raise IdempotencyConflict("This idempotency key has no stored content hash.")


def get_job(job_id: str, *, url: str | None = None) -> dict[str, Any] | None:
    with session_scope(url) as session:
        job = session.get(Job, job_id)
        return None if job is None else _public(job)


def claim(owner: str, lease_seconds: int = 60, *, url: str | None = None) -> str | None:
    """Lease one queued job. A second claim of the same row does not succeed."""
    recover_expired(url=url)
    with session_scope(url) as session:
        job = session.scalar(select(Job).where(Job.state == "queued").order_by(Job.created_at))
        if job is None:
            return None
        _require(job.state, "running")
        expiry = _now() + timedelta(seconds=lease_seconds)
        result = session.execute(
            update(Job)
            .where(Job.id == job.id, Job.state == "queued")
            .values(
                state="running",
                attempt=job.attempt + 1,
                fence=job.attempt + 1,
                lease_owner=owner,
                lease_expires_at=expiry,
                updated_at=_now(),
            )
        )
        if result.rowcount != 1:
            return None
        return job.id


def recover_expired(*, url: str | None = None) -> int:
    """Return expired leases to the queue, or fail them when attempts are spent.

    A reclaimed job can run again. That is at-least-once processing, not
    exactly-once. Running jobs are not cancelled by this function.
    """
    moved = 0
    with session_scope(url) as session:
        now = _now()
        jobs = session.scalars(
            select(Job).where(Job.state == "running", Job.lease_expires_at.is_not(None), Job.lease_expires_at < now)
        ).all()
        for job in jobs:
            _require(job.state, "interrupted")
            job.state = "interrupted"
            job.updated_at = now
            if job.attempt < job.max_attempts:
                _require("interrupted", "queued")
                job.state = "queued"
                job.lease_owner = None
                job.lease_expires_at = None
            else:
                _require("interrupted", "failed")
                job.state = "failed"
                job.error_category = "interrupted"
            moved += 1
    return moved


def renew_lease(job_id: str, owner: str, fence: int, lease_seconds: int = 60, *, url: str | None = None) -> None:
    """Extend a lease that this worker still holds. An expired fence does not renew."""
    with session_scope(url) as session:
        job = session.get(Job, job_id)
        if job is None:
            raise KeyError(job_id)
        _held(job, owner, fence)
        job.lease_expires_at = _now() + timedelta(seconds=lease_seconds)
        job.updated_at = _now()


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _held(job: Job, owner: str, fence: int) -> None:
    if job.state != "running" or job.lease_owner != owner or job.fence != fence:
        raise FenceError("This worker does not hold the current lease.")
    expires = job.lease_expires_at
    if expires is None or _as_utc(expires) <= _now():
        raise FenceError("The lease has expired.")


@traced("persistence")
def complete(
    job_id: str,
    audit_id: str,
    findings: list[dict[str, Any]],
    documents: list[tuple[str, str]] | None = None,
    *,
    owner: str,
    fence: int,
    url: str | None = None,
    audit_status: str = "completed",
) -> None:
    """Store the audit and mark the job completed in one transaction.

    The owner and fence must match the current lease. A worker whose lease
    expired, or who lost the job to a later attempt, cannot write.

    The job state ``completed`` means the worker published a record. The
    audit status carries the review outcome, which may be incomplete,
    degraded, or failed. A published failure is not queued again.
    """
    with session_scope(url) as session:
        job = session.get(Job, job_id)
        if job is None:
            raise KeyError(job_id)
        _held(job, owner, fence)
        if session.scalar(select(StoredAudit.id).where(StoredAudit.job_id == job_id)) is not None:
            raise FenceError("This job already has a stored audit.")
        _require(job.state, "completed")
        published_status = audit_status if audit_status in {"completed", "incomplete", "degraded", "failed"} else "incomplete"
        audit = StoredAudit(id=audit_id, job_id=job_id, status=published_status)
        session.add(audit)
        session.flush()
        for name, role in documents or []:
            session.add(StoredDocument(audit_id=audit_id, document_name=name[:300], role=role))
        session.add(StoredReview(audit_id=audit_id, status="pending"))
        session.add(StoredEvent(audit_id=audit_id, name=published_status))
        for finding in findings:
            row = StoredFinding(
                audit_id=audit_id,
                summary=str(finding.get("summary", ""))[:4000],
                finding_state=str(finding.get("finding_state") or "unverified"),
            )
            session.add(row)
            session.flush()
            for citation in finding.get("citations") or []:
                session.add(
                    StoredEvidence(
                        finding_id=row.id,
                        document_name=str(citation.get("document_name", ""))[:300],
                        page_number=int(citation.get("page_number", 1)),
                    )
                )
            calculation = finding.get("calculation")
            if isinstance(calculation, dict) and calculation.get("amount") is not None:
                session.add(
                    StoredCalculation(
                        finding_id=row.id,
                        amount=Decimal(str(calculation["amount"])),
                        currency=calculation.get("currency"),
                        effect=str(calculation.get("effect") or "review"),
                    )
                )
        job.state = "completed"
        job.lease_owner = None
        job.lease_expires_at = None
        job.updated_at = _now()


def fail(job_id: str, category: str, *, owner: str, fence: int, url: str | None = None) -> str:
    """Record a worker failure. Returns ``requeued`` or ``failed``.

    ``category`` is a fixed label. It is not an exception string and it does
    not include file paths or credentials.
    """
    with session_scope(url) as session:
        job = session.get(Job, job_id)
        if job is None:
            raise KeyError(job_id)
        _held(job, owner, fence)
        if job.attempt < job.max_attempts and job.state == "running":
            _require(job.state, "failed")
            job.state = "failed"
            job.error_category = category
            _require("failed", "queued")
            job.state = "queued"
            job.lease_owner = None
            job.lease_expires_at = None
            job.updated_at = _now()
            return "requeued"
        _require(job.state, "failed")
        job.state = "failed"
        job.error_category = category[:80]
        job.updated_at = _now()
        return "failed"


def published_audit(audit_id: str, *, url: str | None = None) -> dict[str, Any] | None:
    """Return one stored audit for a trusted reader.

    The result lists document names, finding states, page references, and the
    calculation amount. It does not include PDF bytes, prompts, credentials,
    or rows from any other audit.
    """
    with session_scope(url) as session:
        audit = session.get(StoredAudit, audit_id)
        if audit is None:
            return None
        job = session.get(Job, audit.job_id) if audit.job_id else None
        documents = session.scalars(select(StoredDocument).where(StoredDocument.audit_id == audit_id)).all()
        findings = session.scalars(select(StoredFinding).where(StoredFinding.audit_id == audit_id)).all()
        published_findings: list[dict[str, Any]] = []
        for finding in findings:
            evidence = [
                {"document_name": item.document_name, "page_number": item.page_number}
                for item in finding.evidence
            ]
            calculation = None
            if finding.calculation is not None:
                amount = finding.calculation.amount
                calculation = {
                    "amount": None if amount is None else str(amount),
                    "currency": finding.calculation.currency,
                    "effect": finding.calculation.effect,
                }
            published_findings.append(
                {
                    "summary": finding.summary,
                    "finding_state": finding.finding_state,
                    "evidence": evidence,
                    "calculation": calculation,
                }
            )
        return {
            "audit_id": audit.id,
            "status": audit.status,
            "documents": [
                {"document_name": item.document_name, "role": item.role} for item in documents
            ],
            "findings": published_findings,
            "job": None
            if job is None
            else {"id": job.id, "state": job.state},
        }


def add_document(audit_id: str, document_name: str, role: str, *, url: str | None = None) -> None:
    with session_scope(url) as session:
        session.add(StoredDocument(audit_id=audit_id, document_name=document_name[:300], role=role))


def _public(job: Job) -> dict[str, Any]:
    return {
        "id": job.id,
        "state": job.state,
        "attempt": job.attempt,
        "error_category": job.error_category,
        "fence": job.fence,
        "audit_id": job.audit.id if job.audit is not None else None,
    }
