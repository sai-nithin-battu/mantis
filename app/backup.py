"""Consistent SQLite backup for one database file.

``Connection.backup`` copies pages while the source connection stays open.
Uploaded PDFs and graph checkpoint files are not inside that database.
Restoring the database alone does not restore those files.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def backup_sqlite(source: Path, destination: Path) -> str:
    """Copy ``source`` to ``destination`` and return the integrity check."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.unlink()
    source_conn = sqlite3.connect(source)
    try:
        destination_conn = sqlite3.connect(destination)
        try:
            source_conn.backup(destination_conn)
            row = destination_conn.execute("PRAGMA integrity_check").fetchone()
        finally:
            destination_conn.close()
        source_conn.execute("SELECT 1")
    finally:
        source_conn.close()
    return "ok" if row and row[0] == "ok" else str(row[0] if row else "missing")
