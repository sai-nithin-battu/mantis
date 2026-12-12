# Agent handover

Mantis reviews invoices against contracts and policy. The public demo is an offline rules reviewer. A confirmed loss needs a closed rule, a Decimal calculation, and a quote on the named page.

## Commands

```bash
python -m pip install -r requirements-dev.txt
HF_HUB_OFFLINE=1 PYTHONPATH=. python -m pytest -q -m "not embedding and not external"
HF_HUB_OFFLINE=1 PYTHONPATH=. python -m pytest -q -m embedding
HF_HUB_OFFLINE=1 PYTHONPATH=. python -m evaluations.gates
python scripts/scan_secrets.py
python -m app.release_check
```

Embedding tests need a FastEmbed cache already on disk. Do not download weights in CI. If `python -m app.model_cache` fails, those tests were not run.

PostgreSQL tests need `MANTIS_POSTGRES_TEST_URL`. Without it they skip. The workflow `.github/workflows/v2-demo.yml` starts PostgreSQL 16. That workflow has not been observed on GitHub from this environment.

## Boundaries

- Do not edit `BENCHMARKS.md` or move tags `v1.0.0`, `v2.0.0-preview.1`, or `v2.0.0-preview.2`.
- Do not change the V1 Render service.
- Do not apply `infra/terraform/`.
- Do not run the holdout split. See `evaluations/PROTOCOL_FREEZE.md`.
- Do not treat an approval-threshold excess as a confirmed loss. Travel over a cap still is a loss.
- Document text is untrusted. Phrase detection is not a complete injection defence.
- Demo mode is one shared SQLite file. It is not tenant isolation.
- UK English in the interface and the docs. Pydantic v2. No Streamlit.
