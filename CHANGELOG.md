# Changelog

All notable changes to Mantis are recorded here. The format follows Keep a Changelog, and versions follow semantic versions once they are tagged.

Dates are in UTC.

## Unreleased

Changes on `develop/v2.0` after the v1.0.0 tag. Phase A is `5b98aae` and Phase B is `44941e5`. Phase C uses `feat: calculate monetary impact with Decimal`. Nothing has been pushed.

- Added `.cursor/rules/mantis-v2-constraints.mdc` with the £0, history, and approval constraints.
- Added `docs/ZERO_COST_POLICY.md`.
- Added `docs/UPGRADE_TRACKER.md`.
- Recorded hybrid retrieval, security scanning, benchmarks, and Terraform as v1.0.0 baseline capabilities to assess, not as new v2.0 work.
- Added the readiness assessment: `docs/PRODUCTION_READINESS.md`, `docs/SKILL_GAP_ANALYSIS.md`, and `docs/TECHNOLOGY_DECISIONS.md`.
- Added the architecture design: `docs/ARCHITECTURE.md`, `docs/DATA_FLOW.md`, `docs/THREAT_MODEL.md`, `docs/ARCHITECTURAL_DECISIONS.md`, and `docs/IMPLEMENTATION_PLAN.md`.
- Phase A, local commit `5b98aae`: request-scoped policy retrieval. Audits cannot read each other's indexes. This is not user or tenant isolation, and the Pinecone checks are mocked. New ids use 128 bits. Historical 12-hex ids still load. One API process is enforced with a file lock.
- Phase B, local commit `44941e5`: a finding is validated only when its quote is on the named page and a closed rule binds each value to the correct financial field. Reversed roles, conflicting citations, exceptions, and copied quotations stay unconfirmed. The rule-checked risk score counts only validated findings and is not a guarantee of complete audit correctness. Stored v1 rows keep their scores.
- Phase C: confirmed losses come from `Decimal` calculations. A unit-rate overcharge and a spending limit can be confirmed discrepancies. A VAT result and a zero difference are calculations, not losses. The same loss is counted once. A second invoice is counted separately. Overlapping rules on the same page withhold the total. The model's figure stays a reported amount.

## v1.0.0 — 28 November 2026

Tagged locally at `d22cd4cc3071baac235c48611629ee747faa997a`. `main` stays on this commit. The tag has not been pushed.

This version already includes the audit desk, hybrid policy retrieval, the prompt-injection scanner, the benchmark files, and the AWS Terraform files. Those Terraform files have not been applied.

Historical CI evidence, not a local re-run: GitHub Actions run 46203682953 reported `25 passed in 4.77s` on Python 3.11.18.

Historical benchmark report in `BENCHMARKS.md`, not a new measurement: verified precision 80.0%, recall 100.0%, F1 88.9%, false-positive rate 33.3%, hallucinated citation rate 0.0%. Injection resistance was reported at 100% on three adversarial packs. Scale figures for 10, 50, and 100 documents are in that file.
