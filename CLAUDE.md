# Claude handover

Follow `AGENTS.md`. The same rules apply here.

The supported demo is offline, lexical, and `MANTIS_EXPOSURE=demo`. Live Groq is a separate switch and is not the public demo. Historical V1 numbers stay in `BENCHMARKS.md`.

The restricted public demo is https://mantis-v2.nicesea-55858031.germanywestcentral.azurecontainerapps.io, image `ghcr.io/sai-nithin-battu/mantis@sha256:dfc88cdc5ce1faff15c92ae89f26d116f1cc8d5f85fea1cb07d199c2e63145cc`. V2.0 development is frozen. Do not add features on this release. Do not claim enterprise production readiness.

Prompt-injection checks report detection and containment separately. A document that avoids the phrase list can still be contained: the wrapper stays closed, the document cannot call a tool, and a confirmed amount still has to match a closed rule. That is not a claim that injection is solved.

Do not score `evaluations/datasets/v2-eval-0/hold` and do not mark labels human-validated. The worksheet is `evaluations/datasets/v2-eval-0/REVIEW_WORKSHEET.md`.

An approval-threshold excess is information, not a confirmed financial loss. The desk must keep labelling £7,900 as an approval threshold exceedance and a spending-limit exception. It must not label that amount as calculated VAT.

Use `scripts/v2_azure_smoke.py` only for the local proxy simulation. Use `scripts/v2_azure_public_smoke.py` for the public HTTPS deployment. Preserve the hostname checks.

Read `docs/ENGINEERING_HANDOVER.md` before changing this repository. That handover records the 47 accepted HIGH container findings and their expiry on 11 January 2027.
