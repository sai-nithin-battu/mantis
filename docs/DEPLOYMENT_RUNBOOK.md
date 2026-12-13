# Deployment and maintenance

Two profiles use the same image.

| Profile | What runs | What stays out |
| --- | --- | --- |
| Public demo | One web process, SQLite, offline rules reviewer, lexical retrieval. Render free tier instructions are in [RENDER.md](RENDER.md). | PostgreSQL, the worker, n8n, Pinecone, and hosted inference. |
| Engineering preview | Compose, one API, an optional worker, optional PostgreSQL 16, optional n8n, and a mounted FastEmbed cache. | A public Render disk. Nothing here provisions a paid database. |

Commands below are for a local machine. The restricted V2 public demo is deployed on Azure Container Apps. See [AZURE.md](AZURE.md) and [AZURE_DEPLOYMENT_GUIDE.md](AZURE_DEPLOYMENT_GUIDE.md). GitHub Actions run 49043399857 succeeded for that image. Render deploy logs for the failed attempts were not available in this repository.

## Local startup

```bash
python -m pip install -r requirements-dev.txt
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH=/models PYTHONPATH=. python -m app.serve
```

`app.serve` binds `127.0.0.1` in local mode. Mount or point `FASTEMBED_CACHE_PATH` at an existing FastEmbed cache. The process does not download weights when `HF_HUB_OFFLINE=1`.

## API and worker

The API is `python -m app.serve`. The worker is `python -m app.persistence.worker`. It calls `run_once` until SIGTERM. Run one worker against a SQLite file. A second writer can corrupt it or block on a lock.

## Migrations

`python -m app.migrate` calls `ensure_schema`. Two processes share `MANTIS_MIGRATE_LOCK`, or a lock beside the SQLite file when that variable is unset. The upgrade holds the lock. The desk database in `MANTIS_DB_PATH` is a different file and is not migrated by Alembic.

## Configuration

Environment variables supply the bind address, exposure mode, token, database URL, job directory, and model-call caps. Do not commit `.env`. Network mode refuses to start without a token from `secrets.token_urlsafe(32)`.

## Health and logs

`GET /health` is the liveness body `{"status":"ok","service":"mantis","exposure":...}`. `GET /health/operations` reports the model mode and the circuit, without secrets. Logs are JSON on stderr. Search by `audit_id` or `request_id`.

## Backup and restore

The exercise in `tests/test_release_safety.py::test_sqlite_backup_restores_the_amount` creates a temporary SQLite file, stores a verified finding of £50.00, copies the file, and reads the copy. It does not open a user database.

For a real file, stop the writer, copy `jobs.sqlite` and `desk.sqlite` with `sqlite3 source ".backup backup.sqlite"`, and check a known audit id after restoring the copy to a new path. Do not point the running process at the backup until the copy has been read successfully.

A local PostgreSQL 16 container was dumped with `pg_dump -Fc` and restored with `pg_restore`. The restored amount was £50.00. That exercise used an isolated database. Do not treat the SQLite copy as proof of the PostgreSQL path, and do not treat the local server as Azure.

## Interrupted jobs

`recover_expired` queues a job whose lease has ended. The next `run_once` claims it. That is at-least-once. A second complete is rejected by the fence.

## Rollback

Application rollback is the previous image or the previous git revision. Schema rollback is `alembic downgrade`, which the migration test runs on an empty file. A downgrade of a file that already holds audits can drop columns. Take a backup first. An image rollback does not undo a migration that already committed.

## Secret rotation

Generate a new token with `secrets.token_urlsafe(32)`, set `MANTIS_API_TOKEN`, and restart the API. The old token stops working at restart. There is no per-person revocation. Groq and Pinecone keys, if ever used, rotate in the same way and stay out of the image and the workflow JSON.

## Dependency updates

Change a pin only when a test fails or a reviewed advisory applies. Run `python -m pip check`, the offline pytest suite, and `python -m evaluations.gates`. Do not claim a vulnerability scan unless a scanner and its database actually ran.

## Incidents

Use `docs/OPERATIONS_RUNBOOK.md` for provider, quota, retrieval, lease, and checkpoint cases. This page adds the deployment steps around those events.
