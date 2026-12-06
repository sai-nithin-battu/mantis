# Mantis upgrade tracker

Status values: **Planned**, **In Progress**, **Implemented**, **Tested**, **Blocked**.

`main` stays at the v1.0.0 commit. v2.0 documentation lives on `develop/v2.0`. No application feature has been started. The £0 policy in `docs/ZERO_COST_POLICY.md` still applies. Nothing has been pushed.

## Repository baseline

| Item | State |
| --- | --- |
| Official v1.0.0 commit | `d22cd4cc3071baac235c48611629ee747faa997a` |
| Annotated tag | `v1.0.0` points at that commit. The tag is local only. |
| `main` | Unchanged at that same commit |
| `develop/v2.0` | Created from that commit. This documentation commit is the first commit on the branch. |
| GitHub | Not updated by this step. `sai-nithin-battu/mantis` `main` was already at this commit when the tag was created locally. |

Hybrid retrieval, the prompt-injection scanner, the benchmark files, and the AWS Terraform files are already inside v1.0.0. They are baseline capabilities to assess. They are not v2.0 work and they are not re-implemented from scratch.

## Historical results

These numbers were copied from records that already existed. They were not produced by a new local test run, and the live model benchmarks were not repeated.

### Historical CI evidence

GitHub Actions run [46203682953](https://github.com/sai-nithin-battu/mantis/actions/runs/46203682953) for `d22cd4c` completed with conclusion **success** on 28 November 2026 at 23:53 UTC. The stored job log says `25 passed in 4.77s` on Python 3.11.18 with pytest 9.2.0, and with `GROQ_API_KEY` and `PINECONE_API_KEY` empty. That is historical CI evidence. The suite was not executed locally for this upgrade step.

### Historical benchmark report

`BENCHMARKS.md` on the v1.0.0 commit reports one earlier live LangGraph run and one earlier local scale run. The table below repeats that report. It is not a new measurement.

| Mode | Precision | Recall | F1 | FPR | Hallucinated citation rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| raw_llm | 80.0% | 100.0% | 88.9% | 33.3% | 0.0% |
| mantis_verified | 80.0% | 100.0% | 88.9% | 33.3% | 0.0% |

Injection resistance on the three adversarial packs: **100%** (3 of 3 detected, and the underlying discrepancy was still reported).

The same historical report gives this local scale run (concurrency 8, 15 ms stand-in model delay, FastEmbed in memory, no Groq call):

| Documents | Total runtime | p50 | p95 | Peak traced RAM | Throughput |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 0.24 s | 60.1 ms | 76.6 ms | 1.48 MiB | 41.41 docs/s |
| 50 | 0.94 s | 56.8 ms | 74.7 ms | 1.03 MiB | 53.47 docs/s |
| 100 | 1.79 s | 55.4 ms | 75.0 ms | 1.53 MiB | 55.92 docs/s |

## v1.0.0 capabilities

These already exist on the tagged commit. The next step is assessment, not a fresh implementation. Status here means the code is in v1.0.0. It does not mean a new test was run for this commit.

| Capability | Status | Next step |
| --- | --- | --- |
| PDF parsing, Pydantic contracts, SQLite audit store | Implemented | Assess during the readiness review. |
| LangGraph extract, audit, and deterministic verifier | Implemented | Assess during the readiness review. |
| FastAPI audit desk and sample PDFs | Implemented | Assess during the readiness review. |
| Hybrid policy retrieval (LlamaIndex, FastEmbed, Pinecone, in-memory fallback) | Implemented | Assess. Do not rebuild it as a v2.0 feature. |
| Prompt-injection scan and untrusted-document wrapper | Implemented | Assess. Do not rebuild it as a v2.0 feature. |
| Benchmark scripts and `BENCHMARKS.md` | Implemented | Keep the historical report. Do not treat it as a new v2.0 result. |
| AWS Terraform files | Implemented | Configuration only. Not applied. Do not provision it. Assess the files. |
| GitHub Actions workflow | Implemented | Historical run 46203682953 succeeded. Not re-run for this step. |

## v2.0 programme

| Work | Status | Notes |
| --- | --- | --- |
| Annotated tag `v1.0.0` on `d22cd4c` | Implemented | Local tag only. Not pushed. |
| Branch `develop/v2.0` | Implemented | Created from `d22cd4c`. `main` was not moved. |
| Upgrade policy, tracker, and changelog | Implemented | This documentation commit. No application code. |
| Readiness assessment of the v1.0.0 capabilities | Planned | Comes next. No application change until that assessment is agreed. |
| Stronger reliability work beyond the current graph | Planned | Only after the assessment. Must stay at £0. |
| Stronger security work beyond the current scanner | Planned | Only after the assessment. Must stay at £0. |
| Observability on local, zero-cost tooling | Planned | No tool chosen yet. |
| Azure deployment configuration, not provisioned | Planned | Files only. No cloud spend and no live change. |
| Feature branches for each major upgrade | Planned | Branch from `develop/v2.0`. |
