# Evaluation report

Labels in `evaluations/datasets/v2-eval-0` are synthetic and `pending_human_review`. No human signed them during this audit. The development cases influenced the rules. The held-out split was not executed. Running it now and then changing the rules would contaminate it. It stays retired as a score until a new holdout is written and kept unread during changes.

`BENCHMARKS.md` was not modified. Those figures are V1 and are not repeated here as V2 scores.

## What was measured

The regression gates are software checks, not a quality score for a hosted model. On this machine, with offline rules and `HF_HUB_OFFLINE=1`:

| Check | Result |
| --- | --- |
| Penny arithmetic | pass, produced `1020.00` |
| Missing quantity | pass, effect `review`, amount absent |
| Cross-audit retrieval | pass, 1 own hit, 0 hits in the other audit |
| Unsupported claim | pass, not confirmed |
| Coded injection phrases | pass, six phrases detected |
| Malformed PDF | pass, HTTP 400 |
| Oversized PDF | pass, HTTP 413 |
| Dataset labels | non-blocking, still `pending_human_review` |

The 26 embedding tests passed locally in 4.29 seconds because a FastEmbed cache was already present. They were not downloaded during the run.

Precision, recall, F1, false-positive rate, and mean absolute error against the unsigned development set were not recomputed in this pass. The previous development report remains provisional and is not a release score. No new figure was invented to replace it.

## Approval threshold

A confirmed total now excludes an approval-threshold excess. The excess is still stored as a confirmed calculation with effect `information`. A travel cap excess remains a discrepancy. That distinction is a product rule, not a dataset score.
