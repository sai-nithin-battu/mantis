# Evaluation tool decisions

Nothing in this note is installed. The recommendation is the set to use when implementation is approved.

## pytest

Solves regression of deterministic behaviour: isolation, claim rules, money, access, and logs. Mantis already uses it. It runs offline, needs no LLM judge, adds no dependency, and has no API cost. CI already runs it on Python 3.11. Learning value is the test itself. Keep it as the release gate for software invariants.

## Custom Python metrics

Solves the counting in `docs/EVALUATION_METRICS.md`: confusion totals, retrieval@k, and penny error. `benchmarks/run_eval.py` already counts precision and recall, but the match rule and the empty-denominator behaviour are the ones this design replaces. A small scorer next to the dataset can do that without a framework. Offline. No judge. No new dependency. No API cost. Learning value is high, because the definitions stay visible. This is the recommended place for layers A to G.

## Ragas

Solves RAG grades such as faithfulness and context precision, usually by calling a judge model or an embedding model. Mantis already checks whether a quote is on the page and whether a closed rule binds the fields. Those checks do not need a judge. Ragas would add a package, often an LLM call, and a second definition of "faithfulness" that can disagree with the closed rules. Hardware is whatever the judge needs. API spend is not £0 if the judge is Groq or another hosted model. CI would need a key. Learning value is real for open-ended RAG, and it is the wrong tool for a closed financial rule. Do not adopt it for the core.

## DeepEval

Solves pytest-like cases with an LLM judge and metrics such as hallucination and answer relevancy. The judge is a model call. The package is a new dependency. Offline use still needs a judge or it is only a harness. API spend is outside the £0 cap when the judge is hosted. CI would grow a secret. The hallucination question Mantis cares about is already "is this quote on the page, and does the rule accept the claim?". Do not adopt it for the core.

## Promptfoo

Solves prompt matrices and red-team cases from YAML, with a Node CLI. It can call a live model and compare outputs. Mantis would still need the same labelled PDFs and the same match rule. The CLI is a new toolchain. A local run can be offline only if every assertion is a script we write, which is the custom scorer again. A default judge path spends API money. CI would add Node. Learning value is prompt iteration, which is useful later and not required to score the closed rules. Leave it as an optional experiment in a separate directory, not imported by `app/`, and do not install it in this phase.

## Recommendation

Use pytest plus a custom scorer. Do not install Ragas, DeepEval, or Promptfoo. Do not call a paid or hosted judge. A later experiment can add one of those tools beside the core, after a written reason that the closed rules cannot express the question.
