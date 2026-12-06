"""One database-backed worker step.

``BackgroundTasks`` is not this queue. A step leases a job, runs the existing
pipeline on a worker thread, and writes the result in one transaction. A
crash after the lease expires lets ``recover_expired`` queue the job again.
That is at-least-once processing. Cancellation is not implemented.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from app.parser import extract_pages_from_pdf
from app.persistence import repository
from app.roles import classify_document
from app.scope import AuditScope, new_audit_id


def _pages_for(directory: Path) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    pages: list[dict[str, Any]] = []
    documents: list[tuple[str, str]] = []
    for path in sorted(directory.glob("*.pdf")):
        extracted = extract_pages_from_pdf(path.read_bytes(), path.name)
        role = classify_document(path.name, "\n".join(str(page.get("text", "")) for page in extracted))
        documents.append((path.name, role))
        pages.extend(extracted)
    return pages, documents


def _run_pipeline(pages: list[dict[str, Any]], scope: AuditScope) -> dict[str, Any]:
    from app.graph import run_audit_pipeline

    async def _consume() -> dict[str, Any]:
        run = run_audit_pipeline(pages, scope)
        async for _event in run:
            pass
        return dict(run.state or {})

    return asyncio.run(_consume())


def run_once(directory_for: Any, owner: str = "local-worker", *, url: str | None = None) -> str | None:
    """Process one leased job. ``directory_for(job_id)`` returns its PDF directory."""
    job_id = repository.claim(owner, url=url)
    if job_id is None:
        return None
    try:
        directory = Path(directory_for(job_id))
        if not directory.is_dir():
            raise FileNotFoundError(directory)
        pages, documents = _pages_for(directory)
        scope = AuditScope(new_audit_id(), document_names=tuple(name for name, _role in documents))
        state = _run_pipeline(pages, scope)
        findings = []
        for item in state.get("verified_discrepancies") or []:
            payload = item.model_dump() if hasattr(item, "model_dump") else dict(item)
            findings.append(payload)
        repository.complete(job_id, scope.audit_id, findings, documents, url=url)
    except Exception:
        repository.fail(job_id, "worker", url=url)
        raise
    return job_id
