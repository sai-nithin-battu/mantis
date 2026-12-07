# Deployment verification

Status words mean only what was done in this workspace. A file on disk is not a running service.

| Component | Status | Evidence |
| --- | --- | --- |
| Python application | Locally tested | `python -m pytest` and `python -m evaluations.gates` on 3.12.3 |
| FastAPI | Locally tested | API tests, including `/health` and `/api/jobs` |
| SQLite | Locally tested | Job tests and the backup test on a temporary file |
| PostgreSQL | Locally tested | Docker `postgres:16-alpine` on `127.0.0.1:5432`. Alembic, claims, fencing, `Numeric` £200.00, and `pg_dump` / `pg_restore` passed. This is not Azure Database for PostgreSQL |
| pgvector | Not a working adapter | `describe()["tested"]` is false. `connect` raises `PgVectorUntested`. No extension was installed |
| Docker | Image built locally | `mantis:preview`, 267,744,074 bytes, Python 3.11.18, uid 10001. Not published |
| Docker Compose | Locally tested | API healthy on `127.0.0.1:8000`. One worker. Shared volume. Synthetic £200.00 job. Restart kept the row. Container-to-container TCP failed while `iptables-legacy` FORWARD was DROP and Docker 29's bridge accepts lived only in `iptables-nft`. FORWARD was set to ACCEPT to confirm that diagnosis, then restored to DROP. The permissive policy was not left in place |
| GitHub Actions | Executed | Run 47736442583 passed. Offline tests 180 passed, 3 skipped, 26 deselected on Python 3.11 and 3.12. Embedding tests were not executed: `INTEGRATION PREREQUISITE UNAVAILABLE`. PostgreSQL job 1 passed, 1 deselected. Image build passed and was not published |
| Terraform | Validated, not applied | Terraform 1.9.8, azurerm 3.117.1, `fmt -check`, `init -backend=false`, `validate`. No credentials |
| Azure | Not deployed | No blob adapter. No subscription. Validation is not a deployment |
| MCP | Locally tested | Fixture and repository stdio tests. No network listener |
| n8n | Executed locally | `n8nio/n8n:1.76.1` on the Compose network. The HTTP node sends two PDF parts named `files`. A synthetic pair completed at £200.00 GBP in 2 polls. The same idempotency key returned the same job. Different bytes returned HTTP 409. An unmatched policy was recorded as human review. A corrupt PDF ended as a failed job after the worker stayed up. No email and no cloud account. Credentials stayed in the environment |
| OpenTelemetry | Locally tested | In-memory exporter, bounded to 200 spans by default. No collector |
| Langfuse | Not implemented | No server and no account |
| Groq | Mock-tested | Gateway tests use a mock. `MANTIS_LIVE_INFERENCE` stayed unset. No hosted call |
| Pinecone | Not implemented as a live path | Code remains. The key is unset in tests. No index was called |
| Ollama | Not implemented | The binary is not installed. The gateway refuses the provider without calling a model |

Historical GitHub Actions run 46203682953 is a v1 result on Python 3.11.18. It is not a result for this workflow file.
