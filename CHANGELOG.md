# Changelog

All notable changes to Mantis are recorded here. The format follows Keep a Changelog, and versions follow semantic versions once they are tagged.

Dates are in UTC.

## Unreleased

Changes on `develop/v2.0` after the v1.0.0 tag. Phase A is `5b98aae` and Phase B is `44941e5`. Phase C is `94f92ab`. The evaluation quote check is `d283e63`. Phase D is `6831aec`. Phase E is `9a2c791`. The v2 evaluation design uses `docs: define layered AI evaluation architecture`. The synthetic dataset is an unsigned draft. Nothing has been pushed.

- Added `.cursor/rules/mantis-v2-constraints.mdc` with the £0, history, and approval constraints.
- Added `docs/ZERO_COST_POLICY.md`.
- Added `docs/UPGRADE_TRACKER.md`.
- Recorded hybrid retrieval, security scanning, benchmarks, and Terraform as v1.0.0 baseline capabilities to assess, not as new v2.0 work.
- Added the readiness assessment: `docs/PRODUCTION_READINESS.md`, `docs/SKILL_GAP_ANALYSIS.md`, and `docs/TECHNOLOGY_DECISIONS.md`.
- Added the architecture design: `docs/ARCHITECTURE.md`, `docs/DATA_FLOW.md`, `docs/THREAT_MODEL.md`, `docs/ARCHITECTURAL_DECISIONS.md`, and `docs/IMPLEMENTATION_PLAN.md`.
- Phase A, local commit `5b98aae`: request-scoped policy retrieval. Audits cannot read each other's indexes. This is not user or tenant isolation, and the Pinecone checks are mocked. New ids use 128 bits. Historical 12-hex ids still load. One API process is enforced with a file lock.
- Phase B, local commit `44941e5`: a finding is validated only when its quote is on the named page and a closed rule binds each value to the correct financial field. Reversed roles, conflicting citations, exceptions, and copied quotations stay unconfirmed. The rule-checked risk score counts only validated findings and is not a guarantee of complete audit correctness. Stored v1 rows keep their scores.
- Phase C, local commit `94f92ab`: confirmed losses come from `Decimal` calculations. A unit-rate overcharge and a spending limit can be confirmed discrepancies. A VAT result and a zero difference are calculations, not losses. The same loss is counted once. A second invoice is counted separately. Overlapping rules on the same page withhold the total. The model's figure stays a reported amount.
- Evaluation design: layered metrics, a 48-case dev and held-out spec, pytest plus a custom scorer, and no new framework. `BENCHMARKS.md` is unchanged.
- Synthetic dataset `v2-eval-0`: 24 development cases and 24 held-out cases. Labels are AI-generated and pending human review. Discrepancy, evidence, closed-rule support, calculation, confirmed amount, human review, and rejection are separate fields. The held-out split is not an external benchmark. The commit is not human approval of the labels.
- Phase E, local commit `9a2c791`: stderr is JSON. Each audit carries a server request id and an audit id. Stage durations, provider failures, fallbacks, and cleanup are events. Token counts are recorded only when the provider sends them. v2 percentiles exclude v1 rows. The citation rate is not model accuracy. No log file and no external collector.
- Phase D, local commit `6831aec`: local mode stays open. `python -m app.serve` refuses a public bind in that mode. Network mode refuses to start without a shared secret from `secrets.token_urlsafe(32)`, including placeholders. Audit, history, and monitoring routes require `Authorization: Bearer`. The desk asks for that secret in the tab and does not embed it. Cross-origin API calls are refused. Forwarding headers are ignored unless the peer is trusted. Oversized and non-PDF uploads stop before the pipeline. In-memory rate and audit budgets cover one process only. `review_confirmed` still has no action, because the shared secret is not a reviewer. Docker was not built here.

## v1.0.0 — 28 November 2026

Tagged locally at `d22cd4cc3071baac235c48611629ee747faa997a`. `main` stays on this commit. The tag has not been pushed.

This version already includes the audit desk, hybrid policy retrieval, the prompt-injection scanner, the benchmark files, and the AWS Terraform files. Those Terraform files have not been applied.

Historical CI evidence, not a local re-run: GitHub Actions run 46203682953 reported `25 passed in 4.77s` on Python 3.11.18.

Historical benchmark report in `BENCHMARKS.md`, not a new measurement: verified precision 80.0%, recall 100.0%, F1 88.9%, false-positive rate 33.3%, hallucinated citation rate 0.0%. Injection resistance was reported at 100% on three adversarial packs. Scale figures for 10, 50, and 100 documents are in that file.
