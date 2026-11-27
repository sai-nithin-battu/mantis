# Mantis

Enterprise multi-agent financial auditing. Phase 1 provides the shared contracts, PDF page extraction, and the audit store.

## Phase 1

- `app/schemas.py` — Pydantic v2 models for citations, discrepancies, and audit results.
- `app/parser.py` — PyMuPDF page extraction (`extract_pages_from_pdf`).
- `app/database.py` — SQLite store (`mantis_audits.db`) with save, fetch, list, and monitoring metrics.

`GROQ_API_KEY` is never hard-coded. Later phases load it from the environment.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -c "from app.parser import extract_pages_from_pdf; from app.database import init_db; init_db()"
```

Requires Python 3.11+.
