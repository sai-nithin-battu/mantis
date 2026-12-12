# Mantis

This branch, `release/v1.0-render`, is the maintained public demo for https://mantis-laoq.onrender.com/. The benchmarked release is tag `v1.0.0` at commit `d22cd4c`. That tag is not this branch. `BENCHMARKS.md` matches `v1.0.0`. The engineering preview is `v2.0.0-preview.2` on `main`. Its metrics are not the figures in `BENCHMARKS.md`.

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
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. Optional: export `GROQ_API_KEY`, or put it in a `.env` file that is not committed.

### Docker

```bash
docker build -t mantis .
docker run --rm -p 8000:8000 -e GROQ_API_KEY mantis
```

The image runs as a non-root user and listens on port 8000. Omit `GROQ_API_KEY` to use the rules-based review.

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Liveness. Returns `{"status": "ok", "service": "mantis"}`. |
| `GET` | `/` | Audit desk. |
| `POST` | `/api/audit` | Audit one or more uploaded PDFs. Returns `201` and an `AuditResponse`. |
| `POST` | `/api/audit/sample` | Audit the three PDFs in `sample_docs/`. |
| `GET` | `/api/audits` | Recent audits, newest first. |
| `GET` | `/api/metrics` | Total audits, average latency, average risk, average citation verification rate. |

## Tests

```bash
PYTHONPATH=. python -m pytest -v
```

The sample-audit test mocks the Groq client, so CI does not need an API key.
