# v2-eval-0

Development cases are in `dev/`. Held-out cases are in `hold/`.
Do not load `hold/` from a development test, a scorer dry run, or a prompt tweak.
Labels are AI-generated and `pending_human_review`. No reviewer has signed them.
Expected amounts were written in `build_dataset.py` and were not produced by `app.money`.

Each case records discrepancy, evidence, closed-rule support, calculation, confirmed amount, human review, and rejection as separate fields. See `SPLIT_COMPARISON.md`.
The held-out split is a paired synthetic set. It is not an independent external benchmark.
The scenario mix emphasises financial safety and false-acceptance traps. It is not a sample of real audits.
This version has 48 cases and 20 expected findings. Case counts and finding counts are different.
