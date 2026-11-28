"""Hybrid retrieval for procurement policy pages.

Policy text is embedded with FastEmbed on the local CPU and stored in Pinecone.
When ``PINECONE_API_KEY`` is unset, the same calls use an in-memory LlamaIndex
index so tests and offline runs still retrieve clauses. Contract and invoice
pages are not chunked here.
"""

from __future__ import annotations

import os
import time
from typing import Any

from dotenv import load_dotenv
from llama_index.core import Document, StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.embeddings.fastembed import FastEmbedEmbedding

_EMBED_MODEL_NAME = "BAAI/bge-small-en-v1.5"
_EMBED_DIMENSION = 384
_CHUNK_SIZE = 480
_CHUNK_OVERLAP = 60

_embed_model: FastEmbedEmbedding | None = None
_memory_index: VectorStoreIndex | None = None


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


def is_policy_document(document_name: str) -> bool:
    """True when a file should be retrieved as policy rather than parsed as a table."""
    folded = document_name.casefold()
    return "policy" in folded or "policies" in folded


def embedding_model() -> FastEmbedEmbedding:
    """Return the shared local embedding model (384 dimensions)."""
    global _embed_model
    if _embed_model is None:
        _embed_model = FastEmbedEmbedding(model_name=_EMBED_MODEL_NAME)
    return _embed_model


def reset_local_policy_index() -> None:
    """Drop the in-memory index. Pinecone data is left unchanged."""
    global _memory_index
    _memory_index = None


def _documents(doc_name: str, pages: list[dict[str, Any]]) -> list[Document]:
    """One document per non-empty policy page, preserving page metadata."""
    documents: list[Document] = []
    for page in pages:
        text = str(page.get("text", "")).strip()
        if not text:
            continue
        try:
            page_number = int(page.get("page_number", 1))
        except (TypeError, ValueError):
            page_number = 1
        documents.append(
            Document(
                text=text,
                metadata={"doc_name": doc_name, "page_number": page_number},
                id_=f"{doc_name}:{page_number}",
            )
        )
    return documents


def _splitter() -> SentenceSplitter:
    return SentenceSplitter(chunk_size=_CHUNK_SIZE, chunk_overlap=_CHUNK_OVERLAP)


def _index_in_memory(documents: list[Document]) -> int:
    """Chunk policy pages into the process-local index."""
    global _memory_index
    embed_model = embedding_model()
    if _memory_index is None:
        _memory_index = VectorStoreIndex.from_documents(
            documents,
            embed_model=embed_model,
            transformations=[_splitter()],
        )
    else:
        for document in documents:
            _memory_index.insert(document)
    return len(documents)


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


def _index_in_pinecone(documents: list[Document], api_key: str) -> int:
    from llama_index.vector_stores.pinecone import PineconeVectorStore

    pinecone_index = _ensure_pinecone_index(api_key, _index_name())
    vector_store = PineconeVectorStore(pinecone_index=pinecone_index)
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    VectorStoreIndex.from_documents(
        documents,
        storage_context=storage_context,
        embed_model=embedding_model(),
        transformations=[_splitter()],
    )
    return len(documents)


def index_policy_pages(doc_name: str, pages: list[dict[str, Any]]) -> int:
    """Chunk policy pages and upsert them.

    Returns the number of pages indexed. Pinecone failures fall back to the
    in-memory index so an audit can still continue.
    """
    documents = _documents(doc_name, pages)
    if not documents:
        return 0
    api_key = _pinecone_api_key()
    if not api_key:
        return _index_in_memory(documents)
    try:
        return _index_in_pinecone(documents, api_key)
    except Exception:
        return _index_in_memory(documents)


def _active_index() -> VectorStoreIndex | None:
    """Return the index that should answer retrieval, or none when it is empty."""
    api_key = _pinecone_api_key()
    if api_key:
        try:
            from llama_index.vector_stores.pinecone import PineconeVectorStore

            pinecone_index = _ensure_pinecone_index(api_key, _index_name())
            vector_store = PineconeVectorStore(pinecone_index=pinecone_index)
            return VectorStoreIndex.from_vector_store(
                vector_store,
                embed_model=embedding_model(),
            )
        except Exception:
            return _memory_index
    return _memory_index


def retrieve_policy_clauses(query: str, top_k: int = 5) -> list[dict[str, Any]]:
    """Return the closest policy clauses, each with document and page metadata."""
    cleaned = query.strip()
    if not cleaned or top_k < 1:
        return []
    index = _active_index()
    if index is None:
        return []
    matches = index.as_retriever(similarity_top_k=top_k).retrieve(cleaned)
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
                "score": float(score) if isinstance(score, (int, float)) else None,
            }
        )
    return [clause for clause in clauses if clause["text"]]
