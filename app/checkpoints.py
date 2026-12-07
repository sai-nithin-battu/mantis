"""In-memory graph checkpoints, with an optional versioned JSON file.

LangGraph's supported saver for this process is ``InMemorySaver``. A file
written by an older build stored that memory with ``pickle``. This module
does not load those files and does not delete them. A new file uses schema
version 1: JSON, a SHA-256 of the body, and mode ``0o600``. A body that
contains a pickle payload is rejected before it is stored or restored.

Restart recovery works only for a file this schema wrote. Resume inside one
process uses the in-memory saver and does not read the file again.

The file keeps at most 32 audit threads. ``discard(audit_id)`` removes one
thread and rewrites the file. Removing the file is an operator action. This
module does not delete a legacy pickle file. Msgpack is loaded only with
LangGraph's strict type allowlist, and a pickle payload is rejected.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any

from langgraph.checkpoint.base import ChannelVersions, Checkpoint, CheckpointMetadata
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

SCHEMA_VERSION = 1
_MAX_THREADS = 32
_SAFE_TYPES = frozenset({"msgpack", "json", "bytes", "null", "empty"})
_SQLITE_HEADER = b"SQLite format 3"


class CheckpointRejected(ValueError):
    """The checkpoint file was not loaded. The file is left in place."""


def _typed_out(value: tuple[str, bytes]) -> dict[str, str]:
    kind, payload = value
    if kind not in _SAFE_TYPES:
        raise CheckpointRejected("A checkpoint payload of this type is not stored.")
    return {"type": kind, "data": base64.b64encode(payload).decode("ascii")}


def _typed_in(value: dict[str, Any]) -> tuple[str, bytes]:
    kind = str(value.get("type") or "")
    if kind not in _SAFE_TYPES:
        raise CheckpointRejected("The checkpoint payload type is not allowed.")
    try:
        payload = base64.b64decode(str(value.get("data") or ""), validate=True)
    except Exception as exc:
        raise CheckpointRejected("The checkpoint payload is not valid base64.") from exc
    return kind, payload


class AuditCheckpointer(InMemorySaver):
    """Save one audit's graph pause in memory and, when safe, as JSON."""

    def __init__(self, path: str | Path) -> None:
        super().__init__(
            serde=JsonPlusSerializer(
                pickle_fallback=False,
                allowed_msgpack_modules=(
                    ("app.schemas", "Discrepancy"),
                    ("app.schemas", "Citation"),
                    ("app.schemas", "FinancialCalculation"),
                    ("app.schemas", "MoneyInput"),
                ),
            )
        )
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.persistent = False
        self.load_error: str | None = None
        self._file_lock = threading.Lock()
        try:
            self._load()
            self.persistent = True
        except CheckpointRejected as exc:
            self.persistent = False
            self.load_error = str(exc)

    def put(
        self,
        config: dict[str, Any],
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> dict[str, Any]:
        """Save in memory, then write schema version 1 if the payload is safe."""
        with self._file_lock:
            stored = super().put(config, checkpoint, metadata, new_versions)
            thread_id = str((config.get("configurable") or {}).get("thread_id") or "")
            self._trim(thread_id)
            self._write()
        return stored

    def put_writes(self, config: dict[str, Any], writes: Any, task_id: str, task_path: str = "") -> None:
        """Record pending writes in memory and in the JSON file."""
        with self._file_lock:
            super().put_writes(config, writes, task_id, task_path)
            self._write()

    def holds(self, audit_id: str) -> bool:
        """True when this process has a checkpoint for the audit."""
        return audit_id in self.storage and bool(self.storage[audit_id])

    def _trim(self, keep: str) -> None:
        """Keep at most ``_MAX_THREADS`` audits. ``discard`` removes one on purpose.

        The file is not a long-term archive. A legacy pickle file is never
        deleted by this trim.
        """
        if len(self.storage) <= _MAX_THREADS:
            return
        for thread_id in list(self.storage):
            if thread_id == keep or len(self.storage) <= _MAX_THREADS:
                continue
            self.storage.pop(thread_id, None)
            self.writes = defaultdict(
                dict,
                {key: value for key, value in self.writes.items() if key[0] != thread_id},
            )
            self.blobs = {key: value for key, value in self.blobs.items() if key[0] != thread_id}

    def discard(self, audit_id: str) -> None:
        """Drop one audit from memory and rewrite the file without it."""
        self.storage.pop(audit_id, None)
        self.writes = defaultdict(
            dict,
            {key: value for key, value in self.writes.items() if key[0] != audit_id},
        )
        self.blobs = {key: value for key, value in self.blobs.items() if key[0] != audit_id}
        self._save()

    def _export(self) -> dict[str, Any]:
        threads: dict[str, Any] = {}
        for thread_id, namespaces in self.storage.items():
            exported_ns: dict[str, Any] = {}
            for namespace, checkpoints in namespaces.items():
                exported_ns[namespace] = {
                    checkpoint_id: {
                        "checkpoint": _typed_out(checkpoint),
                        "metadata": _typed_out(metadata),
                        "parent": parent,
                    }
                    for checkpoint_id, (checkpoint, metadata, parent) in checkpoints.items()
                }
            threads[thread_id] = exported_ns
        writes: list[dict[str, Any]] = []
        for (thread_id, namespace, checkpoint_id), tasks in self.writes.items():
            for (task_id, index), (task, channel, value, task_path) in tasks.items():
                writes.append(
                    {
                        "thread_id": thread_id,
                        "namespace": namespace,
                        "checkpoint_id": checkpoint_id,
                        "task_id": task_id,
                        "index": index,
                        "task": task,
                        "channel": channel,
                        "value": _typed_out(value),
                        "task_path": task_path,
                    }
                )
        blobs = [
            {
                "thread_id": thread_id,
                "namespace": namespace,
                "channel": channel,
                "version": version,
                "value": _typed_out(value),
            }
            for (thread_id, namespace, channel, version), value in self.blobs.items()
        ]
        return {"schema_version": SCHEMA_VERSION, "threads": threads, "writes": writes, "blobs": blobs}

    def _save(self) -> None:
        with self._file_lock:
            self._write()

    def _write(self) -> None:
        body = self._export()
        raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        envelope = {
            "schema_version": SCHEMA_VERSION,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "body": body,
        }
        temporary = self.path.with_name(self.path.name + f".{os.getpid()}.tmp")
        payload = json.dumps(envelope)
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)
        os.chmod(self.path, 0o600)
        self.persistent = True
        self.load_error = None

    def _load(self) -> None:
        if not self.path.is_file():
            return
        raw_bytes = self.path.read_bytes()
        if raw_bytes.startswith(_SQLITE_HEADER) or raw_bytes.startswith(b"\x80"):
            raise CheckpointRejected(
                "A legacy pickle checkpoint was not loaded. The file was not deleted."
            )
        try:
            envelope = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CheckpointRejected("The checkpoint file is not schema version 1 JSON.") from exc
        if not isinstance(envelope, dict) or envelope.get("schema_version") != SCHEMA_VERSION:
            raise CheckpointRejected("The checkpoint schema version is not supported.")
        body = envelope.get("body")
        if not isinstance(body, dict):
            raise CheckpointRejected("The checkpoint body is missing.")
        raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        if digest != envelope.get("sha256"):
            raise CheckpointRejected("The checkpoint checksum does not match the body.")
        self._import(body)

    def _import(self, body: dict[str, Any]) -> None:
        storage: dict[str, dict[str, dict[str, Any]]] = {}
        for thread_id, namespaces in (body.get("threads") or {}).items():
            if not isinstance(namespaces, dict):
                raise CheckpointRejected("The checkpoint thread table is invalid.")
            storage[str(thread_id)] = {}
            for namespace, checkpoints in namespaces.items():
                if not isinstance(checkpoints, dict):
                    raise CheckpointRejected("The checkpoint namespace is invalid.")
                storage[str(thread_id)][str(namespace)] = {}
                for checkpoint_id, row in checkpoints.items():
                    if not isinstance(row, dict):
                        raise CheckpointRejected("A checkpoint row is invalid.")
                    storage[str(thread_id)][str(namespace)][str(checkpoint_id)] = (
                        _typed_in(row.get("checkpoint") or {}),
                        _typed_in(row.get("metadata") or {}),
                        row.get("parent"),
                    )
        writes: dict[tuple[str, str, str], dict[tuple[str, int], tuple[Any, ...]]] = {}
        for row in body.get("writes") or []:
            if not isinstance(row, dict):
                raise CheckpointRejected("A checkpoint write is invalid.")
            key = (str(row.get("thread_id")), str(row.get("namespace")), str(row.get("checkpoint_id")))
            writes.setdefault(key, {})[(str(row.get("task_id")), int(row.get("index") or 0))] = (
                str(row.get("task") or ""),
                str(row.get("channel") or ""),
                _typed_in(row.get("value") or {}),
                str(row.get("task_path") or ""),
            )
        blobs: dict[tuple[str, str, str, str | int], tuple[str, bytes]] = {}
        for row in body.get("blobs") or []:
            if not isinstance(row, dict):
                raise CheckpointRejected("A checkpoint blob is invalid.")
            blobs[
                (
                    str(row.get("thread_id")),
                    str(row.get("namespace")),
                    str(row.get("channel")),
                    row.get("version"),
                )
            ] = _typed_in(row.get("value") or {})
        self.storage = defaultdict(lambda: defaultdict(dict), storage)
        self.writes = defaultdict(dict, writes)
        self.blobs = blobs


def read_checkpoint(saver: AuditCheckpointer, audit_id: str, requester: str) -> bool:
    """True when the requester is this audit and a checkpoint is held.

    Another audit id cannot read this checkpoint.
    """
    if requester != audit_id:
        return False
    return saver.holds(audit_id)
