# Audit isolation

## The idea

An index answers whatever question it is given. If every audit writes into the same index, the second question can receive the first audit's policy. Telling the model to ignore other policies does not help, because the other policy is already in the prompt.

Audit isolation means audit B cannot retrieve audit A's clauses. It does not mean Alice cannot read Bob's saved audits. That would be user isolation. It does not mean two companies are separated. That would be tenant isolation. Mantis v2.0 does the first one only.

## Why the old code was not enough

`app/policy_index.py` kept one `_memory_index` for the process. `retrieve_policy_clauses` took a query and no audit id. Pinecone used one index name and no namespace. `main.py` never cleared the index between requests.

## How this version works

1. `new_audit_id` in `app/scope.py` builds `aud_` plus 32 hex characters from `secrets.token_hex(16)`, which is 128 bits. A historical SQLite id of 12 hex characters still loads and can still name a namespace for cleanup. The PDF does not supply this value.
2. `AuditScope` refuses any id that does not match that pattern. Its `namespace` property returns that same id.
3. `index_policy_pages` and `retrieve_policy_clauses` require an `AuditScope`. A plain string raises `TypeError`.
4. In memory, a dictionary maps the audit id to its own `VectorStoreIndex`.
5. With a Pinecone key, the upsert, query, and delete functions receive that namespace. If the call fails, only that audit's memory index is used.
6. `register_inflight` writes the id to a local JSON file. `release_audit_index` deletes the memory entry and the namespace, then removes the id. This runs in a `finally` block in `app/main.py`, so a failed audit is cleaned up too.
7. Startup calls `ensure_single_process`, which holds an exclusive file lock for the life of this process. A second process stops instead of cleaning up. `reap_abandoned_indexes` deletes a namespace only when the registry names a Mantis audit id and the recorded process id is not running. This process's own audits are not treated as abandoned. Mantis does not coordinate several servers. Run one API process.
8. If the remote delete fails, the outcome is `cleanup_pending` and the id stays in the file for the next startup. The memory entry is still removed.

A mocked Pinecone function proves this process passes the audit id as the namespace. It does not prove a live Pinecone project behaves the same way.

## Python ideas worth naming

- A frozen dataclass (`AuditScope`) cannot be edited after it is created, so a request cannot swap the namespace later.
- A `threading.Lock` guards the dictionary because two audits can run at once.
- `try` / `finally` runs cleanup when the body raises.
- `secrets.token_hex` is the right tool for an unguessable id. `random` is not.

## Functions

| Name | File | Role |
| --- | --- | --- |
| `new_audit_id` | `app/scope.py` | Creates the id. |
| `AuditScope` | `app/scope.py` | The only handle retrieval accepts. |
| `index_policy_pages` | `app/policy_index.py` | Writes one policy into that audit's index. |
| `retrieve_policy_clauses` | `app/policy_index.py` | Reads that audit's index and drops foreign hits. |
| `release_audit_index` | `app/policy_index.py` | Deletes the index. |
| `reap_abandoned_indexes` | `app/policy_index.py` | Clears ids left by a crash. |
| `_audit_documents` | `app/main.py` | Creates the scope and always releases it. |

## What can still go wrong

- Two people using one deployment can still read each other's saved SQLite rows. That is not this change.
- A live Pinecone delete can fail. The id stays registered and the log says `cleanup_pending`.
- The in-flight file is protected by an exclusive lock and by process ids. A second API process refuses to start. Several machines are not supported.

## How to test it

```bash
PYTHONPATH=. python3 -m pytest tests/test_isolation.py -q
```

The concurrent test indexes two policies on two threads and checks that each query returns only its own marker phrase. The failure test indexes a clause, raises, and checks the memory map and the registry are empty.

## Interview answer

"Retrieval was process-global, so a later audit could be shown an earlier policy. I generate the audit id on the server, key the in-memory index by that id, and use the same id as the Pinecone namespace. Retrieval will not run without that scope. A finally block deletes the index after success and after failure, and a small registry lets the next process delete a namespace left behind by a crash. That separates audits. It does not separate users."

## Exercise

Write a function `belongs_to(clause_audit_id, scope_audit_id) -> bool` that returns true only when the two strings are identical and both match `aud_` plus 32 lowercase hex characters. Then write three asserts: a matching pair, a different audit, and the string `aud_FFFFFFFFFFFF`. Do not import Mantis. The point is the check, not the framework.
