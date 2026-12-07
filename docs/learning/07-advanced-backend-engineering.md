# Advanced backend engineering

The desk still accepts `POST /api/audit` and writes one JSON row through `app/database.py`. Jobs are a second path. They do not replace that row, and they do not start PostgreSQL for you.

## Before and after

```mermaid
flowchart LR
  upload["POST /api/audit"] --> parse["Parse on the request"]
  parse --> orchestration["LangGraph"]
  orchestration --> blob["SQLite audits.result_json"]
```

```mermaid
flowchart LR
  submit["POST /api/jobs"] --> row["audit_job queued"]
  row --> worker["app/persistence/worker.py"]
  worker --> orchestration["Same LangGraph pipeline"]
  orchestration --> tables["stored_audit and child rows"]
```

`FastAPI BackgroundTasks` is not this queue. The request returns when the row is inserted. A worker has to call `run_once`.

## Request lifecycle

`app/main.py` builds the app and installs `jobs_router`. Middleware still checks the host, the origin, and, in network mode, the bearer token. `/api/jobs` sits under `/api/`, so `path_requires_auth` covers it. The shared secret is not a person and not a tenant.

`submit_job` reads the upload, then `asyncio.to_thread` inserts the job. The pipeline does not run inside that request, so the event loop is not held for parsing or a model call. The legacy audit route is still a synchronous handler. FastAPI runs that handler on its threadpool. It does block a worker thread for the whole audit.

## SQLite and PostgreSQL

`app/database.py` is the desk file, opened with the stdlib `sqlite3` module. Tests and local audits use it. Nothing in the job package migrates those rows.

`app/persistence/models.py` is SQLAlchemy. `Numeric(18, 2)` stores money. There is no `Float` column. `MANTIS_DATABASE_URL` selects the engine. Unset, the job file is SQLite. A `postgresql+psycopg://` URL uses the same models. PostgreSQL 16 was started in Docker and the job-store tests passed. The default suite still skips those tests when `MANTIS_POSTGRES_TEST_URL` is unset.

SQLite needs `PRAGMA foreign_keys=ON` on every connection. `app/persistence/session.py` sets it. PostgreSQL enforces foreign keys without that pragma.

## Alembic

`alembic/versions/0001_initial.py` creates the job, audit, document, finding, evidence, calculation, event, and review tables. `downgrade` drops them. A downgrade does not restore deleted rows. Do not point Alembic at a database you have not backed up. The desk file is left alone because the job URL is separate.

`ensure_schema` runs `upgrade head` once per URL. It does not copy `mantis_audits.db`.

## Transactions and the repository

`session_scope` commits if the block returns and rolls back if it raises. `app/persistence/repository.py` is the only writer the routes use. `complete` inserts the audit, the documents, the findings, the evidence, and the calculation, then sets the job to `completed`, in that one transaction. A crash before commit leaves the job running until the lease expires.

## Jobs, leases, and retries

States: `queued`, `running`, `completed`, `failed`, `interrupted`.

`claim` moves `queued` to `running` with `UPDATE ... WHERE state = 'queued'`. A second claim updates zero rows. `recover_expired` moves a stale `running` job to `interrupted`, then back to `queued` while attempts remain. After the last attempt it stays `failed`. That can run the same upload more than once. It is not exactly-once. There is no cancel endpoint.

The same `Idempotency-Key` returns the original job and does not insert another row.

## Exercises

1. In a Python shell, open a session, add a `Job`, raise `RuntimeError`, and show the id is absent. Which function drew the boundary?
2. Claim one job from two calls. Why does the second return `None` even though both calls can see the row first?
3. Set `lease_expires_at` in the past and call `recover_expired`. Which state comes back, and why is that not cancellation?
4. Explain why a confirmed amount of `1020.00` is a `Decimal` after a round trip, and what would be wrong with a binary float column.

## Interview answer

"The public audit route is still synchronous SQLite. Durable jobs are rows with a lease, a legal state graph, and a worker outside the request. I tested that on SQLite, including rollback, a double claim, an expired lease, and a Decimal amount. I did not claim PostgreSQL until a server actually ran the migration."
