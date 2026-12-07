"""One database-backed worker step.

``BackgroundTasks`` is not this queue. A step leases a job, runs the existing
pipeline on a worker thread, and writes the result in one transaction. A
crash after the lease expires lets ``recover_expired`` queue the job again.
That is at-least-once processing. Cancellation is not implemented.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import threading
from pathlib import Path
from typing import Any

from app.parser import extract_pages_from_pdf
from app.persistence import repository
from app.roles import classify_document
from app.scope import AuditScope, new_audit_id
from app.telemetry import span, traced


def job_root() -> Path:
    root = Path(os.getenv("MANTIS_JOB_DIR") or ".mantis_jobs")
    root.mkdir(parents=True, exist_ok=True)
    return root


def discard_uploads(job_id: str) -> None:
    """Delete one job's PDFs. Rows in SQLite stay.

    Uploads are kept only while the job can still run. A completed job and a
    terminal failure both drop the files. A requeued attempt keeps them.
    The path must stay inside the job root.
    """
    root = job_root().resolve()
    folder = (root / job_id).resolve()
    if folder == root or not folder.is_relative_to(root):
        return
    if folder.is_dir():
        shutil.rmtree(folder)


@traced("document.parse")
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
    from app.observe import bind_audit_id, reset_audit_id

    token = bind_audit_id(scope.audit_id)

    async def _consume() -> dict[str, Any]:
        run = run_audit_pipeline(pages, scope)
        async for _event in run:
            pass
        return dict(run.state or {})

    try:
        return asyncio.run(_consume())
    finally:
        reset_audit_id(token)


class LeaseHeartbeat:
    """Renew one lease until ``close`` or until the lease is no longer ours.

    The thread is not a daemon that outlives ``close``. ``close`` sets the stop
    event and joins the thread. A lost lease is logged and remembered. It is not
    written onto a job this worker no longer owns.
    """

    def __init__(self, job_id: str, owner: str, fence: int, *, interval: float = 20, url: str | None = None) -> None:
        self.job_id = job_id
        self.owner = owner
        self.fence = fence
        self.interval = interval
        self.url = url
        self.lost = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"lease-{job_id[:8]}", daemon=False)

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=max(self.interval, 1) + 1)

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                repository.renew_lease(self.job_id, self.owner, self.fence, url=self.url)
            except repository.FenceError:
                self.lost = True
                self._record_loss()
                return
            except Exception:
                self.lost = True
                self._record_loss()
                return

    def _record_loss(self) -> None:
        try:
            from app.observe import log_event, note_process

            note_process("lease_losses")
            log_event(
                "lease_lost",
                stage="worker",
                outcome="lease_lost",
                error_category="persistence",
            )
        except Exception:
            return


def run_once(
    directory_for: Any,
    owner: str = "local-worker",
    *,
    url: str | None = None,
    heartbeat_interval: float = 20,
) -> str | None:
    """Process one leased job. ``directory_for(job_id)`` returns its PDF directory."""
    job_id = repository.claim(owner, url=url)
    if job_id is None:
        return None
    view = repository.get_job(job_id, url=url) or {}
    fence = int(view.get("fence") or 0)
    beat = LeaseHeartbeat(job_id, owner, fence, interval=heartbeat_interval, url=url)
    beat.start()
    try:
        with span("job.execution", job_id=job_id):
            return _execute_job(directory_for, job_id, owner, fence, beat, url=url)
    finally:
        beat.close()


def _execute_job(
    directory_for: Any,
    job_id: str,
    owner: str,
    fence: int,
    beat: LeaseHeartbeat,
    *,
    url: str | None,
) -> str | None:
    try:
        directory = Path(directory_for(job_id))
        if not directory.is_dir():
            raise FileNotFoundError(directory)
        pages, documents = _pages_for(directory)
        scope = AuditScope(new_audit_id(), document_names=tuple(name for name, _role in documents))
        state = _run_pipeline(pages, scope)
        if beat.lost:
            return None
        findings = []
        for item in state.get("verified_discrepancies") or []:
            payload = item.model_dump() if hasattr(item, "model_dump") else dict(item)
            findings.append(payload)
        outcome = str(state.get("audit_outcome") or "completed")
        if outcome not in {"completed", "incomplete", "degraded", "failed"}:
            outcome = "incomplete"
        repository.complete(
            job_id,
            scope.audit_id,
            findings,
            documents,
            owner=owner,
            fence=fence,
            url=url,
            audit_status=outcome,
        )
    except Exception:
        try:
            outcome = repository.fail(job_id, "worker", owner=owner, fence=fence, url=url) if not beat.lost else "lost"
        except repository.FenceError:
            outcome = "lost"
        if outcome == "failed":
            discard_uploads(job_id)
        raise
    discard_uploads(job_id)
    return job_id


def run_once_and_stay(
    directory_for: Any,
    owner: str = "local-worker",
    *,
    url: str | None = None,
) -> None:
    """Process one job. A failure is stored and does not leave this function."""
    try:
        run_once(directory_for, owner, url=url)
    except Exception:
        from app.observe import log_event

        log_event("job_failed", stage="worker", outcome="error", error_category="parse")


def serve_until_stopped(poll_seconds: float = 2.0) -> None:
    """Claim queued jobs until SIGTERM or SIGINT. This is one local worker.

    SQLite still has one writer. Do not run a second worker on the same file.
    """
    import signal

    stop = threading.Event()

    def _stop(signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    while not stop.is_set():
        run_once_and_stay(lambda job_id: job_root() / job_id)
        stop.wait(poll_seconds)


if __name__ == "__main__":
    serve_until_stopped()
