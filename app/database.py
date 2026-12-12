"""SQLite persistence for completed audits and operational metrics.

The database file is ``mantis_audits.db`` in the project root, unless
``MANTIS_DB_PATH`` points somewhere else. Connections are
opened through a context manager so every call commits on success and rolls
back on failure.
"""

import json
import math
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, TypedDict

from app.schemas import AuditResponse

_DEFAULT_DB_PATH: Path = Path(__file__).resolve().parent.parent / "mantis_audits.db"
# Public demo default. Local and network modes stay unbounded unless the
# operator sets MANTIS_MAX_DESK_BYTES. 32 MiB is the desk file, not a disk.
DEMO_DESK_CAP_BYTES = 32 * 1024 * 1024


class DeskStorageLimit(RuntimeError):
    """The desk file cannot keep this audit inside its byte cap."""


def desk_byte_cap() -> int | None:
    """Return the desk cap in bytes, or None when this process is unbounded.

    An explicit ``MANTIS_MAX_DESK_BYTES`` applies in every exposure. Demo
    mode uses 32 MiB when that variable is unset. A blank value is unset.
    A non-numeric or non-positive value is a configuration error.
    """
    raw = (os.getenv("MANTIS_MAX_DESK_BYTES") or "").strip()
    if raw:
        try:
            cap = int(raw)
        except ValueError as exc:
            raise ValueError("MANTIS_MAX_DESK_BYTES must be a positive number of bytes.") from exc
        if cap < 1:
            raise ValueError("MANTIS_MAX_DESK_BYTES must be a positive number of bytes.")
        return cap
    if (os.getenv("MANTIS_EXPOSURE") or "local").strip().lower() == "demo":
        return DEMO_DESK_CAP_BYTES
    return None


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
    citation_verification_rate REAL,
    latency_ms INTEGER NOT NULL,
    documents_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""


class AuditMetrics(TypedDict):
    """Aggregate figures exposed for production monitoring.

    Averages, the median, and p95 use v2 rows only (``scoring_label``
    ``confirmed``). v1 rows stay in ``legacy_audit_count`` and ``total_audits``.
    ``avg_verification_rate`` is the share of citations found on the named
    page. It is not model accuracy. Percentiles from fewer than 20 v2 audits
    are descriptive only; ``latency_sample_size`` is that count.
    """

    total_audits: int
    avg_latency_ms: float
    avg_risk_score: float
    avg_verification_rate: float
    legacy_audit_count: int
    confirmed_audit_count: int
    latency_sample_size: int
    latency_median_ms: float | None
    latency_p95_ms: float | None
    latency_note: str
    verified_findings: int
    unconfirmed_observations: int
    confirmed_financial_calculations: int
    verification_note: str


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
        _allow_missing_verification_rate(connection)


def _allow_missing_verification_rate(connection: sqlite3.Connection) -> None:
    """Let a stored rate be absent when no citation was evaluated.

    SQLite cannot drop NOT NULL in place. Tables created before that change
    are rebuilt. The JSON result is copied unchanged.
    """
    columns = list(connection.execute("PRAGMA table_info(audits)"))
    rate = next((column for column in columns if column[1] == "citation_verification_rate"), None)
    if rate is None or rate[3] == 0:
        return
    connection.execute("ALTER TABLE audits RENAME TO audits_rate_legacy")
    connection.execute(_CREATE_AUDITS)
    connection.execute(
        """
        INSERT INTO audits (
            audit_id, status, risk_score, discrepancy_count,
            citation_verification_rate, latency_ms, documents_json,
            result_json, created_at
        )
        SELECT
            audit_id, status, risk_score, discrepancy_count,
            citation_verification_rate, latency_ms, documents_json,
            result_json, created_at
        FROM audits_rate_legacy
        """
    )
    connection.execute("DROP TABLE audits_rate_legacy")


def _allocated_bytes(connection: sqlite3.Connection) -> int:
    """Bytes SQLite has allocated, including free pages."""
    page_size = int(connection.execute("PRAGMA page_size").fetchone()[0])
    page_count = int(connection.execute("PRAGMA page_count").fetchone()[0])
    return page_size * page_count


def _enforce_desk_cap(keep_id: str, cap: int) -> None:
    """Drop the oldest other rows until the file fits, then keep this audit.

    SQLite does not return pages until VACUUM. One row that is still over
    the cap after that is deleted and the save fails, so a single payload
    cannot sit above the cap.
    """
    path = resolve_db_path()
    connection = sqlite3.connect(path)
    connection.isolation_level = None
    try:
        while _allocated_bytes(connection) > cap:
            row = connection.execute(
                """
                SELECT audit_id FROM audits
                WHERE audit_id != ?
                ORDER BY created_at ASC, audit_id ASC
                LIMIT 1
                """,
                (keep_id,),
            ).fetchone()
            if row is None:
                connection.execute("DELETE FROM audits WHERE audit_id = ?", (keep_id,))
                connection.execute("VACUUM")
                raise DeskStorageLimit(
                    "The desk database is over its byte cap. This audit was not stored."
                )
            connection.execute("DELETE FROM audits WHERE audit_id = ?", (row[0],))
            connection.execute("VACUUM")
    finally:
        connection.close()


