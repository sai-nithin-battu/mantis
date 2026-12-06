# Core engineering report

Phase A only. Phases B to E have not been implemented. Nothing in this file was committed. No live Groq or Pinecone call was made. Additional spend is £0.

## Phase A — audit isolation

### Problem

Policy retrieval used one in-memory index for the process and one Pinecone index name. A second audit could retrieve the first audit's clauses. The audit id was created only after the graph finished, so it could not scope indexing.

### What changed

- `app/scope.py` creates `aud_` plus 32 hex characters (128 bits) and also accepts a historical 12-hex id for old rows and cleanup. SQLite still stores whatever id the audit was saved with.
- `app/policy_index.py` stores one memory index per audit id. Pinecone upsert, query, and delete receive that id as the namespace. A remote failure uses only that audit's memory index.
- `app/main.py` creates the scope before parsing and calls `release_audit_index` in `finally`.
- Startup takes a single-process lock, then reaps only registry entries whose process id is dead. A live process, a missing process id, and a corrupt registry do not cause a delete.
- The graph refuses to index or retrieve when the state has no server audit id.

This is audit isolation. It is not user isolation and it is not tenant isolation. Tests that replace `_pinecone_upsert`, `_pinecone_retrieve`, or `_pinecone_delete_namespace` do not establish live Pinecone isolation.

### Tests in this session

`PYTHONPATH=. python3 -m pytest -q` on 6 December 2026, after the reliability review: **38 passed in 3.30s**. Python 3.12.3. No live Groq or Pinecone call was made.

The new file is `tests/test_isolation.py` (8 tests). The previous offline suite is still included. This is not the historical GitHub Actions result of 25 passed.

## Not started

Citation states, the confirmed risk score, the Decimal calculator, network authentication, and the richer log fields. Historical `BENCHMARKS.md` was not edited and was not re-run.
