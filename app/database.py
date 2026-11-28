"""SQLite persistence for completed audits and operational metrics.

The database file is ``mantis_audits.db`` in the project root, unless
``MANTIS_DB_PATH`` points somewhere else. Connections are
opened through a context manager so every call commits on success and rolls
back on failure.
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, TypedDict

from app.schemas import AuditResponse

_DEFAULT_DB_PATH: Path = Path(__file__).resolve().parent.parent / "mantis_audits.db"


def resolve_db_path() -> Path:
    """Return the SQLite file, honouring ``MANTIS_DB_PATH`` when it is set."""
    configured = os.getenv("MANTIS_DB_PATH")
    if configured:
        return Path(configured)
    return _DEFAULT_DB_PATH

_CREATE_AUDITS = """
CREATE TABLE IF NOT EXISTS audits (
    audit_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    risk_score INTEGER NOT NULL,
    discrepancy_count INTEGER NOT NULL,
    citation_verification_rate REAL NOT NULL,
    latency_ms INTEGER NOT NULL,
    documents_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""


class AuditMetrics(TypedDict):
    """Aggregate figures exposed for production monitoring."""

    total_audits: int
    avg_latency_ms: float
    avg_risk_score: float
    avg_verification_rate: float


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection and commit, or roll back on error."""
    connection = sqlite3.connect(resolve_db_path())
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    """Create the audits table if it does not already exist."""
    with get_connection() as connection:
        connection.execute(_CREATE_AUDITS)


def save_audit(audit: AuditResponse) -> None:
    """Insert or replace an audit, including its full JSON result."""
    init_db()
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO audits (
                audit_id,
                status,
                risk_score,
                discrepancy_count,
                citation_verification_rate,
                latency_ms,
                documents_json,
                result_json,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(audit_id) DO UPDATE SET
                status = excluded.status,
                risk_score = excluded.risk_score,
                discrepancy_count = excluded.discrepancy_count,
                citation_verification_rate = excluded.citation_verification_rate,
                latency_ms = excluded.latency_ms,
                documents_json = excluded.documents_json,
                result_json = excluded.result_json,
                created_at = excluded.created_at
            """,
            (
                audit.audit_id,
                audit.status,
                audit.risk_score,
                len(audit.discrepancies),
                audit.citation_verification_rate,
                audit.latency_ms,
                json.dumps(audit.documents_analysed),
                audit.model_dump_json(),
                audit.created_at,
            ),
        )


def get_audit(audit_id: str) -> AuditResponse | None:
    """Return one stored audit, or ``None`` when the id is unknown."""
    init_db()
    with get_connection() as connection:
        row = connection.execute(
            "SELECT result_json FROM audits WHERE audit_id = ?",
            (audit_id,),
        ).fetchone()
    if row is None:
        return None
    return AuditResponse.model_validate_json(row["result_json"])


def list_audits(limit: int = 20) -> list[AuditResponse]:
    """Return the most recent audits, newest first.

    Args:
        limit: Maximum number of rows. Must be at least 1.

    Raises:
        ValueError: ``limit`` is below 1.
    """
    if limit < 1:
        raise ValueError("limit must be at least 1.")
    init_db()
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT result_json
            FROM audits
            ORDER BY created_at DESC, audit_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [AuditResponse.model_validate_json(row["result_json"]) for row in rows]


def get_metrics() -> AuditMetrics:
    """Return audit volume and averages used for production monitoring.

    Averages are 0.0 when no audits have been stored.
    """
    init_db()
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT
                COUNT(*) AS total_audits,
                AVG(latency_ms) AS avg_latency_ms,
                AVG(risk_score) AS avg_risk_score,
                AVG(citation_verification_rate) AS avg_verification_rate
            FROM audits
            """
        ).fetchone()
    return AuditMetrics(
        total_audits=int(row["total_audits"] or 0),
        avg_latency_ms=float(row["avg_latency_ms"] or 0.0),
        avg_risk_score=float(row["avg_risk_score"] or 0.0),
        avg_verification_rate=float(row["avg_verification_rate"] or 0.0),
    )
