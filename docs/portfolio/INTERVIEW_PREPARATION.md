# Interview preparation

For each topic: what this repository can show on a laptop, and what is only design or untested.

## Architecture

Local: FastAPI, LangGraph, two SQLite files (desk history and jobs), a worker process, and an in-process index. Theoretical: more than one API instance behind a load balancer. SQLite has one writer, so that layout was not built.

## RAG

Local: clause chunks, FastEmbed cosine in a per-audit LlamaIndex memory index, BM25, and reciprocal-rank fusion. The measured default is dense. Untested: Pinecone against a live index, and pgvector. The adapter raises `PgVectorUntested`.

## LangGraph

Local: nodes `extractor`, `auditor`, `verifier`, `insufficient`, `review`, `terminal`, `complete`. Conditional edges are functions in `app/graph.py`. The desk graph is compiled without a checkpointer. A separate saver is used in resume tests.

## MCP

Local: stdio, four read tools, one authorised audit id, fixture or repository source. Untested: a network MCP transport. There is no list-all tool.

## FastAPI

Local: `/health`, `/api/audit`, `/api/jobs`, dependency-free route functions, and status codes 201, 202, 200, 400, 409, 413, 429. The supported launcher binds loopback in local mode. Raw `uvicorn` is not wrapped by that check.

## SQLAlchemy

Local: job, audit, document, finding, evidence, calculation, event, and review tables. Money is `Numeric`. PostgreSQL 16 passed those job-store checks on loopback, including `pg_dump`. The default suite still skips them when `MANTIS_POSTGRES_TEST_URL` is unset. pgvector was not connected.

## Database transactions

Local: `complete` writes the audit and the job state in one session. A failed worker does not leave a completed job. Show `tests/test_persistence.py`.

## Persistent jobs

Local: enqueue, claim, heartbeat, complete, fail. At-least-once. No cancellation API. Uploads are deleted after a terminal state. The rows remain.

## Idempotency

Local: the key stores a SHA-256 of sorted filename and bytes. The same bytes return the same job. Different bytes return 409. Show the release demo.

## Lease fencing

Local: `fence` increments on claim. `complete` requires owner, fence, and an unexpired lease. An old worker cannot overwrite a newer lease. This is not exactly-once.

## Financial verification

Local: `app/money.py`. Half-up to pence. Confirmed impact only for a positive discrepancy. Overlapping rule types on one page withhold the audit total. `dev-21` shows a label and a calculator that disagree. Do not claim the calculator was changed to match the label.

## Evaluation metrics

Local: precision, recall, and F1 with explicit denominators. Precision is undefined at 0/0 in the v2 scorer. The development report is provisional. The held-out split was not run. `BENCHMARKS.md` is a different historical measurement.

## Prompt injection

Local: `app/security.py` records phrases such as "ignore previous instructions" and wraps page text as untrusted. The demo still confirms the £200.00 rate gap. This is pattern detection, not a proof against every injection.

## Model routing

Local: `app/gateway.py` defaults to offline. Live Groq needs the switch, a key, and an allowlisted model name. Retries share a call budget. Auth and quota are not retried. The live path was not used for the scores. Ollama is refused and no model was pulled.

## OpenTelemetry

Local: in-memory exporter, cap 200 spans, attributes limited to ids, stage, provider, and mode. Untested: an OTLP collector. Langfuse was not deployed.

## Docker

Local: image built, uid 10001, Python 3.11.18, 267,744,074 bytes, health check passed, loopback publish. I can show the Compose job. I cannot show a registry publish.

## CI/CD

Configuration: unit tests and embedding tests are separate. GitHub Actions run 47736442583 passed the offline suite. The embedding tests were not executed because the runner had no cache. That line is `INTEGRATION PREREQUISITE UNAVAILABLE`, not a retrieval pass. The historical v1 run is a different commit.

## Terraform

Local: `terraform validate` passed with Terraform 1.9.8 and azurerm 3.117.1. No credentials and no apply. State must not be committed. Validation is not a deployment.

## Azure architecture

The sketch names a resource group, identity, registry, storage account, Key Vault, and optional Container Apps and PostgreSQL. The application does not speak to Blob Storage, and the worker resource does not by itself prove a shared database. Call it a sketch.

## Engineering trade-offs

Deterministic checks reduce false confirmed losses and also miss issues outside the rules. A local embedding model avoids a hosted vector bill and cannot serve as a multi-node index. A shared API token is simple and is not per-user authorisation.

## Failure scenarios

- Missing embedding cache: dense tests are not run. Say so.
- Worker crash after claim: the lease expires and another claim can retry. A duplicate side effect is possible.
- Backup of SQLite only: PDFs and checkpoints are still missing.
- Conflicting evidence: the finding stays unverified. A review row does not verify it.
