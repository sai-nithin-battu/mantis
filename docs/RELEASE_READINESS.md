# Release readiness

## 13 December 2026 stabilisation

V2.0 development is frozen as a restricted public demo. This is not enterprise production readiness.

Public URL: https://mantis-v2.nicesea-55858031.germanywestcentral.azurecontainerapps.io

Deployed image: `ghcr.io/sai-nithin-battu/mantis@sha256:dfc88cdc5ce1faff15c92ae89f26d116f1cc8d5f85fea1cb07d199c2e63145cc`

That digest was published by GitHub Actions run 49043399857 from commit `0cb7d64dc4374989f58be52b08295c1a2b631e07`. The Container App image matches that digest.

`BENCHMARKS.md` was not edited. Tags `v1.0.0`, `v2.0.0-preview.1`, and `v2.0.0-preview.2` were not moved. `main` remains `5e54d25dcb3b09ff1f472b25ac940f429e1a9444`. The evaluation holdout was not scored. The V1 service at https://mantis-laoq.onrender.com/health returned HTTP 200 during this pass.

| Check | Result |
| --- | --- |
| Local `pytest -m "not embedding and not external"` | 225 passed, 3 skipped, 26 deselected, 5 warnings, 6.22s |
| Local label, desk-cap, and smoke-design tests | 12 passed, 2.55s |
| Local `python -m app.model_cache` | Exit 2. FastEmbed cache absent. Embedding tests were not executed. This is not a pass. |
| Local `python -m evaluations.gates` | Exit 0. Non-blocking `no_cross_audit_leakage` reported `INTEGRATION PREREQUISITE UNAVAILABLE`. |
| Local secret scan | Passed for 390 tracked files |
| Local `python -m app.release_check` | Deployment files passed static checks after the Terraform comment kept the required phrase `not a working deployment`. The first check after the documentation edit failed because that phrase had been removed. |
| Local `pip-audit -r requirements.lock` | No known vulnerabilities found |
| GitHub Actions run 49043399857 | Success. Offline tests: 225 passed, 3 skipped, 26 deselected, 10.45s. Secret scan passed for 390 tracked files. Embedding tests were not executed: `INTEGRATION PREREQUISITE UNAVAILABLE`. PostgreSQL: 1 passed, 1 deselected. Render smoke: `v2 demo smoke passed`. Azure-simulated smoke: `v2 azure smoke passed`. Container secret findings: 0. 47 HIGH findings remain, each with an unexpired approval. |
| Local 32 MiB desk cap | Demo cap 33554432 bytes. After one 6 MiB-padding audit the file was 12607488 bytes. After the second it was 25202688 bytes and the oldest remained. After the third it was 25202688 bytes and the oldest was absent. Later saves stayed at 25202688 bytes. One audit larger than the cap raised `DeskStorageLimit`, was not stored, and left a 12288-byte file. The persistence path returns HTTP 429 for that rejection. The public deployment was not filled. |
| Public demo smoke | `scripts/v2_demo_smoke.py` printed `v2 demo smoke passed`. |
| Public HTTPS smoke | The first attempt, immediately after the demo smoke, stopped because the forwarded-header check received HTTP 429. The next attempt reached the rate-limit loop and failed with `Connection reset by peer`. After the rate-limit window, `scripts/v2_azure_public_smoke.py` printed `v2 azure public smoke passed`. |
| Local proxy script against the public URL | Refused, and named `scripts/v2_azure_public_smoke.py`. |
| Browser sample audit | Completed. £4500.00 and £1800.00 were shown as confirmed discrepancies. £7900.00 was shown as `Approval threshold exceedance: £7900.00. This is a spending-limit exception, not a confirmed financial loss.` The rendered page did not contain `Calculated VAT`. The confirmed total stayed withheld. |
| Terraform | State hostname, Germany West Central, Consumption, minimum replicas 0, maximum replicas 1, and the corrected digest match the deployed app. Azure reports `minReplicas` as null. A later plan still proposes ingress `traffic_weight` and probe `transport = "HTTP"`: 0 to add, 1 to change, 0 to destroy. |
| Scale to zero | At 00:23:43 UTC on 13 December 2026 the corrected revision reported 0 replicas and `ScaledToZero`. |
| Budget | `mantis-v2-10` reported current spend £0.00. The student spending limit remained On. |

