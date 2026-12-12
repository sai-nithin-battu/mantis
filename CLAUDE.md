# Claude handover

Follow `AGENTS.md`. The same rules apply here.

The supported demo is offline, lexical, and `MANTIS_EXPOSURE=demo`. Live Groq is a separate switch and is not the public demo. Historical V1 numbers stay in `BENCHMARKS.md`.

Prompt-injection checks report detection and containment separately. A document that avoids the phrase list can still be contained: the wrapper stays closed, the document cannot call a tool, and a confirmed amount still has to match a closed rule. That is not a claim that injection is solved.

Do not score `evaluations/datasets/v2-eval-0/hold` and do not mark labels human-validated. The worksheet is `evaluations/datasets/v2-eval-0/REVIEW_WORKSHEET.md`.
