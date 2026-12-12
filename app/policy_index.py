"""Policy retrieval for procurement policy pages.

Policy text is chunked by clause, then ranked with BM25, FastEmbed, or both.
Each audit gets its own in-memory index and its own lexical list. Pinecone,
when configured, still uses one namespace per audit. That live path is not
called from the tests. Contract and invoice pages are not chunked here.

This isolates audits from each other. It does not isolate users or tenants.
A mocked Pinecone client does not prove that a live Pinecone project is isolated.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import fcntl

from dotenv import load_dotenv

from app.telemetry import traced
from llama_index.core import Document, StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.embeddings.fastembed import FastEmbedEmbedding

from app.chunking import chunk_page
from app.ranking import bm25_rank, overlap_rerank, reciprocal_rank_fusion
from app.scope import AuditScope

_EMBED_MODEL_NAME = "BAAI/bge-small-en-v1.5"
_EMBED_DIMENSION = 384
_CHUNK_SIZE = 480
_CHUNK_OVERLAP = 60
_MAX_CHUNKS = 80
_MAX_QUERY_CHARS = 2_000
_MAX_TOP_K = 5


class WorkloadLimit(RuntimeError):
    """The policy text is larger than this process will embed."""


class RetrievalFailed(RuntimeError):
    """Dense retrieval failed. The message does not include document text."""

_embed_model: FastEmbedEmbedding | None = None
_memory_indexes: dict[str, VectorStoreIndex] = {}
_lexical: dict[str, list[dict[str, Any]]] = {}
_STRATEGIES = ("lexical", "dense", "hybrid", "hybrid_rerank")
_lock = threading.Lock()
_process_locks: dict[str, Any] = {}
logger = logging.getLogger("mantis")


def _load_env() -> None:
    """Load the project env file without overriding variables already set.

    The path is read from the graph module so tests can redirect it.
    """
    from app.graph import _ENV_FILE

    load_dotenv(_ENV_FILE)


def _pinecone_api_key() -> str:
    _load_env()
    return (os.getenv("PINECONE_API_KEY") or "").strip()


def _index_name() -> str:
    _load_env()
    return (os.getenv("PINECONE_INDEX_NAME") or "mantis-policies").strip() or "mantis-policies"


def registry_path() -> Path:
    """File of audit ids whose indexes may still exist after a crash."""
    configured = (os.getenv("MANTIS_INDEX_REGISTRY") or "").strip()
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent.parent / ".mantis_inflight.json"


def is_policy_document(document_name: str, text: str = "", explicit_role: str | None = None) -> bool:
    """True when the document role is procurement policy.

    The filename still counts, so existing policy files keep their role.
    Page text can classify a file whose name does not contain "policy".
    An uncertain file stays unknown and is not indexed.
    """
    from app.roles import is_procurement_policy

    return is_procurement_policy(document_name, text, explicit_role)


def embedding_model() -> FastEmbedEmbedding:
    """Return the shared local embedding model (384 dimensions)."""
    global _embed_model
    if _embed_model is None:
        _embed_model = FastEmbedEmbedding(model_name=_EMBED_MODEL_NAME)
    return _embed_model


def reset_local_policy_index() -> None:
    """Drop every in-memory audit index. Pinecone data is left unchanged."""
    with _lock:
        _memory_indexes.clear()
        _lexical.clear()


def open_memory_audit_ids() -> list[str]:
    """Audit ids that still have a process-local index. For tests and cleanup."""
    with _lock:
        return sorted(_memory_indexes)


def _read_registry() -> tuple[list[dict[str, Any]], bool]:
    """Return entries and whether the file was readable.

    A corrupt file returns an empty list and ``False``. Callers must not
    rewrite it, and must not delete namespaces from it.
    """
    path = registry_path()
    if not path.is_file():
        return [], True
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("In-flight index registry is unreadable. It was left in place.")
        return [], False
    raw = payload.get("inflight") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        return [], False
    entries: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, str):
            entries.append({"audit_id": item, "pid": None})
        elif isinstance(item, dict) and isinstance(item.get("audit_id"), str):
            pid = item.get("pid")
            entries.append(
                {
                    "audit_id": item["audit_id"],
                    "pid": pid if isinstance(pid, int) else None,
                }
            )
    return entries, True


def _write_registry(entries: list[dict[str, Any]]) -> None:
    """Replace the registry atomically. A crash mid-write keeps the previous file."""
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps({"inflight": entries}, ensure_ascii=True))
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def register_inflight(scope: AuditScope) -> None:
    """Remember an audit id and this process id.

    The process id is the evidence a later startup uses. An entry with no
    process id, or with a process that is still running, is not abandoned.
    """
    if not isinstance(scope, AuditScope):
        raise TypeError("Registration requires an AuditScope created by the server.")
    with _lock:
        current, readable = _read_registry()
        if not readable:
            logger.warning("In-flight index registry was unreadable and was not overwritten.")
            return
        kept = [item for item in current if item.get("audit_id") != scope.audit_id]
        kept.append({"audit_id": scope.audit_id, "pid": os.getpid()})
        _write_registry(kept)


def _unregister(audit_id: str) -> None:
    with _lock:
        current, readable = _read_registry()
        if not readable:
            return
        _write_registry([item for item in current if item.get("audit_id") != audit_id])


def _pid_is_alive(pid: int | None) -> bool:
    """True when the process might still be inside this audit.

    ``None`` is not evidence of death. A permission error means the process
    exists and belongs to someone else, so it is treated as alive.
    """
    if pid is None:
        return True
    if pid == os.getpid():
        return True
    if pid <= 0:
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def ensure_single_process() -> None:
    """Refuse to run beside another Mantis process that shares this registry.

    The lock is an exclusive ``flock`` held until this process exits. It is
    not a distributed lock. A second process, including another Uvicorn
    worker, must stop rather than reap audits the first process is still
    running. Threads inside this process share the lock.
    """
    path = registry_path()
    key = str(path)
    if key in _process_locks:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    handle = lock_path.open("a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise RuntimeError(
            "Mantis policy cleanup supports one API process. "
            "Another process holds the index lock, so this process will not start "
            "and will not delete that process's indexes."
        ) from exc
    _process_locks[key] = handle


def _documents(doc_name: str, pages: list[dict[str, Any]], scope: AuditScope) -> list[Document]:
    """One document per non-empty policy page, tagged with this audit only."""
    documents: list[Document] = []
    for page in pages:
        text = str(page.get("text", "")).strip()
        if not text:
            continue
        try:
            page_number = int(page["page_number"])
        except (KeyError, TypeError, ValueError):
            continue
        if page_number < 1:
            continue
        documents.append(
            Document(
                text=text,
                metadata={
                    "audit_id": scope.audit_id,
                    "doc_name": doc_name,
                    "page_number": page_number,
                },
                id_=f"{scope.audit_id}:{doc_name}:{page_number}",
            )
        )
    return documents


def _splitter() -> SentenceSplitter:
    return SentenceSplitter(chunk_size=_CHUNK_SIZE, chunk_overlap=_CHUNK_OVERLAP)


def _reject_oversized_embedding(documents: list[Document]) -> None:
    """Stop before FastEmbed when the estimated chunk count is too high.

    This does not cancel an embedding that has already started.
    """
    step = max(1, _CHUNK_SIZE - _CHUNK_OVERLAP)
    estimated = 0
    for document in documents:
        text = document.text or ""
        if not text:
            continue
        estimated += max(1, (len(text) + step - 1) // step)
    if estimated > _MAX_CHUNKS:
        raise WorkloadLimit("The policy text is too large to embed in this process.")


def bounded_retrieval(query: str, top_k: int) -> tuple[str, int]:
    """Cap the query string and the number of clauses read for one audit."""
    cleaned = query.strip()[:_MAX_QUERY_CHARS]
    if top_k < 1:
        return cleaned, 0
    return cleaned, min(top_k, _MAX_TOP_K)


def retrieval_strategy() -> str:
    """The local ranking mode. An unknown value uses hybrid."""
    chosen = (os.getenv("MANTIS_RETRIEVAL_STRATEGY") or "dense").strip().lower()
    if chosen not in _STRATEGIES:
        return "hybrid"
    return chosen


def _chunks_from_documents(documents: list[Document], scope: AuditScope) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for document in documents:
        metadata = document.metadata or {}
        try:
            page_number = int(metadata.get("page_number", 0))
        except (TypeError, ValueError):
            continue
        chunks.extend(
            chunk_page(
                document.text or "",
                audit_id=scope.audit_id,
                doc_name=str(metadata.get("doc_name", "")),
                page_number=page_number,
                role="procurement_policy",
            )
        )
    if len(chunks) > _MAX_CHUNKS:
        raise WorkloadLimit("The policy text is too large to embed in this process.")
    return chunks


def _remember_lexical(scope: AuditScope, chunks: list[dict[str, Any]]) -> None:
    bucket = _lexical.setdefault(scope.audit_id, [])
    seen = {str(item.get("clause_id")) for item in bucket}
    for chunk in chunks:
        if str(chunk.get("clause_id")) in seen:
            continue
        bucket.append(chunk)
        seen.add(str(chunk.get("clause_id")))


def _index_in_memory(documents: list[Document], scope: AuditScope) -> int:
    """Embed clause chunks into the index that belongs to this audit id."""
    from llama_index.core.schema import TextNode

    chunks = _chunks_from_documents(documents, scope)
    nodes = [
        TextNode(
            text=str(chunk["text"]),
            metadata={
                "audit_id": chunk["audit_id"],
                "doc_name": chunk["doc_name"],
                "page_number": chunk["page_number"],
                "role": chunk["role"],
                "clause_id": chunk["clause_id"],
            },
            id_=str(chunk["clause_id"]),
        )
        for chunk in chunks
    ]
    embed_model = embedding_model()
    with _lock:
        _remember_lexical(scope, chunks)
        existing = _memory_indexes.get(scope.audit_id)
        if existing is None:
            _memory_indexes[scope.audit_id] = VectorStoreIndex(nodes, embed_model=embed_model)
        elif nodes:
            existing.insert_nodes(nodes)
    return len(chunks)


def _ensure_pinecone_index(api_key: str, name: str) -> Any:
    """Create the serverless index when it is missing, then return a handle."""
    from pinecone import Pinecone, ServerlessSpec

    client = Pinecone(api_key=api_key)
    if not client.has_index(name):
        client.create_index(
            name=name,
            dimension=_EMBED_DIMENSION,
            metric="cosine",
            spec=ServerlessSpec(cloud="aws", region="us-east-1"),
        )
    for _attempt in range(30):
        description = client.describe_index(name)
        status = getattr(description, "status", None)
        ready = getattr(status, "ready", None)
        if ready is None and isinstance(status, dict):
            ready = status.get("ready")
        if ready is None or ready:
            break
        time.sleep(1)
    return client.Index(name)


def _pinecone_upsert(documents: list[Document], namespace: str, api_key: str) -> int:
    """Upsert into one namespace. Tests replace this function and do not go live."""
    from llama_index.vector_stores.pinecone import PineconeVectorStore

    pinecone_index = _ensure_pinecone_index(api_key, _index_name())
    vector_store = PineconeVectorStore(pinecone_index=pinecone_index, namespace=namespace)
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    VectorStoreIndex.from_documents(
        documents,
        storage_context=storage_context,
        embed_model=embedding_model(),
        transformations=[_splitter()],
    )
    return len(documents)


def _pinecone_retrieve(query: str, namespace: str, api_key: str, top_k: int) -> list[dict[str, Any]]:
    """Retrieve inside one namespace. Tests replace this function."""
    from llama_index.vector_stores.pinecone import PineconeVectorStore

    pinecone_index = _ensure_pinecone_index(api_key, _index_name())
    vector_store = PineconeVectorStore(pinecone_index=pinecone_index, namespace=namespace)
    index = VectorStoreIndex.from_vector_store(vector_store, embed_model=embedding_model())
    return _clauses_from_matches(index.as_retriever(similarity_top_k=top_k).retrieve(query))


def _pinecone_delete_namespace(namespace: str, api_key: str) -> None:
    """Delete one namespace. Tests replace this function."""
    pinecone_index = _ensure_pinecone_index(api_key, _index_name())
    pinecone_index.delete(delete_all=True, namespace=namespace)


def _clauses_from_matches(matches: list[Any]) -> list[dict[str, Any]]:
    clauses: list[dict[str, Any]] = []
    for match in matches:
        node = getattr(match, "node", match)
        metadata = dict(getattr(node, "metadata", {}) or {})
        text = node.get_content() if hasattr(node, "get_content") else str(getattr(node, "text", ""))
        page_number = metadata.get("page_number", 1)
        try:
            page_number = int(page_number)
        except (TypeError, ValueError):
            page_number = 1
        score = getattr(match, "score", None)
        clauses.append(
            {
                "text": text.strip(),
                "doc_name": str(metadata.get("doc_name", "")),
                "page_number": page_number,
                "audit_id": str(metadata.get("audit_id", "")),
                "score": float(score) if isinstance(score, (int, float)) else None,
            }
        )
    return [clause for clause in clauses if clause["text"]]


def _keep_clause(clause: dict[str, Any], scope: AuditScope) -> bool:
    """Drop a hit that belongs to another audit or another upload."""
    if clause.get("audit_id") != scope.audit_id:
        return False
    if scope.document_names and clause.get("doc_name") not in scope.document_names:
        return False
    return True


@traced("document.indexing")
def index_policy_pages(doc_name: str, pages: list[dict[str, Any]], scope: AuditScope) -> int:
    """Chunk one policy into this audit's index.

    The namespace is ``scope.namespace``, which is the server audit id.
    A Pinecone failure uses a private memory index for that same id.
    """
    if not isinstance(scope, AuditScope):
        raise TypeError("Indexing requires an AuditScope created by the server.")
    documents = _documents(doc_name, pages, scope)
    if not documents:
        return 0
    _reject_oversized_embedding(documents)
    chunks = _chunks_from_documents(documents, scope)
    with _lock:
        _remember_lexical(scope, chunks)
    from app.observe import elapsed_ms, log_event, note_process

    started = time.perf_counter()
    if retrieval_strategy() == "lexical":
        log_event(
            "indexing_completed",
            stage="index",
            outcome="ok",
            duration_ms=elapsed_ms(started),
            retrieval_backend="lexical",
        )
        return len(chunks)
    api_key = _pinecone_api_key()
    backend = "memory"
    if not api_key:
        indexed = _index_in_memory(documents, scope)
    else:
        try:
            indexed = _pinecone_upsert(documents, scope.namespace, api_key)
            backend = "pinecone"
        except Exception:
            note_process("fallbacks")
            log_event(
                "local_fallback_activated",
                stage="index",
                provider="pinecone",
                retrieval_backend="memory",
                fallback="memory",
                outcome="fallback",
            )
            indexed = _index_in_memory(documents, scope)
    log_event(
        "indexing_completed",
        stage="index",
        outcome="ok",
        duration_ms=elapsed_ms(started),
        retrieval_backend=backend,
    )
    return indexed


def retrieve_policy_clauses(query: str, scope: AuditScope, top_k: int = 5) -> list[dict[str, Any]]:
    """Return clauses for this audit only.

    There is no search of a shared index. A missing or forged scope cannot
    select a namespace.
    """
    if not isinstance(scope, AuditScope):
        raise TypeError("Retrieval requires an AuditScope created by the server.")
    cleaned, top_k = bounded_retrieval(query, top_k)
    if not cleaned or top_k < 1:
        return []
    from app.observe import elapsed_ms, log_event, note_process

    started = time.perf_counter()
    api_key = _pinecone_api_key()
    clauses: list[dict[str, Any]]
    backend = "memory"
    if api_key:
        try:
            clauses = _pinecone_retrieve(cleaned, scope.namespace, api_key, top_k)
            backend = "pinecone"
        except Exception:
            note_process("fallbacks")
            log_event(
                "local_fallback_activated",
                stage="retrieval",
                provider="pinecone",
                retrieval_backend="memory",
                fallback="memory",
                outcome="fallback",
            )
            clauses = _memory_clauses(cleaned, scope, top_k)
    else:
        clauses = _memory_clauses(cleaned, scope, top_k)
    kept = [clause for clause in clauses if _keep_clause(clause, scope)]
    latency_ms = elapsed_ms(started)
    for rank, clause in enumerate(kept, start=1):
        identity = "|".join(
            (
                scope.audit_id,
                str(clause.get("doc_name", "")),
                str(clause.get("page_number", "")),
                hashlib.sha256(str(clause.get("text", "")).encode("utf-8")).hexdigest(),
            )
        )
        clause["clause_id"] = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
        clause["rank"] = rank
        clause["method"] = backend
        clause["latency_ms"] = latency_ms
    log_event(
        "retrieval_completed",
        stage="retrieval",
        outcome="ok",
        duration_ms=latency_ms,
        retrieval_backend=backend,
    )
    return kept


def public_observations(clauses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Retrieval facts for metrics. The clause text stays inside the process."""
    observations: list[dict[str, Any]] = []
    for clause in clauses:
        if "clause_id" not in clause:
            continue
        observations.append(
            {
                "clause_id": clause["clause_id"],
                "document_name": clause.get("doc_name", ""),
                "page_number": clause.get("page_number", 1),
                "rank": clause.get("rank", 0),
                "method": clause.get("method", "memory"),
                "latency_ms": clause.get("latency_ms", 0),
                "applicability": "candidate",
            }
        )
    return observations