The three local skips are PostgreSQL tests without `MANTIS_POSTGRES_TEST_URL`. GitHub Actions ran the PostgreSQL job separately.

| Severity | Item | Status |
| --- | --- | --- |
| High | Approval-threshold amount labelled as calculated VAT | Fixed. The amount remains a spending-limit exception, not a confirmed loss. |
| High | Unsigned `v2-eval-0` labels and an unexecuted holdout | Open. Do not tune on that split. |
| High | Injection defence is a fixed phrase list | Open. A confirmed loss still needs a closed rule and a quote on the page. |
| High | 47 unfixed HIGH image findings | Accepted only for this restricted public demo until 11 January 2027. |
| Medium | Embedding tests not executed without a local cache | Open. The skip is not a pass. |
| Medium | One demo database is not tenant isolation | Open by design. |
| Medium | Terraform plan drift for traffic weight and probe transport | Open. Hostname and digest match the deployment. |
| Low | Budget alert does not stop spending | Open. The spending limit remains On. |

A confirmed loss requires a closed rule, a Decimal calculation, and a quote on the named page. Retrieval is scoped to one audit id. The public demo is offline and lexical. Historical V1 numbers stay in `BENCHMARKS.md`.

## 12 December 2026 audit

This pass reviewed the local branch `fix/v2-render-deployment` after `adbba99`. GitHub Actions did not run. Docker is not installed here, so the image was not rebuilt. Azure was not provisioned. `BENCHMARKS.md` was not edited. Additional cloud spend was $0.

Mantis V2.0 is not ready for a new public cloud deployment. No Critical defect was left open in the offline demo after the approval-threshold correction. High items remain: unsigned labels, an unexecuted holdout, a phrase-list injection scanner, and an image that was not built in this environment. The V1 site https://mantis-laoq.onrender.com/ was not redeployed.

| Suite | Result |
| --- | --- |
| `pytest -m "not embedding and not external"` | 211 passed, 3 skipped, 26 deselected, 6.66s |
| `pytest -m embedding` with the local FastEmbed cache and `HF_HUB_OFFLINE=1` | 26 passed, 214 deselected, 4.29s |
| `python -m evaluations.gates` | exit 0 |

The three skips are PostgreSQL tests. No database was available in this environment. The embedding tests are excluded from the default command. They were run separately and passed. That is a local result.

Gates: penny arithmetic produced `1020.00`; a missing quantity stayed in review; cross-audit retrieval returned 1 own hit and 0 other hits; an unsupported claim was not confirmed; six coded injection phrases were detected; a malformed PDF returned HTTP 400; an oversized PDF returned HTTP 413. Dataset labels stayed `pending_human_review`.

An invoice above a CFO approval threshold was stored as a confirmed discrepancy, which the total treats as a loss. That excess is now `effect="information"`. The amount is still calculated. `impact_confirmed` stays false. A travel amount above a travel cap is still a confirmed loss. Regression: `test_cfo_approval_threshold_is_not_a_confirmed_loss`. Azure hostname handling is covered by `test_azure_container_apps_accepts_its_https_hostname`.

| Severity | Item | Status |
| --- | --- | --- |
| High | Approval threshold counted as a confirmed loss | Fixed in this commit. Travel caps still count as losses. |
| High | Unsigned `v2-eval-0` labels and an unexecuted holdout | Open. Do not tune on that split. |
| High | Injection defence is a fixed phrase list | Open. A confirmed loss still needs a closed rule and a quote on the page. |
| High | Image not built in this environment | Open. `v2-demo.yml` has not run on GitHub. |
| Medium | PostgreSQL tests skipped | Open in this environment. |
| Medium | One demo database is not tenant isolation | Open by design. |
| Low | Terraform sketch can create paid extras if enabled | Open. Do not apply it. |

