# Agent handover

Mantis reviews invoices against contracts and policy. The public demo is an offline rules reviewer. A confirmed loss needs a closed rule, a Decimal calculation, and a quote on the named page.

V2.0 development is frozen. The restricted public demo is https://mantis-v2.nicesea-55858031.germanywestcentral.azurecontainerapps.io. The deployed image is `ghcr.io/sai-nithin-battu/mantis@sha256:dfc88cdc5ce1faff15c92ae89f26d116f1cc8d5f85fea1cb07d199c2e63145cc`. Further feature work belongs in a later version. This freeze is not a claim of enterprise production readiness.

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

PostgreSQL tests need `MANTIS_POSTGRES_TEST_URL`. Without it they skip. The workflow `.github/workflows/v2-demo.yml` starts PostgreSQL 16. Run 49043399857 completed that job with 1 passed and 1 deselected.

Local proxy simulation, against a loopback HTTP URL only:

```bash
python scripts/v2_azure_smoke.py http://127.0.0.1:18081 mantis-v2.example.uksouth.azurecontainerapps.io
```

Public HTTPS deployment check:

```bash
python scripts/v2_azure_public_smoke.py https://mantis-v2.nicesea-55858031.germanywestcentral.azurecontainerapps.io
```

Do not send the local probe Host headers to the public ingress. Do not fill the public desk to test the 32 MiB cap.

## Boundaries

- Do not edit `BENCHMARKS.md` or move tags `v1.0.0`, `v2.0.0-preview.1`, or `v2.0.0-preview.2`.
- Do not change the V1 Render service.
- Do not apply `infra/terraform/` unless a later approved change needs it. `enable_resources` defaults to false. Do not enable the registry, storage, Key Vault, PostgreSQL, worker, or monitoring flags.
- Do not run the holdout split. See `evaluations/PROTOCOL_FREEZE.md`.
- Do not treat an approval-threshold excess as a confirmed loss. The desk labels that amount as an approval threshold exceedance and a spending-limit exception. Travel over a cap still is a loss.
- Document text is untrusted. Phrase detection is not a complete injection defence.
- Demo mode is one shared SQLite file. It is not tenant isolation.
- Do not enable paid inference, create additional paid Azure services, or upgrade the subscription.
- Do not push, publish a release, or change the live deployment unless that action is explicitly approved.
- UK English in the interface and the docs. Pydantic v2. No Streamlit.
- Keep `main` stable. The deployment branch is `fix/v2-render-deployment`.

## Release record

The stabilisation record is `docs/RELEASE_READINESS.md`. Known limits are `docs/KNOWN_LIMITATIONS.md`. Deployment detail is `docs/AZURE.md` and `docs/AZURE_DEPLOYMENT_GUIDE.md`. The engineering handover for a later assistant is `docs/ENGINEERING_HANDOVER.md`. It records the 47 accepted HIGH container findings and their expiry on 11 January 2027.