def _scoped_chunks(scope: AuditScope) -> list[dict[str, Any]]:
    """Clauses for this audit, filtered before any ranking."""
    with _lock:
        stored = list(_lexical.get(scope.audit_id, []))
    kept: list[dict[str, Any]] = []
    seen: set[str] = set()
    for chunk in stored:
        clause_id = str(chunk.get("clause_id") or "")
        if not clause_id or clause_id in seen:
            continue
        if chunk.get("audit_id") != scope.audit_id:
            continue
        if chunk.get("role") not in {None, "", "procurement_policy"}:
            continue
        if scope.document_names and chunk.get("doc_name") not in scope.document_names:
            continue
        seen.add(clause_id)
        kept.append(chunk)
    return kept


def _memory_clauses(query: str, scope: AuditScope, top_k: int) -> list[dict[str, Any]]:
    """Rank this audit's chunks. Other audits are not in the candidate list."""
    corpus = _scoped_chunks(scope)
    if not corpus:
        return []
    strategy = retrieval_strategy()
    by_id = {str(chunk["clause_id"]): chunk for chunk in corpus}
    lexical_ids = [] if strategy == "dense" else bm25_rank(query, corpus)
    dense_ids: list[str] = []
    if strategy != "lexical":
        with _lock:
            index = _memory_indexes.get(scope.audit_id)
        if index is not None:
            window = min(_MAX_CHUNKS, max(top_k * 4, top_k))
            try:
                matches = _clauses_from_matches(index.as_retriever(similarity_top_k=window).retrieve(query))
            except Exception as exc:
                if strategy == "dense":
                    raise RetrievalFailed("The embedding query failed.") from exc
                matches = []
            for clause in matches:
                if not _keep_clause(clause, scope):
                    continue
                identity = "|".join(
                    (
                        scope.audit_id,
                        str(clause.get("doc_name", "")),
                        str(clause.get("page_number", "")),
                        hashlib.sha256(str(clause.get("text", "")).encode("utf-8")).hexdigest(),
                    )
                )
                clause_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
                clause["clause_id"] = clause_id
                clause.setdefault("role", "procurement_policy")
                current = by_id.get(clause_id)
                if current is None:
                    by_id[clause_id] = clause
                elif clause.get("score") is not None:
                    current["score"] = clause["score"]
                if clause_id not in dense_ids:
                    dense_ids.append(clause_id)
    if strategy == "lexical":
        ordered = lexical_ids
    elif strategy == "dense":
        ordered = dense_ids
    else:
        ordered = reciprocal_rank_fusion([lexical_ids, dense_ids])
    if strategy == "hybrid_rerank":
        ordered = overlap_rerank(query, ordered, list(by_id.values()))
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for clause_id in ordered:
        if clause_id in seen or clause_id not in by_id:
            continue
        seen.add(clause_id)
        selected.append(dict(by_id[clause_id]))
        if len(selected) >= top_k:
            break
    for clause in selected:
        clause["strategy"] = strategy
    return selected


