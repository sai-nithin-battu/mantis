# Mantis

Mantis is a local financial-audit desk. It reads synthetic contracts, invoices, and procurement policies, proposes discrepancies, and confirms a monetary loss only when a quote is on the named page and a Decimal calculation supports it.

This repository is an engineering prototype on `develop/v2.0`. It is not production-proven and it has no enterprise deployment.

## Business problem

Supplier invoices, contracts, and internal policies arrive as separate PDFs. A rate or a cap can differ between them. A summary from a language model can sound confident and still cite the wrong page or the wrong amount.

## Proposed solution

Parse the PDFs, retrieve the policy clauses that belong to that audit, and run a LangGraph workflow. A rules reviewer stands in when hosted inference is off. A deterministic verifier then checks citations and money. A person can record a review. That record does not mark the finding verified.

## Main capabilities

- Synchronous `POST /api/audit` and a queued `POST /api/jobs` path with a single local worker.
- PyMuPDF page text, clause-level policy retrieval, and citation checks.
- Decimal calculations for unit-rate differences, spending limits, and VAT.
- Separate findings for two invoices, including equal discrepancies.
- Human-review rows that stay separate from `finding_state`.
- A stdio MCP server that can read one authorised audit.
- JSON logs and in-memory traces. Nothing is exported to a collector in the default configuration.

## Architecture

```mermaid
flowchart LR
  pdf["PDF upload"] --> api["FastAPI"]
  api --> graph["LangGraph"]
  graph --> rules["Offline rules reviewer"]
  graph --> verify["Citation and Decimal checks"]
  graph --> store["SQLite"]
  worker["Worker"] --> store
  worker --> graph
```

The implemented path is local. Pinecone, PostgreSQL, pgvector, live Groq, and the Azure sketch are present as options or configuration and were not executed for this release.

## Supported execution modes

| Mode | What actually runs |
| --- | --- |
| Offline rules reviewer | Default. `GROQ_API_KEY` is unset. Findings come from closed rules, not from a hosted model. |
| Scripted model | Tests replace the chat model. This checks the pipeline. It is not a quality score. |
| Live Groq | Code exists for `openai/gpt-oss-120b` with fallback `openai/gpt-oss-20b`. It stays off unless `MANTIS_LIVE_INFERENCE=1` and a key are set. This release did not enable it. |

## Technology stack

Implemented and covered by the local suite: Python 3.11+, FastAPI, Pydantic v2, PyMuPDF, LangGraph, SQLAlchemy, Alembic, LlamaIndex core, FastEmbed, the MCP Python SDK, and the OpenTelemetry SDK in memory.

Evaluated locally and not selected as the default: BM25, reciprocal-rank fusion, and a small overlap rerank.

Present and untested as a running service: Pinecone, PostgreSQL, pgvector, Ollama, n8n, Docker, and Azure Terraform.

## Local installation

```bash
python -m pip install -r requirements-dev.txt
```

`requirements.txt` and `requirements-dev.txt` are direct constraints. They are not a fully resolved lock. `python -m pip check` only reports whether the installed set is consistent.

Dense retrieval needs a prepared FastEmbed cache. The model id is `BAAI/bge-small-en-v1.5`. The local measurements used the ONNX snapshot `aa8f8b060edb00e03bfdd08813a2949946c8ba55` from `Qdrant/bge-small-en-v1.5-onnx-Q`. The procedure is in `docs/DEPENDENCIES.md`. The application does not download weights when `HF_HUB_OFFLINE=1`.

## Configuration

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

## Running the application

```bash
export HF_HUB_OFFLINE=1
export FASTEMBED_CACHE_PATH=/path/to/cache
python -m app.serve
```

The desk is served on `127.0.0.1`. Health is `GET /health`.

## Running the worker

In another shell, with the same database URL and the same job directory:

```bash
python -m app.persistence.worker
```

One SQLite file supports one writer. A second worker on that file is not supported.

## Running tests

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

The GitHub Actions workflow in `.github/workflows/ci.yml` has the same split. It has not been executed on GitHub for this release.

## Running development evaluations

```bash
PYTHONPATH=. python -c "from pathlib import Path; from evaluations.runtime.report import write_reports; write_reports(Path('.'), Path('docs/evaluations/final-local'), Path('/tmp/mantis-eval'))"
PYTHONPATH=. python -m evaluations.retrieval.experiment
```

Both commands use the offline reviewer and the development data. They do not execute the held-out split. Labels are unsigned. The development set influenced the rules, so the scores are provisional.

## Running the MCP demonstration

```bash
PYTHONPATH=. python scripts/release_demo.py
```

The script uses synthetic PDFs, a temporary database, the offline rules reviewer, and a stdio MCP session against the authorised audit. A different audit id is refused.

## Security safeguards

- Quotes must match the named page. Instruction-like text in a PDF is recorded as an alert and is not followed.
- Uploads are limited to 8 files, 8 MB each, and 16 MB together.
- Job completion requires the current lease owner and fence.
- An idempotency key is tied to the hash of the uploaded bytes.
- Checkpoint files are JSON with a checksum. Pickle checkpoints are refused.
- Logs redact configured secret values. Traces stay in memory.

The shared-secret mode is not tenant isolation, not enterprise identity, and not a GDPR compliance claim.

## Example synthetic audit

An invoice that says `Hourly rate billed: GBP 140 / hr` and `Hours worked: 5`, beside a policy that says `The contracted hourly rate is GBP 100 / hr`, produces a verified discrepancy of £200.00 under the offline rules reviewer. A clean £100 invoice does not confirm a loss. Two incompatible contract rates stay unverified for a person to review. The same £40 gap on two invoices confirms £200.00 twice, £400.00 in total.

`scripts/release_demo.py` runs these cases. It is not live model reasoning.

## Measured results

On 7 December 2026, Python 3.12.3, offline rules reviewer, unsigned development labels:

- Classification: precision 10/17, recall 10/10, F1 20/27.
- Genuine evidence acceptance 10/10. False acceptance among accepted predictions 0/10. False rejection 0/10.
- Financial arithmetic against labels 5/10. Mean absolute error £50.00 on 7 comparable predictions. Coverage 7/10. The unsigned `dev-21` label disagrees with its own fields (£400 versus £650). The calculator follows the fields.
- Retrieval on 24 unsigned queries, 19 with a relevant clause: dense precision@1 1.000, recall@5 1.000, MRR@5 1.000. Five queries with no relevant clause all returned a neighbour. Cross-audit leaks 0.

These figures are provisional. They are not compared with the historical live-model numbers in `BENCHMARKS.md`.

## Deployment configuration

`Dockerfile` and `docker-compose.yml` describe a non-root image, a loopback published port, a shared `/data` volume for the API and the worker, and offline embeddings. The image was not built here. Docker was not available.

`infra/terraform` is an Azure sketch with every feature flag defaulting to false. It was not validated or applied. The application has no blob-storage adapter, and PostgreSQL was not executed, so the sketch is not a working deployment.

## Known limitations

- Hosted models were not called, so there is no v2 live-model quality score.
- The held-out split was not executed and the labels are not human-validated.
- SQLite does not scale horizontally. Uploaded PDFs and checkpoint files are outside the database backup.
- Dense retrieval returns the nearest chunk when nothing is relevant.
- Closed rules do not cover every genuine discrepancy a person might label.
- GitHub Actions, the container image, n8n, and Terraform were not executed.

## Future work

A reviewed held-out run, a built container, a tested PostgreSQL and object-storage path, and a human decision on the `dev-21` label. None of that is claimed as done.
