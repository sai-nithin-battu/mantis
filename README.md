# Mantis

Mantis is an enterprise desk that audits a contract, an invoice, and the policy that should govern both. It extracts the commercial terms, asks a model to find the mismatches, and then checks every citation against the source page in ordinary Python before a finding is marked verified.

## Problem statement

Finance teams receive agreements, supplier invoices, and internal policies as separate PDFs. A rate, a payment term, or a fee can drift between them, and a model that only summarises the pack can invent a quote. Mantis keeps the organisation's evidence in the loop: a discrepancy is verified only when its quote is actually on the named page.

## Multi-agent architecture

```
PDF pages (PyMuPDF)
        |
        v
+------------------+     facts      +------------------+    findings    +---------------------------+
| Extractor        | -------------> | Auditor          | -------------> | Deterministic verifier    |
| Groq GPT-OSS     |                | Groq GPT-OSS     |                | Python, no model          |
+------------------+                +------------------+                +---------------------------+
                                                                              |
                                                                              v
                                                                   verified citations
                                                                   risk score 0-100
                                                                   SQLite audit record
```

The primary Groq model is `openai/gpt-oss-120b`. If that model cannot be reached, the client retries on `openai/gpt-oss-20b`. Set `GROQ_MODEL` to choose a different primary model. When `GROQ_API_KEY` is unset, the same graph runs a rules-based review and still verifies citations. The auditor asks for structured discrepancies and, if that fails, parses JSON instead.

Contracts and invoices stay whole pages so pricing tables are not split. Procurement policy pages are embedded locally with FastEmbed (`BAAI/bge-small-en-v1.5`) and stored in Pinecone. The auditor retrieves the closest clauses and the verifier still checks every quote against the source page. Without `PINECONE_API_KEY`, retrieval uses an in-memory index.

Vendor text is scanned for instruction overrides and wrapped as untrusted data before it reaches the model. A match is returned on the audit as `security_alerts`. The labelled packs under `benchmarks/` compare a raw auditor with the verified pipeline, including a mock mode for CI:

```bash
python benchmarks/generate_dataset.py
python benchmarks/run_eval.py --mock
python benchmarks/run_security.py --mock
```

## Tech stack

| Layer | Choice |
| --- | --- |
| API | FastAPI |
| Agents | LangGraph |
| Contracts | Pydantic v2 |
| Observability | SQLite (`/api/metrics`: volume, latency, risk, verification rate) |
| Documents | PyMuPDF |
| Models | langchain-groq, ChatGroq |
| Container | Docker |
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
pytest -v
```

The sample-audit test mocks the Groq client, so CI does not need an API key.
