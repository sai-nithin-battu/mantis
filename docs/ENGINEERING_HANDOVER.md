# Engineering handover

This note is for later work with Claude Code or another coding assistant. Follow `AGENTS.md` and `CLAUDE.md`.

## Accepted HIGH container findings

**47 HIGH container findings are accepted only for the restricted Mantis V2 public demo. Each approval expires on 11 January 2027.**

These findings remain present in the deployed image. The acceptance is time-limited residual risk, not a statement that the image has no known HIGH findings. After 11 January 2027 the acceptance expires, and publication or continued operation must not treat these findings as approved unless a later review records a new decision.

The accepted pairs are exactly those in `security/residual-risk-approval.json`. Each row expires on 2027-01-11. New findings, CRITICAL findings, fixable HIGH findings, and secret findings remain blocked.

| CVE | Package | Expires |
| --- | --- | --- |
| CVE-2026-76642 | bsdutils | 11 January 2027 |
| CVE-2026-78408 | bsdutils | 11 January 2027 |
| CVE-2026-78409 | bsdutils | 11 January 2027 |
| CVE-2026-78410 | bsdutils | 11 January 2027 |
| CVE-2026-54369 | libacl1 | 11 January 2027 |
| CVE-2026-76642 | libblkid1 | 11 January 2027 |
| CVE-2026-78408 | libblkid1 | 11 January 2027 |
| CVE-2026-78409 | libblkid1 | 11 January 2027 |
| CVE-2026-78410 | libblkid1 | 11 January 2027 |
| CVE-2026-76642 | liblastlog2-2 | 11 January 2027 |
| CVE-2026-78408 | liblastlog2-2 | 11 January 2027 |
| CVE-2026-78409 | liblastlog2-2 | 11 January 2027 |
| CVE-2026-78410 | liblastlog2-2 | 11 January 2027 |
| CVE-2026-76642 | libmount1 | 11 January 2027 |
| CVE-2026-78408 | libmount1 | 11 January 2027 |
| CVE-2026-78409 | libmount1 | 11 January 2027 |
| CVE-2026-78410 | libmount1 | 11 January 2027 |
| CVE-2025-69720 | libncursesw6 | 11 January 2027 |
| CVE-2026-76642 | libsmartcols1 | 11 January 2027 |
| CVE-2026-78408 | libsmartcols1 | 11 January 2027 |
| CVE-2026-78409 | libsmartcols1 | 11 January 2027 |
| CVE-2026-78410 | libsmartcols1 | 11 January 2027 |
| CVE-2026-119373 | libsqlite3-0 | 11 January 2027 |
| CVE-2026-119374 | libsqlite3-0 | 11 January 2027 |
| CVE-2026-119379 | libsqlite3-0 | 11 January 2027 |
| CVE-2026-16742 | libsystemd0 | 11 January 2027 |
| CVE-2025-69720 | libtinfo6 | 11 January 2027 |
| CVE-2026-16742 | libudev1 | 11 January 2027 |
| CVE-2026-76642 | libuuid1 | 11 January 2027 |
| CVE-2026-78408 | libuuid1 | 11 January 2027 |
| CVE-2026-78409 | libuuid1 | 11 January 2027 |
| CVE-2026-78410 | libuuid1 | 11 January 2027 |
| CVE-2026-76642 | login | 11 January 2027 |
| CVE-2026-78408 | login | 11 January 2027 |
| CVE-2026-78409 | login | 11 January 2027 |
| CVE-2026-78410 | login | 11 January 2027 |
| CVE-2026-76642 | mount | 11 January 2027 |
| CVE-2026-78408 | mount | 11 January 2027 |
| CVE-2026-78409 | mount | 11 January 2027 |
| CVE-2026-78410 | mount | 11 January 2027 |
| CVE-2025-69720 | ncurses-base | 11 January 2027 |
| CVE-2025-69720 | ncurses-bin | 11 January 2027 |
| CVE-2026-9538 | perl-base | 11 January 2027 |
| CVE-2026-76642 | util-linux | 11 January 2027 |
| CVE-2026-78408 | util-linux | 11 January 2027 |
| CVE-2026-78409 | util-linux | 11 January 2027 |
| CVE-2026-78410 | util-linux | 11 January 2027 |

Maintenance obligation: review these 47 HIGH findings before 11 January 2027, and sooner if Debian publishes a fix. Detail is in `docs/CONTAINER_HARDENING.md`.

## Current release

Mantis V2.0 is frozen as a restricted public demo. It is not an enterprise production service.

- Branch: `fix/v2-render-deployment`
- Public URL: https://mantis-v2.nicesea-55858031.germanywestcentral.azurecontainerapps.io
- Image: `ghcr.io/sai-nithin-battu/mantis@sha256:dfc88cdc5ce1faff15c92ae89f26d116f1cc8d5f85fea1cb07d199c2e63145cc`
- Source commit of that image: `0cb7d64dc4374989f58be52b08295c1a2b631e07`
- Profile: `MANTIS_EXPOSURE=demo`, lexical retrieval, `MANTIS_LIVE_INFERENCE=0`, `HF_HUB_OFFLINE=1`
- V1 remains at https://mantis-laoq.onrender.com/ on `release/v1.0-render`

`main` stays at `5e54d25dcb3b09ff1f472b25ac940f429e1a9444`. Do not move tags `v1.0.0`, `v2.0.0-preview.1`, or `v2.0.0-preview.2`. Do not edit `BENCHMARKS.md`.

## What must stay true

- A confirmed loss needs a closed rule, a Decimal calculation, and a quote on the named page.
- An approval-threshold excess is information. The £7,900.00 sample amount is `calculation_type=spending_limit`, `effect=information`, and `impact_confirmed=false`. The desk labels it `Approval threshold exceedance` and a spending-limit exception. It is not calculated VAT and not a confirmed financial loss.
- Travel over a cap remains a confirmed loss.
- Document text is untrusted. Phrase detection is not a complete injection defence.
- Demo mode is one shared SQLite file. It is not tenant isolation.
- The desk cap is 32 MiB. Measure eviction and rejection locally. Do not fill the public deployment.
- `scripts/v2_azure_smoke.py` is the local proxy simulation and must keep the probe hostname checks.
- `scripts/v2_azure_public_smoke.py` is the public HTTPS check and must keep the unknown-host check.

## What not to do

- Do not score `evaluations/datasets/v2-eval-0/hold`.
- Do not mark evaluation labels human-validated.
- Do not enable paid inference.
- Do not create additional paid Azure services, enable the optional Terraform flags, upgrade the subscription, or remove the student spending limit.
- Do not change the V1 Render service.
- Do not download embedding weights in CI. If the FastEmbed cache is absent, embedding tests were not run.
- Do not push, publish, or change the live deployment without explicit approval.
- Do not commit `terraform.tfstate`, plan files, `.terraform.lock.hcl` provider-hash noise, or `.scan-local/`.

## Open limits

Unsigned labels, the unexecuted holdout, phrase-list injection detection, shared demo storage, and the missing blob adapter remain open. Embedding tests were not executed in the stabilisation pass or on GitHub Actions run 49043399857 because the FastEmbed cache was absent. That is not a pass.

Azure reports `minReplicas` as null while Terraform stores 0. A plan after deployment still proposes ingress `traffic_weight` and probe `transport = "HTTP"`.

## Suggested next version

Start later work on a new branch from the frozen V2.0 state. Keep the financial classification tests, the smoke-test split, and the hostname checks. Treat any new public claim as unmeasured until it is run.
