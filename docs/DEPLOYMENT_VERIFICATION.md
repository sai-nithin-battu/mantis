# Deployment verification

Status words mean only what was done in this workspace. A file on disk is not a running service.

| Component | Status | Evidence |
| --- | --- | --- |
| Python application | Locally tested | `python -m pytest` and `python -m evaluations.gates` on 3.12.3 |
| FastAPI | Locally tested | API tests, including `/health` and `/api/jobs` |
| SQLite | Locally tested | Job tests and the backup test on a temporary file |
| PostgreSQL | Not implemented as a tested path | Models exist. The server was not started. The optional test stays skipped |
| pgvector | Not implemented as a tested path | `connect` raises `PgVectorUntested` |
| Docker | Configuration only | `Dockerfile` and `.dockerignore`. `docker` is not installed. The image was not built |
| Docker Compose | Configuration only | `docker-compose.yml`. `docker compose config` was not run |
| GitHub Actions | Configuration only | `.github/workflows/ci.yml`. This environment did not start a GitHub run |
| Terraform | Configuration only, unvalidated | `infra/terraform`. The `terraform` binary is not installed. Providers were not downloaded. `apply` was not run |
| Azure | Not implemented | Design in `docs/AZURE_DEPLOYMENT.md`. No subscription was used |
| MCP | Locally tested | Fixture and repository stdio tests. No network listener |
| n8n | Configuration only | `automation/n8n/mantis-audit.json` parses. The same steps ran in `tests/test_workflow.py` through FastAPI. The n8n process was not started |
| OpenTelemetry | Locally tested | In-memory exporter, bounded to 200 spans by default. No collector |
| Langfuse | Not implemented | No server and no account |
| Groq | Mock-tested | Gateway tests use a mock. `MANTIS_LIVE_INFERENCE` stayed unset. No hosted call |
| Pinecone | Not implemented as a live path | Code remains. The key is unset in tests. No index was called |
| Ollama | Not implemented | The binary is not installed. The gateway refuses the provider without calling a model |

Historical GitHub Actions run 46203682953 is a v1 result on Python 3.11.18. It is not a result for this workflow file.
