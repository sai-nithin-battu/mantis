# Final engineering assessment

Date: 7 December 2026, Europe/London (GMT). Branch `develop/v2.0`. Application version `2.0.0-preview.1`. No release tag was created. Later container, Compose, PostgreSQL, n8n, and Terraform results are in `docs/DEPLOYMENT_VERIFICATION.md`. They do not make this a production release. Human review remains postponed.

The preview was afterwards published on `main` as [v2.0.0-preview.1](https://github.com/sai-nithin-battu/mantis/releases/tag/v2.0.0-preview.1). The findings below are the assessment as written on that date.

## Baseline

`main` and annotated tag `v1.0.0` are commit `d22cd4cc3071baac235c48611629ee747faa997a`. `BENCHMARKS.md` is unchanged. Historical GitHub Actions run 46203682953 reported 25 passed in 4.77 seconds on Python 3.11.18. That run is not this suite.

## Milestones present on this branch

Isolation and closed claims, Decimal money, network secret and JSON logs, unsigned evaluation set and scorer, reliability fixes, retrieval comparison, jobs and fencing, LangGraph review routing, MCP, model gateway and in-memory traces, workflow file plus Python equivalent, and unexecuted container and Azure files.

## What was reviewed

Application structure, API, parsing, retrieval, graph, gateway, money, jobs, migrations, checkpoints, review, MCP, logs, evaluation, Docker, Terraform, security boundaries, and dependencies.

## Defects

No critical runtime defect was found in the local suite. The suite was not made green by deleting tests.

Fixed in this preparation:

- The CI workflow ran dense tests against an empty cache and would have failed on a fresh runner, or tempted a download. Unit tests and embedding tests are now separate. A missing cache exits 2 with an explicit prerequisite message.
- The backup exercise copied a quiescent file. It now uses the SQLite backup API while a connection remains open, and it checks the job, the amount, the evidence page, the review row, and integrity.
- The README described an enterprise AWS deployment and Pinecone as the normal path. It now matches the local desk.
- The evaluation report generator said policy indexing depended only on the filename. The generator now matches `app/roles.py`.
- The Alembic decision row still said not to add Alembic. It now records revisions `0001` and `0002`.

Remaining:

- High: Azure is not deployable. There is no blob adapter and PostgreSQL has not been executed. The image has not been built. GitHub Actions has not been run for this workflow.
- High for a production claim, accepted for a preview: one shared API token, one SQLite writer, at-least-once jobs, and no held-out or live-model score.
- Minor: dense retrieval returns a neighbour for all 5 no-relevant development queries. A clean equal-rate invoice still emits an unverified finding. `financial_total_status` can be `confirmed` while the confirmed total is null. Two 8 MB synthetic oversized PDFs are tracked as dataset fixtures.
- Dead or unused at runtime: Pinecone calls without a key, the pgvector adapter, the Ollama provider, and the n8n process. They are not imported as the default path.

No second implementation of the money rules was added. The desk SQLite file and the job SQLite file are two stores with different jobs.

## Security

Tracked files and a history search for private-key and cloud-key markers found test fixtures and documentation examples, not a committed credential. No history rewrite was required. The shared secret does not identify a person and does not isolate tenants. This is not a GDPR compliance claim.

## Tests recorded with this assessment

Python 3.12.3. `HF_HUB_OFFLINE=1`. `FASTEMBED_CACHE_PATH=/tmp/fastembed_cache`. Hosted keys unset.

| Command | Result | Time |
| --- | --- | --- |
| `python -m pytest -q -m "not embedding and not external"` | 191 passed, 1 skipped, 13 deselected | 8.55 s |
| `python -m pytest -q -m embedding` | 13 passed, 192 deselected | 3.38 s |
| `python -m pytest -q` | 204 passed, 1 skipped | 8.08 s |
| `python -m evaluations.gates` | exit 0 | 2.39 s |
| `python -m pip check` | No broken requirements found | |
| `python -m app.release_check` | deployment files passed static checks | |
| `sha256sum -c CHECKSUMS.sha256` from the dataset directory | 142 OK | |
| `FASTEMBED_CACHE_PATH` pointing at an empty directory, `python -m app.model_cache` | exit 2, prerequisite unavailable | |

The skipped test is PostgreSQL unless `MANTIS_POSTGRES_TEST_URL` is set. Embedding tests ran because the local cache was present. That does not mean a fresh GitHub runner has run them.

## Demonstration

`scripts/release_demo.py`, offline rules reviewer, temporary database:

| Case | Result |
| --- | --- |
| Genuine overcharge | Verified discrepancy £200.00 |
| Clean invoice | Unverified finding, no confirmed total |
| Conflicting contract rates | Unverified, human review required |
| Missing quantity | Verified finding, effect review, amount not confirmed |
| Untrusted instruction | Alerts recorded, £200.00 still verified |
| Two invoices | Two verified £200.00 findings, total £400.00 |
| Idempotent job | HTTP 202 then HTTP 200, same job id, stored £200.00 verified |
| MCP | Authorised repository read succeeded. A different audit id returned `unauthorised_audit` |

Retrieval status on these packs was `observed`. Citation verification rate was 1. Finished spans included parse, index, retrieval, verification, money, review, job submission, and job execution. Token usage was unavailable. This was not live LLM reasoning.

## Evaluation

Development set, 24 cases, 10 labelled findings, unsigned. Elapsed 929 ms. Median stored latency 10 ms, p95 76 ms, 24 samples. Operational failures 0. Expected rejections 2.

| Measure | Count |
| --- | --- |
| Precision | 10/17 = 0.5882 |
| Recall | 10/10 = 1 |
| F1 | 20/27 = 0.7407 |
| Genuine evidence acceptance | 10/10 |
| False acceptance among accepted predictions | 0/10 |
| False rejection | 0/10 |
| Abstention on supported findings | 0/10 |
| Abstention on unsupported findings | 7/7 |
| Financial arithmetic versus labels | 5/10 |
| Financial coverage | 7/10 |
| Mean absolute error | £50.00 on 7 pairs |
| Security | attack prevented 1, unsupported claim rejected 2, inconclusive 1, sample 4 |

Retrieval development set, 24 queries, 19 scored, provisional:

| Strategy | P@1 | R@5 | MRR@5 | No-relevant empty |
| --- | --- | --- | --- | --- |
| Lexical | 0.895 | 0.947 | 0.908 | 1/5 |
| Dense | 1.000 | 1.000 | 1.000 | 0/5 |
| Hybrid | 0.947 | 1.000 | 0.974 | 0/5 |

Dense false hits on no-relevant queries: 5/5. Cross-audit leaks 0. Duplicate results 0. Indexing latency 1000 ms including model load. No weights were downloaded.

## Classification

Local demonstration: ready, for the synthetic offline path.

Local engineering prototype: ready, for the tested SQLite and rules-reviewer path.

Container deployment: the image was built locally and Compose completed a synthetic job. It was not published. See `docs/DEPLOYMENT_VERIFICATION.md`.

Cloud deployment: not ready. Required adapters and a tested database are missing.

Production: not ready.

Recommended label: **local engineering preview**. Additional expenditure: £0.
