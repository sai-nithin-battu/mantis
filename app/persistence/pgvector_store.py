"""Optional pgvector adapter. This module does not open a database.

PostgreSQL and the ``vector`` extension were not available in the tested
environment. Calling ``connect`` raises. The local in-memory index remains
the path that the tests execute.

A later migration, which is not applied, would be:

    CREATE EXTENSION IF NOT EXISTS vector;
    CREATE TABLE policy_chunk (
        clause_id text PRIMARY KEY,
        audit_id text NOT NULL,
        doc_name text NOT NULL,
        page_number integer NOT NULL,
        role text NOT NULL,
        body text NOT NULL,
        embedding vector(384) NOT NULL
    );
    CREATE INDEX policy_chunk_audit ON policy_chunk (audit_id);
    CREATE INDEX policy_chunk_embedding ON policy_chunk
        USING hnsw (embedding vector_cosine_ops);
"""

from __future__ import annotations


class PgVectorUntested(RuntimeError):
    """pgvector retrieval has not been executed against a real database."""


def describe() -> dict[str, object]:
    """Status for operators. ``tested`` stays false until a real run exists."""
    return {
        "backend": "pgvector",
        "tested": False,
        "extension": "vector",
        "dimensions": 384,
        "metric": "cosine",
        "migration_applied": False,
    }


def connect(_url: str) -> None:
    """Refuse to pretend a connection succeeded."""
    raise PgVectorUntested(
        "pgvector is not connected. No pgvector-enabled PostgreSQL was tested."
    )