def save_audit(audit: AuditResponse) -> None:
    """Insert or replace an audit, including its full JSON result."""
    cap = desk_byte_cap()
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
    if cap is not None:
        _enforce_desk_cap(audit.audit_id, cap)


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


def _percentile(values: list[float], percent: float) -> float | None:
    """Nearest-rank percentile. An empty list has no percentile."""
    if not values:
        return None
    ordered = sorted(values)
    rank = math.ceil((percent / 100) * len(ordered)) - 1
    index = max(0, min(rank, len(ordered) - 1))
    return ordered[index]


def _finding_counts(payload: dict[str, object]) -> tuple[int, int, int]:
    """Count verified findings, unconfirmed findings, and confirmed losses."""
    verified = 0
    unconfirmed = 0
    confirmed_money = 0
    items = payload.get("discrepancies")
    if not isinstance(items, list):
        return 0, 0, 0
    for item in items:
        if not isinstance(item, dict):
            continue
        state = item.get("finding_state")
        if state == "verified":
            verified += 1
        elif state == "unverified":
            unconfirmed += 1
        calculation = item.get("calculation")
        if (
            isinstance(calculation, dict)
            and calculation.get("status") == "confirmed"
            and calculation.get("effect") == "discrepancy"
        ):
            confirmed_money += 1
    return verified, unconfirmed, confirmed_money


def get_metrics() -> AuditMetrics:
    """Return volume and v2 latency figures from stored audits.

    Failed audits are not rows. Use the process counters for those.
    Confirmed audits use the confirmed risk score. Rows saved before that
    field existed are legacy and are not folded into the v2 averages,
    because their score included unverified findings.
    """
    init_db()
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT latency_ms, citation_verification_rate, result_json
            FROM audits
            """
        ).fetchall()
    latencies: list[float] = []
    rates: list[float] = []
    confirmed_scores: list[float] = []
    verified = 0
    unconfirmed = 0
    confirmed_money = 0
    legacy = 0
    for row in rows:
        try:
            payload = json.loads(row["result_json"])
        except json.JSONDecodeError:
            legacy += 1
            continue
        if not isinstance(payload, dict) or payload.get("scoring_label") != "confirmed":
            legacy += 1
            continue
        latencies.append(float(row["latency_ms"] or 0))
        rate = payload.get("citation_verification_rate")
        if isinstance(rate, (int, float)) and not isinstance(rate, bool):
            rates.append(float(rate))
        score = payload.get("confirmed_risk_score", payload.get("risk_score", 0))
        confirmed_scores.append(float(score or 0))
        found, review, money = _finding_counts(payload)
        verified += found
        unconfirmed += review
        confirmed_money += money
    total = len(rows)
    sample = len(latencies)

    def _avg(values: list[float]) -> float:
        if not values:
            return 0.0
        return sum(values) / len(values)

    method = (
        "Nearest-rank percentile of stored v2 rows. "
        "The value is the time from the start of parsing through persistence. "
        "Stage durations are separate log fields. "
        "These rows are not a live benchmark."
    )
    if sample == 0:
        latency_note = "No v2 audits are stored, so there is no latency percentile. " + method
    elif sample < 20:
        latency_note = (
            f"Median and p95 use {sample} v2 audit(s). "
            "Fewer than 20 samples is too small for a stable percentile. "
            + method
        )
    else:
        latency_note = f"Median and p95 use {sample} v2 audits. " + method

    return AuditMetrics(
        total_audits=total,
        avg_latency_ms=_avg(latencies),
        avg_risk_score=_avg(confirmed_scores),
        avg_verification_rate=_avg(rates),
        legacy_audit_count=legacy,
        confirmed_audit_count=sample,
        latency_sample_size=sample,
        latency_median_ms=_percentile(latencies, 50),
        latency_p95_ms=_percentile(latencies, 95),
        latency_note=latency_note,
        verified_findings=verified,
        unconfirmed_observations=unconfirmed,
        confirmed_financial_calculations=confirmed_money,
        verification_note=(
            "Share of citations found on the named page for v2 audits. "
            "Audits with no evaluated citations are left out of this average. "
            "This is not model accuracy."
        ),
    )
