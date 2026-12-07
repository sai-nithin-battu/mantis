# Mantis

Mantis is a local financial-audit desk. It reads synthetic contracts, invoices, and procurement policies, proposes discrepancies, and confirms a monetary loss only when a quote is on the named page and a Decimal calculation supports it.

The published engineering preview is [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1) on `main`. It is not a production release and it has no enterprise deployment. Hosted inference stayed off.

## On this page

- [What it does](#what-it-does)
- [Status of each capability](#status-of-each-capability)
- [Architecture](#architecture)
- [Install and run](#install-and-run)
- [Tests and evaluations](#tests-and-evaluations)
- [Security](#security)
- [Local deployment checks](#local-deployment-checks)
- [Known limitations](#known-limitations)

## What it does

Supplier invoices, contracts, and internal policies arrive as separate PDFs. A rate or a cap can differ between them. A summary from a language model can sound confident and still cite the wrong page or the wrong amount.

Mantis parses the PDFs, retrieves the policy clauses that belong to that audit, and runs a LangGraph workflow. A rules reviewer stands in when hosted inference is off. A deterministic verifier then checks citations and money. A person can record a review. That record does not mark the finding verified.

## Status of each capability

| Status | What that means here |
| --- | --- |
| Implemented | In the application and covered by the local test suite. |
| Locally tested | Exercised on this project beyond that suite. Not a published service. |
| Not validated | Code or a sketch exists. It was not run as a working deployment. |

| Capability | Status |
| --- | --- |
| `POST /api/audit`, queued `POST /api/jobs`, and one local worker | Implemented |
| PyMuPDF text, clause retrieval, and citation checks | Implemented |
| Decimal checks for unit rates, spending limits, and VAT | Implemented |
| Separate findings for two invoices, including equal amounts | Implemented |
| Review rows kept apart from `finding_state` | Implemented |
| stdio MCP server for one authorised audit | Implemented |
| JSON logs and in-memory traces, with no collector by default | Implemented |
| Offline rules reviewer | Implemented. This is the default. |
| BM25, reciprocal-rank fusion, and a small overlap rerank | Implemented, and not the default |
| Container image `mantis:preview` and Compose with one API and one worker | Locally tested. The image was not published. |
| PostgreSQL 16 as the job store, including backup restore | Locally tested. SQLite remains the default. |
| n8n 1.76.1 synthetic audit on the Compose network | Locally tested. It does not send email or move money. |
| Live Groq (`openai/gpt-oss-120b`, fallback `openai/gpt-oss-20b`) | Strict JSON schema was measured on 7 December 2026. Six of seven synthetic cases matched the expected amount. Conflicting contract rates confirmed no loss, and the audit status stayed `confirmed` rather than `review`. This is not a production or held-out result. |
| Pinecone, pgvector, and Ollama | Not validated. pgvector refuses to connect. |
| Azure | Not validated. Terraform validate passed. Nothing was applied, and there is no blob-storage adapter. |

## Architecture

```mermaid
flowchart TB
  pdf["PDF upload"] --> api["FastAPI"]
  api --> orchestration["LangGraph"]
  orchestration --> rules["Offline rules reviewer"]
  orchestration --> verify["Citation and Decimal checks"]
  orchestration --> store["SQLite"]
  worker["Worker"] --> store
  worker --> orchestration
```

The default path is local SQLite and the offline rules reviewer. PostgreSQL 16 was tested on this machine for the job store. pgvector still refuses to connect. Live Groq was not enabled. The Azure sketch validates as Terraform and was not applied.

| Mode | What actually runs |
| --- | --- |
| Offline rules reviewer | Default. `GROQ_API_KEY` is unset. Findings come from closed rules, not from a hosted model. |
| Scripted model | Tests replace the chat model. This checks the pipeline. It is not a quality score. |
| Live Groq | Hosted calls stay off unless `MANTIS_LIVE_INFERENCE=1` and a key are set. On 7 December 2026 the auditor used strict JSON schema. The £200 case was verified. A later seven-case run, plus one repeated two-invoice case, is recorded in the changelog. |

## Install and run

Install the local desk and the test tools together:

```bash
python -m pip install -r requirements-dev.txt
```

| File | Role |
| --- | --- |
| `requirements.txt` | Direct runtime constraints. Many names are unpinned, so a fresh resolve can select a newer compatible release. |
| `requirements-dev.txt` | Those constraints, the optional Pinecone client, pytest, and the PostgreSQL driver used by the integration tests. |
| `requirements.lock` | The frozen set installed in the image with `pip install -r requirements.lock`. It does not include the dev tools or the PostgreSQL driver, so the default image stays on SQLite. |

A freeze of the image built on 7 December 2026 matched `requirements.lock`. `pip-audit` reported no known vulnerabilities for that lock on that date. That is one scan, not a standing guarantee. `python -m pip check` only reports whether the already installed set is consistent.

Dense retrieval needs a prepared FastEmbed cache. The model id is `BAAI/bge-small-en-v1.5`. The local measurements used the ONNX snapshot `aa8f8b060edb00e03bfdd08813a2949946c8ba55` from `Qdrant/bge-small-en-v1.5-onnx-Q`. The procedure is in `docs/DEPENDENCIES.md`. The application does not download weights when `HF_HUB_OFFLINE=1`.

| Variable | Local default |
| --- | --- |
| `MANTIS_EXPOSURE` | `local`. The supported launcher binds `127.0.0.1` and does not require a token. |
| `MANTIS_LIVE_INFERENCE` | Unset. Hosted inference stays off. |
| `HF_HUB_OFFLINE` | Set to `1` for offline runs. |
| `FASTEMBED_CACHE_PATH` | Directory that already contains the embedding snapshot. |
| `MANTIS_DATABASE_URL` | SQLite job store. |
| `MANTIS_JOB_DIR` | Upload directory for queued jobs. |
| `GROQ_API_KEY` | Read from the environment. It is not hard-coded. |

Network exposure needs a long random `MANTIS_API_TOKEN`. That secret is shared by every caller. It is not a user identity.

Offline checks used for this change:

```bash
PYTHONPATH=. python -m pytest -m "not embedding and not external"
PYTHONPATH=. python -m evaluations.gates
PYTHONPATH=. python scripts/live_validation.py --mock-failures
```

The live suite stays closed until a key is already in the environment. It does not print the key. It was not executed here.

```bash
MANTIS_LIVE_VALIDATION=1 PYTHONPATH=. python scripts/live_validation.py --live --confirm-free-tier
```

```bash
export HF_HUB_OFFLINE=1
export FASTEMBED_CACHE_PATH=/path/to/cache
python -m app.serve
```

The desk is served on `127.0.0.1`. Health is `GET /health`. In another shell, with the same database URL and the same job directory:

```bash
python -m app.persistence.worker
```

One SQLite file supports one writer. A second worker on that file is not supported.

## Tests and evaluations

Offline unit tests do not need the embedding cache:

```bash
HF_HUB_OFFLINE=1 PYTHONPATH=. python -m pytest -q -m "not embedding and not external"
```

Local embedding integration tests need the cache. They are not skipped:

```bash
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH=/path/to/cache python -m app.model_cache
PYTHONPATH=. python -m pytest -q -m embedding
```

If the cache is missing, `python -m app.model_cache` prints `INTEGRATION PREREQUISITE UNAVAILABLE` and exits 2. Do not describe retrieval as verified when that command failed.

Regression gates:

```bash
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH=/path/to/cache PYTHONPATH=. python -m evaluations.gates
```

The GitHub Actions workflow in `.github/workflows/ci.yml` has the same split. On `main`, run [47737939299](https://github.com/sai-nithin-battu/mantis/actions/runs/47737939299) succeeded. Python 3.11 and 3.12 each ran the offline unit tests: 180 passed, 3 skipped, and 26 deselected. Those 26 carry the embedding marker, so embedding pytest was not executed. The runner printed `INTEGRATION PREREQUISITE UNAVAILABLE` and did not download weights. Regression gates ran on Python 3.11 and were skipped on Python 3.12. On 3.11 the dense-retrieval gate was non-blocking because the cache was absent. The PostgreSQL job passed 1 test and deselected the backup restore. The image build passed and the image was not published.

Development evaluations use the offline reviewer and the development data. They do not execute the held-out split. Labels are unsigned. The development set influenced the rules, so the scores are provisional.

```bash
PYTHONPATH=. python -c "from pathlib import Path; from evaluations.runtime.report import write_reports; write_reports(Path('.'), Path('docs/evaluations/final-local'), Path('/tmp/mantis-eval'))"
PYTHONPATH=. python -m evaluations.retrieval.experiment
```

On 7 December 2026, Python 3.12.3, offline rules reviewer, unsigned development labels:

- Classification: precision 10/17, recall 10/10, F1 20/27.
- Genuine evidence acceptance 10/10. False acceptance among accepted predictions 0/10. False rejection 0/10.
- Financial arithmetic against labels 5/10. Mean absolute error £50.00 on 7 comparable predictions. Coverage 7/10. The unsigned `dev-21` label disagrees with its own fields (£400 versus £650). The calculator follows the fields.
- Retrieval on 24 unsigned queries, 19 with a relevant clause: dense precision@1 1.000, recall@5 1.000, MRR@5 1.000. Five queries with no relevant clause all returned a neighbour. Cross-audit leaks 0.

These figures are provisional. They are not compared with the historical live-model numbers in `BENCHMARKS.md`. They are not a hosted-model quality score.

The MCP demonstration uses synthetic PDFs, a temporary database, the offline rules reviewer, and a stdio session against one authorised audit. A different audit id is refused.

```bash
PYTHONPATH=. python scripts/release_demo.py
```

An invoice that says `Hourly rate billed: GBP 140 / hr` and `Hours worked: 5`, beside a policy that says `The contracted hourly rate is GBP 100 / hr`, produces a verified discrepancy of £200.00 under the offline rules reviewer. A clean £100 invoice does not confirm a loss. Two incompatible contract rates stay unverified for a person to review. The same £40 gap on two invoices confirms £200.00 twice, £400.00 in total. `scripts/release_demo.py` runs these cases. It is not live model reasoning.

## Security

- Quotes must match the named page. Instruction-like text in a PDF is recorded as an alert and is not followed.
- Uploads are limited to 8 files, 8 MB each, and 16 MB together.
- Job completion requires the current lease owner and fence.
- An idempotency key is tied to the hash of the uploaded bytes.
- Checkpoint files are JSON with a checksum. Pickle checkpoints are refused.
- Logs redact configured secret values. Traces stay in memory.

The shared-secret mode is not tenant isolation, not enterprise identity, and not a GDPR compliance claim.

## Local deployment checks

`Dockerfile` builds `mantis:preview` from `python:3.11-slim` and installs `requirements.lock`. The measured image is 267,744,074 bytes. The process user is `mantis` (uid 10001). Python inside the image is 3.11.18. A named volume was writable. A root-owned bind mount is chowned, then the entrypoint drops privileges with `runuser`. The API became healthy in about 1 second under Compose and used about 148 MiB of its 1 GiB limit. The worker used about 54 MiB. Hosted inference stayed off. The published port was `127.0.0.1:8000`.

`docker compose --profile worker` ran the API and one worker on a shared volume. A synthetic invoice and policy produced a verified £200.00 discrepancy. The same idempotency key returned the same job, and different bytes returned HTTP 409. A wrong lease owner was rejected. The completed job was still there after a restart. `docker stop` exited 143, which is SIGTERM.

PostgreSQL 16 Alpine ran in Docker on loopback. Alembic, idempotency, claims, fencing, a £200.00 `Numeric` value, and `pg_dump` / `pg_restore` passed. pgvector was not enabled. `connect` still raises `PgVectorUntested`.

`infra/terraform` passed `terraform fmt -check`, `init -backend=false`, and `validate` with Terraform 1.9.8 and azurerm 3.117.1. No Azure login and no apply. The application has no blob-storage adapter, so this is not a cloud deployment.

n8n 1.76.1, on the same Compose network, submitted the synthetic invoice and policy as multipart field `files`. The run completed a verified £200.00 discrepancy, repeated the same job for the same idempotency key, recorded human review for an unmatched policy, and recorded a failed job for a corrupt PDF. The token stayed in the environment. No email was sent.

## Known limitations

- Hosted models were not called, so there is no v2 live-model quality score.
- The held-out split was not executed and the labels are not human-validated.
- SQLite does not scale horizontally. Uploaded PDFs and checkpoint files are outside the database backup.
- Dense retrieval returns the nearest chunk when nothing is relevant.
- Closed rules do not cover every genuine discrepancy a person might label.
- GitHub Actions run [47737939299](https://github.com/sai-nithin-battu/mantis/actions/runs/47737939299) on `main` passed. Offline tests were 180 passed, 3 skipped, and 26 deselected on Python 3.11 and 3.12. Embedding tests were not executed: `INTEGRATION PREREQUISITE UNAVAILABLE`. Regression gates ran on 3.11 and were skipped on 3.12. The image was built and was not published.
- n8n ran locally against the Compose API. It does not send email or call a payment system.
- Azure has no blob adapter. pgvector is not connected.
- Labels are unsigned. Human review of the development set is postponed. The held-out split was not executed.

## Still open

Human review of the development labels, including the unsigned `dev-21` disagreement, a held-out run, a published container image, object storage, and an Azure deployment that has actually been applied. The local image build and the local PostgreSQL job store are already tested. They are not a production deployment, and none of the open items is claimed as done.
