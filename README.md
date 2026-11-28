# Mantis

Enterprise multi-agent financial auditing.

## Phase 1

- `app/schemas.py` — Pydantic v2 models for citations, discrepancies, and audit results.
- `app/parser.py` — PyMuPDF page extraction (`extract_pages_from_pdf`).
- `app/database.py` — SQLite store (`mantis_audits.db`) with save, fetch, list, and monitoring metrics.

## Phase 2

- `app/graph.py` — LangGraph pipeline: extractor, auditor, verifier.
- The extractor and the auditor use `ChatGroq` with `openai/gpt-oss-120b`, falling back to `openai/gpt-oss-20b`. Set `GROQ_MODEL` to override the primary model.
- The auditor requests structured discrepancies. If that fails, it parses JSON instead.
- The verifier checks each citation against the source page in Python and scores risk (high 40, medium 15, low 5, capped at 100).

`GROQ_API_KEY` is loaded from the environment or a local `.env` file. It is never hard-coded.

```python
from app.graph import run_audit_pipeline

run = run_audit_pipeline(pages)
async for event in run:
    print(event["step"], event["message"])
final_state = run.state
```

## Phase 3

- `scripts/generate_samples.py` writes three PDFs into `sample_docs/`.
- `app/main.py` serves the audit desk and the API.
- `app/static/index.html` is the dark-mode desk: drag-and-drop upload, one-click sample audit, findings, and monitoring.

When `GROQ_API_KEY` is set, the extractor and the auditor call Groq. When it is not set, the same graph uses a rules-based review and still checks every citation against the page. The desk labels that mode.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/generate_samples.py
uvicorn app.main:app --host 127.0.0.1 --port 8741
```

Open the audit desk at `http://127.0.0.1:8741`. Optional: put `GROQ_API_KEY` in the environment or a `.env` file.

Requires Python 3.11+.