A confirmed loss requires a closed rule, a Decimal calculation, and a quote on the named page. Retrieval is scoped to one audit id. The public demo is offline and lexical. Historical V1 numbers stay in `BENCHMARKS.md`.

## Blocker pass after `6a69527`

Phrase detection and containment are now reported separately. A paraphrase that matches none of the patterns stays undetected, and the closed money rule still confirms the rate when the quotes support it. Obfuscated spacing, a fake system line, a tool request, and a wrapper breakout are covered by `tests/test_injection_containment.py`. Prompt injection is not solved.

The holdout tree is unchanged from GitHub `main`. It was not opened and was not scored. The freeze is `evaluations/PROTOCOL_FREEZE.md`. Labels remain unsigned.

PostgreSQL 16 is configured in `.github/workflows/v2-demo.yml`. It did not run here because no local server and no GitHub Actions run were available. The backup test still skips unless `MANTIS_POSTGRES_CONTAINER` is set. The image build and Trivy step are in that workflow and have not run.

`orjson` is no longer in `requirements.lock`. `pip-audit` on that lock reported no known vulnerabilities, and no advisory was ignored. Upstream `orjson` 3.13.0 is still unfixed; the runtime uses `meteorjson` 3.13.0 through `langgraph-sdk` 0.4.17 and `langsmith` 0.16.12. `SECURITY.md` records what that fork says it fixes.

Demo isolation is still one shared database with closed list, job, and document routes. It is not tenant isolation. The CFO threshold remains excluded from the confirmed total.

## Earlier local preview note

The matrix below was written for `2.0.0-preview.1`. It was not re-run during this audit. GitHub `main` is now `5e54d25` (`v2.0.0-preview.2`), not `d22cd4c`. The merge steps at the bottom are stale and were not followed.

Recommended classification at that time: **local engineering preview `2.0.0-preview.1`**. That preview is published on `main`: [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1).

The container image, Compose, and a local PostgreSQL 16 instance were exercised on an earlier remote Ubuntu builder. GitHub Actions run 47736442583 passed for the offline suite, the PostgreSQL job, and the image build. Embedding tests were not executed on that runner. The image was not published. Azure was not applied. Human review of the labels is postponed.

| Question | Evidence | Ready |
| --- | --- | --- |
| Can a person run the synthetic offline demo locally? | `scripts/release_demo.py` completed | Yes |
| Did the offline suite pass on that machine? | 206 passed, 3 skipped, with the cache present, Python 3.12.3 | Yes |
| Are labels human-validated? | `pending_human_review` | No |
| Was the held-out split executed? | Refused by the runner | No |
| Was live Groq or Pinecone called? | Keys unset, switch unset | No |
| Is installation bit-for-bit reproducible? | The image installs `requirements.lock`. `requirements.txt` remains unpinned | Image lock only |
| Will a fresh CI runner verify dense retrieval? | Run 47736442583 deselected 26 embedding tests and printed `INTEGRATION PREREQUISITE UNAVAILABLE`. That is not a pass | Not executed on GitHub |
| Was the image built? | `mantis:preview`, 267,744,074 bytes, uid 10001, Python 3.11.18. Not published | Built on that machine, not this one |
| Does Compose share jobs and uploads between API and worker? | Shared volume. Synthetic job completed at £200.00. Row survived a restart | Yes, on that machine |
| Is SQLite a cloud database? | One writer | No |
| Was local PostgreSQL tested? | `postgres:16-alpine` on loopback. Job-store tests and `pg_dump` passed | Yes, on that machine |
| Is pgvector tested? | `connect` raises | No |
| Is the Azure sketch deployable? | Validated with Terraform 1.9.8. No blob adapter. No apply | No |
| Does a database backup restore the application? | It restores job, audit, money, evidence, and review rows. PDFs and checkpoints are separate files | Partial |
| Were secrets found in git? | Fixtures and examples only. No history rewrite | No secret found |

Human review is still required for the development labels, including `dev-21`. Dense retrieval on a fresh GitHub runner, an object-storage adapter, and pgvector remain outstanding. Additional expenditure for that earlier preparation was £0.
