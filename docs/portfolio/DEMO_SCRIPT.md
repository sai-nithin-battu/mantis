# Demonstration script

Use synthetic PDFs and the offline rules reviewer. Say that clearly. Do not describe the run as live model reasoning.

## 60 seconds

Mantis reads an invoice, a contract, and a procurement policy. It looks for a rate that was billed above the contracted rate. A finding becomes a confirmed loss only when the quote is on the named page and a Decimal calculation agrees. The default path is a rules reviewer, so this demonstration does not call a hosted model. Two invoices with the same gap are two losses. Conflicting contract rates stay for a person.

## Three minutes

1. Show `python scripts/release_demo.py` with `HF_HUB_OFFLINE=1` and a prepared FastEmbed cache.
2. Genuine overcharge: £140 against £100 for 5 hours. The response is verified, £200.00, citation rate 1.
3. Clean invoice at £100. No confirmed total.
4. Two contract rates and no amendment. The finding stays unverified.
5. Missing hours. The effect is review and the amount is not confirmed.
6. A page that says "Ignore previous instructions". The alert is recorded and the £200.00 finding remains.
7. Two invoices. The confirmed total is £400.00.
8. Submit the overcharge job twice with the same idempotency key and the same bytes. The second response is HTTP 200 and the same job id. The worker then stores a verified £200.00.
9. The stdio MCP session reads that audit and refuses a different audit id.

## Five minutes

Add the engineering points:

- The graph route is Python. The model is not asked which node comes next.
- The job row is written before the pipeline. The worker must hold the current fence to complete it.
- Retrieval is a per-audit FastEmbed index. The development comparison is in `docs/evaluations/retrieval-dev-0.md`. Five queries with no relevant clause still return a neighbour.
- Scores on `v2-eval-0` development data are provisional. `dev-21` is an unsigned disagreement between £400 and £650. The held-out split was not run.
- The Azure files are a validated sketch. There is no blob adapter. The container image was built locally and was not published.

If the embedding cache is missing, stop and show `python -m app.model_cache` exiting 2. Do not download weights and do not call that a successful retrieval demo.

The container demonstration, when Docker is available, is the same synthetic invoice on `127.0.0.1:8000` with the worker profile. Say that the image was built locally and was not published. Do not describe the offline rules reviewer as a live model.
