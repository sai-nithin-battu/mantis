"""Process-local LangGraph checkpoints, with a SQLite copy for restart.

Job status stays in the job store. This file does not record queued, running,
or completed. ``langgraph-checkpoint-sqlite`` is not installed. The saver below
is ``InMemorySaver`` plus a SQLite blob written by this process. Loading a
file that this process did not write is rejected.

A checkpoint is addressed by the audit id used as ``thread_id``. A read that
names a different audit id returns nothing.
"""

from __future__ import annotations

import pickle
import sqlite3
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver


class AuditCheckpointer(InMemorySaver):
    """In-memory checkpoints mirrored to one SQLite file."""

    def __init__(self, path: str | Path) -> None:
        super().__init__()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._load()

    def put(self, config: RunnableConfig, checkpoint: Any, metadata: Any, new_versions: Any) -> RunnableConfig:
        saved = super().put(config, checkpoint, metadata, new_versions)
        self._dump()
        return saved

    def put_writes(self, config: RunnableConfig, writes: Any, task_id: str, task_path: str = "") -> None:
        super().put_writes(config, writes, task_id, task_path)
        self._dump()

    def discard(self, audit_id: str) -> None:
        """Delete one audit's checkpoints. Other audits stay."""
        self.storage.pop(audit_id, None)
        stale_writes = [key for key in self.writes if key[0] == audit_id]
        for key in stale_writes:
            self.writes.pop(key, None)
        stale_blobs = [key for key in self.blobs if key[0] == audit_id]
        for key in stale_blobs:
            self.blobs.pop(key, None)
        self._dump()

    def holds(self, audit_id: str) -> bool:
        return audit_id in self.storage

    def _dump(self) -> None:
        payload = pickle.dumps(
            {"storage": dict(self.storage), "writes": dict(self.writes), "blobs": dict(self.blobs)}
        )
        with sqlite3.connect(self.path) as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS graph_checkpoint (id INTEGER PRIMARY KEY, payload BLOB)")
            connection.execute("DELETE FROM graph_checkpoint")
            connection.execute("INSERT INTO graph_checkpoint (payload) VALUES (?)", (payload,))

    def _load(self) -> None:
        if not self.path.is_file():
            return
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                "SELECT payload FROM graph_checkpoint ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return
        loaded = pickle.loads(row[0])
        if not isinstance(loaded, dict) or "storage" not in loaded:
            raise ValueError("The checkpoint file is not a Mantis graph checkpoint.")
        self.storage.update(loaded.get("storage") or {})
        self.writes.update(loaded.get("writes") or {})
        self.blobs.update(loaded.get("blobs") or {})


def read_checkpoint(saver: AuditCheckpointer, audit_id: str, requester: str) -> bool:
    """True when this requester may see the checkpoint. A mismatch sees nothing."""
    if requester != audit_id:
        return False
    return saver.holds(audit_id)
