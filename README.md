# Mantis

Mantis is an enterprise desk that audits a contract, an invoice, and the policy that should govern both. It extracts the commercial terms, asks a model to find the mismatches, and then checks every citation against the source page in ordinary Python before a finding is marked verified.

## Problem statement

Finance teams receive agreements, supplier invoices, and internal policies as separate PDFs. A rate, a payment term, or a fee can drift between them, and a model that only summarises the pack can invent a quote. Mantis keeps the organisation's evidence in the loop: a discrepancy is verified only when its quote is actually on the named page.

## Mantis v2 hybrid architecture

```
PDF bytes
    |
    v
PyMuPDF full pages
    |
    +-- security scan (app/security.py)
    |       instruction overrides become security_alerts
    |       page text is wrapped as <untrusted_vendor_document>
    |
    +-- policy pages only
    |       FastEmbed BAAI/bge-small-en-v1.5
    |       LlamaIndex -> Pinecone (in-memory index when no API key)
    |
    v
LangGraph
    extractor (Groq GPT-OSS, commercial pages kept whole)
        |
        v
    auditor (retrieved policy clauses added to the prompt)
        |
        v
    deterministic verifier (every quote must be on the named page)
        |
        v
    risk score, verified citations, SQLite audit record
```

Contracts and invoices are never split, so a pricing table stays on one page. Policy files are the only documents that are chunked and retrieved. The auditor sees those clauses beside the invoice and the contract. The verifier then ignores the model's word and checks each quote against the parsed page.

The primary Groq model is `openai/gpt-oss-120b`. If that model cannot be reached, the client retries on `openai/gpt-oss-20b`. Set `GROQ_MODEL` to choose a different primary model. When `GROQ_API_KEY` is unset, the same graph runs a rules-based review and still verifies citations. The auditor asks for structured discrepancies and, if that fails, parses JSON instead. Without `PINECONE_API_KEY`, retrieval uses an in-memory index.

The production layout is in [`infra/terraform/`](infra/terraform/): an encrypted S3 bucket with 7-day expiry, ECS Fargate, CloudWatch logs kept for 14 days, and separate roles for image pull and bucket access. Measured quality, injection resistance, and batch latency are in [`BENCHMARKS.md`](BENCHMARKS.md).

```bash
python benchmarks/generate_dataset.py
python benchmarks/run_eval.py --mock
python benchmarks/run_security.py --mock
python benchmarks/run_scale.py
```

Drop `--mock` on the eval or security script to score a live model. `run_scale.py` stays local: it parses 10, 50, and 100 synthetic PDFs, embeds the policy pages, and runs the graph with a stand-in model.

## Tech stack

| Layer | Choice |
| --- | --- |
| API | FastAPI |
| Agents | LangGraph |
| Contracts | Pydantic v2 |
| Observability | SQLite (`/api/metrics`: volume, latency, risk, verification rate) |
| Documents | PyMuPDF |
| Retrieval | LlamaIndex, FastEmbed, Pinecone |
| Models | langchain-groq, ChatGroq |
| Container | Docker |
| Production | Terraform, ECS Fargate, S3, CloudWatch |
| CI | GitHub Actions |

## Quick start

### Local

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/generate_samples.py
python -m app.serve
```

Open `http://127.0.0.1:8000`. The launcher binds to `127.0.0.1` unless `MANTIS_BIND` is set. Local mode refuses any other bind. Optional: export `GROQ_API_KEY`, or put it in a `.env` file that is not committed.

`uvicorn app.main:app --host 0.0.0.0` does not run the launcher. The application cannot see or correct that bind. In local mode an unknown `Host` is still refused, and that check is not a substitute for the launcher.

### Docker

Docker is not available in this workspace, so the image has not been built or run here. The command below is the supported shape for a later deployment check.

The image runs as a non-root user and starts `python -m app.serve`. The default bind is `127.0.0.1` inside the container, which ordinary port publishing cannot reach. That is intentional for unauthenticated local mode: do not set `MANTIS_BIND=0.0.0.0` while exposure is local. The launcher exits.

For local use of an authenticated container, publish only the host loopback and listen on all container interfaces so Docker can forward the port:

```bash
docker run --rm -p 127.0.0.1:8000:8000 \
  -e MANTIS_EXPOSURE=network \
  -e MANTIS_API_TOKEN \
  -e MANTIS_BIND=0.0.0.0 \
  mantis
```

Generate the token with `secrets.token_urlsafe(32)` and pass it through the environment. Do not put it in the image or the command history if you can avoid it. A public publish (`-p 8000:8000`) needs HTTPS in front as well. A reverse proxy must forward `Authorization`, must not log it, and must be listed in `MANTIS_TRUSTED_PROXIES` before `X-Forwarded-Proto` or `X-Forwarded-Host` is believed. See `docs/ENDPOINT_SECURITY.md`.

Omit `GROQ_API_KEY` to use the rules-based review.

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Liveness. Returns status, service, and exposure. No audit data. |
| `GET` | `/` | Audit desk. |
| `POST` | `/api/audit` | Audit one or more uploaded PDFs. Returns `201` and an `AuditResponse`. |
| `POST` | `/api/audit/sample` | Audit the three PDFs in `sample_docs/`. |
| `GET` | `/api/audits` | Recent audits, newest first. |
| `GET` | `/api/metrics` | Total audits, average latency, average risk, average citation verification rate. |

## Tests

```bash
PYTHONPATH=. python -m pytest -v
```

The sample-audit test mocks the Groq client, so CI does not need an API key. In network mode every `/api/` route needs `Authorization: Bearer`. See `docs/ENDPOINT_SECURITY.md`.
