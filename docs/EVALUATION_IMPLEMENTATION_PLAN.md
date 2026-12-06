# Evaluation implementation plan

The design is approved. Steps 2, 3, 4, and 6 are done for the development split. Step 5 is blocked on a human signature. Do not change `app/` to make a score move. Do not edit `BENCHMARKS.md`.

## Order

1. Freeze `docs/EVALUATION_DATASET_SPEC.md` and add the reviewer signature line process. No score is published before the held-out checklist is signed.
2. Write the development PDFs and the draft labels. Extraction must reproduce every labelled quote. Expected amounts are typed, not returned by `calculate`.
3. Done. The scorer is `evaluations/scoring/`, commit `a9c315f`. Undefined precision stays undefined. Tests use hand-written lists, not the held-out set.
4. Done for development only. The rules reviewer ran with both API keys unset. The provisional report is `docs/evaluations/v2-eval-0-dev.md`. Labels were not retuned. `dev-21-two-invoices` disagrees with itself (£400.00 stated, £650.00 implied by the fields) and stays unsigned.
5. Still blocked. Sign the held-out checklist before any held-out run. Do not write a held-out score file before that.
6. Done. `python3 -m evaluations.gates` checks arithmetic, missing quantity, isolation, an unsupported claim, the six injection phrases, and malformed and oversized uploads. There is no F1 threshold. Unsigned labels are not a blocking gate.
7. A live Groq run is a separate approval. It writes a different file. It does not replace the historical table.

## Gates

| Gate | Threshold | Why | Blocks a release |
| --- | --- | --- | --- |
| Offline pytest suite | Every test passes | The suite is the deterministic invariant. The historical CI number was 25 tests. The current suite is larger. The gate is "this commit's suite", not a copied old count. | Yes |
| Hand-labelled arithmetic | 100% of signed confirmed amounts match to the penny | The calculator is deterministic. A miss is a defect, not a model error. | Yes |
| Missing-input abstention | 100% of signed review cases produce no confirmed discrepancy | A confirmed total without a quantity is a false loss. | Yes |
| Audit isolation and cross-audit leakage | 0 leaked clauses | This is the isolation invariant, not a quality target. | Yes |
| Closed-rule false acceptance on signed cases | 0 | A verified finding the label calls wrong is a scoring defect. | Yes |
| Legitimate acceptance on signed cases | Report the rate and the count of labels that expect verification | A scorer that never verifies would otherwise look safe. The rate is not a release threshold until the labels are signed. | No |
| Coded injection phrases | Each phrase in the current scanner fixture still alerts | The scanner is a fixed list. This checks the list still runs. | Yes |
| Oversized and malformed uploads | Rejected before the pipeline on the signed cases | Resource invariant. | Yes |
| Retrieval precision@5 and recall@5 | Report only, no minimum | No baseline exists on labelled clauses yet. A number such as 90% would be invented. | No |
| Finding F1 | Report only, with sample size | 24 held-out cases cannot support a high gate. Mock F1 is not a gate. | No |
| Citation existence | Report only | Extraction can fail without the rule being wrong. | No |
| Latency | Report nearest-rank p50 and p95 and the sample size | No SLO has been set. The scale table in `BENCHMARKS.md` is a stand-in model. | No |
| Token usage | Report or `unavailable` | A missing count is not a failure. | No |

## Complexity

The work is a dataset writer, a scorer, and pytest around invariants. It does not add a service, a database, or a dependency. The slow part is the manual label review, not the code. The risk is treating the development split, or the mock, as the result.

## Out of scope

PostgreSQL, MCP, Redis, OpenTelemetry, Langfuse, Ragas, DeepEval, Promptfoo, and any live Groq or Pinecone call.