def release_audit_index(scope: AuditScope) -> str:
    """Delete this audit's memory index and its Pinecone namespace.

    Returns ``released`` or ``cleanup_pending`` when the remote delete failed.
    The memory entry is removed either way. A second call is safe. This
    function does not raise after the scope has been checked, so a ``finally``
    block cannot hide the audit error that caused the cleanup.
    """
    if not isinstance(scope, AuditScope):
        raise TypeError("Cleanup requires an AuditScope created by the server.")
    with _lock:
        _memory_indexes.pop(scope.audit_id, None)
        _lexical.pop(scope.audit_id, None)
    api_key = _pinecone_api_key()
    outcome = "released"
    if api_key:
        try:
            _pinecone_delete_namespace(scope.namespace, api_key)
        except Exception:
            outcome = "cleanup_pending"
    if outcome == "released":
        _unregister(scope.audit_id)
    return outcome


def reap_abandoned_indexes() -> list[str]:
    """Delete indexes whose owning process is already dead.

    An entry is abandoned only when it has a process id and that process is
    not running. The current process's own audits are left alone. An entry
    with no process id is not evidence of a crash. A corrupt registry is left
    untouched. Only ids that match a Mantis audit id are deleted. A mocked
    delete does not show that a live Pinecone project was cleaned.

    Call ``ensure_single_process`` before this at startup. This function does
    not try to coordinate several servers.
    """
    entries, readable = _read_registry()
    if not readable:
        return []
    reaped: list[str] = []
    for entry in entries:
        audit_id = str(entry.get("audit_id") or "")
        try:
            scope = AuditScope(audit_id)
        except ValueError:
            logger.warning("Skipped an inflight registry entry that is not an audit id.")
            continue
        if _pid_is_alive(entry.get("pid") if isinstance(entry.get("pid"), int) else None):
            logger.info("Left active policy index in place for audit %s.", scope.audit_id)
            continue
        outcome = release_audit_index(scope)
        if outcome == "released":
            logger.info("Reaped abandoned policy index for audit %s.", scope.audit_id)
            reaped.append(scope.audit_id)
    return reaped
