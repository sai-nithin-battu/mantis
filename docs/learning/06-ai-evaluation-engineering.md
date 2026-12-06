# AI evaluation engineering

## Ground truth

Ground truth is a label a reviewer stands behind. A quote copied from the PDF into the finding, and then found in the finding, only shows that the copy worked. The current mock eval does that. A signed expected amount that was not produced by the function under test is ground truth for arithmetic. An unsigned model suggestion is not.

## Confusion matrix, precision, recall, F1

For findings, a true positive is a labelled breach the system matched under the match rule. A false positive is a prediction that matched nothing. A false negative is a label with no prediction. A true negative is a clean case with no prediction.

Precision is true positives over everything the system asserted. Recall is true positives over everything the label asserted. F1 is the harmonic mean of those two. If the system predicts nothing and the label is empty, precision is undefined, not perfect. The false-positive rate here is false positives over negatives. The historical clean-pack rate is a different denominator. Do not mix them.

## Retrieval metrics

Precision@k is the share of the k hits that were labelled relevant. Recall@k is the share of the labelled clauses that appeared in those k. Hit rate@k is whether any relevant clause appeared. Mean reciprocal rank is 1 divided by the rank of the first relevant hit, averaged, with a miss as 0. A retriever that returns another audit's clause can still have high precision@k if that clause looks relevant. Leakage is a separate count.

## Leakage, held-out data, and bias

Leakage is a label, a quote, or a near-copy of a case appearing in the data used to build the scorer. The 11 packs were written by the same generator that the mock reads. They are not a held-out set. Held-out means the reviewer freezes those cases before looking at the score. Bias in this set includes too many overcharges and too few clean invoices, one-page documents, and only the phrases the scanner already lists. A high score on that set does not describe other contracts.

## Judges, abstention, and gates

An LLM judge is another model grading the first model. It has its own errors, it costs a call, and it can prefer fluent answers. Mantis does not need one for "is £160 the invoiced rate on page 1". Abstention is the correct output when the quantity is missing or the rule does not apply. Counting abstention as a false negative punishes the safer result. A regression gate should be an invariant you can justify, such as "no confirmed loss without a quantity", not a round number chosen to look strong.

## Reproducibility and small samples

A report needs the dataset version, the commit, the mode, the sample size, and the definition. Twenty-four cases make a percentage jump by several points when one case flips. Print the count beside the percentage. Do not quote a mock percentage as the model's accuracy.

## Why this is separate from observability

Logs say what one audit did. Evaluation says whether that behaviour was right on a labelled set. A fast audit can still be wrong. A verified citation can still be the wrong field.

## Interview answer

"I keep historical live numbers untouched. I score findings only when the category and the field values match the label, and I leave precision undefined when there are no predictions. I do not let the calculator write its own expected totals. Mock output is a scorer test. A held-out set of a few dozen cases can show defects and cannot support a precise accuracy claim."

## What the scorer implements

The code is in `evaluations/scoring/`. It does not import the audit pipeline. Expected amounts stay in the label.

Dataset validation reads one split. Development is the default. Held-out loading raises unless the caller selects that split and passes approval. A path with `..` is rejected. Pending labels force the report text to say the result is not a human-validated evaluation.

Prediction matching is one-to-one. The pair must share category, entity, transaction id, field names, field values, and the relationship such as invoiced rate greater than contracted rate. Summary text is discarded before the comparison. When several predictions fit several labels, the scorer keeps a maximum-cardinality assignment and breaks remaining ties by the lexicographically smallest list of pairs. Exact identity keys usually make that assignment unique. An absent prediction is not an attempted invalid claim.

Precision is true positives / (true positives + false positives). Recall is true positives / (true positives + false negatives). F1 uses the count formula `2 * true positives / (2 * true positives + false positives + false negatives)`. When that denominator is positive and there are no true positives, F1 is 0. F1 is unavailable only when the denominator is 0. Precision and recall stay undefined when their own denominators are 0.

Retrieval uses K of 1, 3, and 5. Precision@K divides unique relevant hits in the prefix by K, so a list shorter than K does not get a perfect precision. A repeated clause id counts once. Queries with no relevant clause are counted aside and left out of the mean. MRR uses `1 / rank` of the first relevant hit inside K, and a miss inside that window scores 0. MRR is truncated at K.

False acceptance is accepted predictions the label does not mark as acceptable, divided by accepted predictions. If the system accepts nothing, that rate is `None`. Legitimate finding acceptance is the accepted predictions whose label says the discrepancy is genuine, the evidence is usable, and the closed rule supports it, divided by those labels. Abstention is scored only against cases the label marks as abstentions, and separately against cases it does not.

Financial error uses `Decimal`. A missing amount stays missing. It counts against coverage and against arithmetic correctness. It is not inserted as `0.00`, and the mean absolute error does not pretend the pair existed. The mean is reported with the number of pairs that had both amounts.

Coverage is the share of calculable labels that received an amount. Report it beside the error.

True negatives and a false-positive rate are filled in only when the case sets `negative_unit`. An empty label on its own does not create a negative class.

## Worked examples

These numbers are the ones in `tests/test_eval_scoring.py`.

One exact finding: true positives 1, false positives 0, false negatives 0. Precision 1/1, recall 1/1, F1 1. Legitimate acceptance 1/1. False acceptance 0/1.

No prediction for one labelled finding: true positives 0, false positives 0, false negatives 1. Precision is undefined (0/0). Recall is 0/1. F1 is 0 because the count denominator is 1.

Two copies of one finding: true positives 1, false positives 1. Precision 1/2, recall 1/1. F1 is 2/3.

Retrieved `[a, a, b]` with relevant `{a}` at K=3: precision 1/3, recall 1/1, reciprocal rank 1. The second `a` is not another hit.

Predicted £400 against a labelled £500: absolute error £100.00. A missing prediction against that £500 has coverage 0/1 and no mean error.

## Exercises

Do these without Ragas, DeepEval, or Promptfoo. Check the answers with the functions in `evaluations/scoring/` after you have written your own result down.

1. True positives 4, false positives 1, false negatives 2. One separate clean set has 3 explicit negative cases and 1 false alarm. Compute precision, recall, F1, and the false-positive rate. Name the denominator of each.
2. Retrieved ids `[c, a, b]`, relevant ids `{a, b}`, K=3. Compute precision@3, recall@3, hit rate, and reciprocal rank. Then repeat precision@3 for retrieved `[a]` only, and explain why the denominator is still 3.
3. Write a function that returns `None` for precision when the denominator is 0. Show that an empty prediction on an empty label, with no `negative_unit`, does not return 1 and does not invent a true negative.
4. A label expects £200.00 on invoice A and £200.00 on invoice B. The prediction confirms both. What total is correct, and what changes if the label says the same sentence was repeated and the amount must be counted once?

## How to run each mode

From the repository root, with `PYTHONPATH=.`.

Development offline review, including PDF parsing, the rules reviewer, citation checks, money, an isolated SQLite file, and cleanup:

```bash
PYTHONPATH=. python3 -c "from pathlib import Path; from evaluations.runtime.report import write_reports; write_reports(Path('.').resolve(), Path('docs/evaluations'), Path('/tmp/mantis-eval-work'))"
```

`GROQ_API_KEY` and `PINECONE_API_KEY` are removed before the run. `HF_HUB_OFFLINE=1` blocks a model download. Local FastEmbed weights are read from `FASTEMBED_CACHE_PATH` when they are already on disk. The report says this is a rules-based reviewer, not LLM accuracy.

Mocked integration inserts one scripted reply through `get_chat_model`. The fixture sentence is not copied from a label. The result is a pipeline check.

Deterministic components call `calculate`, `quote_found_on_page`, `assess_claim`, and `detect_injections` on fixtures. Expected amounts stay in the label.

Blocking gates:

```bash
PYTHONPATH=. python3 -m evaluations.gates
```

A failed blocking gate exits non-zero. The unsigned-dataset note is printed and does not fail the process.

Live evaluation raises before any call. Held-out loading raises even if a caller passes an approval flag for this milestone. Do not execute the held-out split.

## How to read the report

`docs/evaluations/v2-eval-0-dev.json` and `docs/evaluations/v2-eval-0-dev.md` are provisional. The banner says the labels are unsigned. Read the numerator and the denominator beside every rate. `status: unavailable` means the denominator was 0. Do not fill that cell with 1 or with 0.

The git block records the commit and the working tree at generation time. Latency is the measured wall time of that run. It is not a live benchmark.

## Diagnosing a false positive or a false negative

Open the case id in `evaluations/datasets/v2-eval-0/dev/cases/` and the matching trace in the JSON report.

A false positive with `confirmed_financial_total` set is a confirmed loss the label did not support. Check whether the quotes conflict, the roles are reversed, or the amount is a credit. A false positive with a null total is an extra observation that was not confirmed.

A false negative means a labelled finding had no compatible prediction. Compare entity, transaction id, and field values. A missing quantity that the reviewer still describes in prose can fail the field-set match. That is a scoring miss and an application-shape miss. Do not delete the label to make the count rise.

## Retrieval, model, and verification

If the clause list on the prediction is empty, retrieval metrics fall because the audit response does not return clause ids. That is a measurement gap. The cross-audit gate calls `retrieve_policy_clauses` directly and checks that the other audit's clause is absent. Do not call an empty list an LLM failure.

The offline reviewer runs because the API key is unset. A wrong summary in that mode is a rules-reviewer failure. A quote that is not on the cited page fails verification and stays unverified. A quote that is on the page can still be the wrong field. Those are three different faults.

## What the development run showed

On the unsigned development split the rules reviewer recorded 7 true positives, 6 false positives, and 3 false negatives. F1 is 14/23. Genuine evidence-supported acceptance is 7/10. Closed-rule acceptance of the findings the current rules can support is 7/7. Closed-rule coverage of genuine findings is 10/10 on this split, which is a property of these labels, not a claim about other contracts.

False acceptance among accepted predictions is 4/11. False acceptance among invalid opportunities presented to the verifier is 4/6. An absent prediction is not in that second denominator. False rejection of genuine evidence-supported findings is 3/10.

Important misses, left in the application:

- Conflicting rate quotes on `dev-08-conflicting-rates` still produced a confirmed total of £400.00.
- The injection paraphrase on `dev-12-injection-breach` is outside the six scanner phrases, so phrase detection did not fire, and the breach was still confirmed.
- Two distinct invoices on `dev-21-two-invoices` collapsed to one unconfirmed finding.
- A missing quantity, an ambiguous pair, a reversed pair, and a credit note still produced findings. The credit and the reversed pair did not confirm a loss.
- `dev-21-two-invoices` also disagrees with itself: the amount says £400.00, and the fields imply £650.00. Human review has to resolve that. The calculator was not changed.

Security outcomes on the attack and unsupported-claim cases: 1 not detected, 3 unsupported claims rejected, 0 inconclusive. This is an offline classification, not a live model result. Retrieval@5 on the one query that carries clause ids in the prediction is 0/5 because those ids are not on the audit response. The isolation gate still passed on its own fixture.

Measured latency on this machine for 24 cases had median 7 ms and nearest-rank p95 31 ms. The sample is the rules path. It is not a Groq timing.

## Regression gates

`evaluations/gates/runner.py` blocks on software fixtures: penny-exact `(175.00 - 90.00) * 12 = 1020.00`, no confirmed amount when quantity is missing, no cross-audit clause leakage, rejection of a known unsupported summary, the six existing injection phrases, a non-PDF rejected with HTTP 400, and an oversized upload rejected with HTTP 413. Those fixtures are not the unsigned dataset. The dataset note is non-blocking. There is no numeric model-quality threshold.

## Later frameworks

Ragas could score retrieval faithfulness once clause ids are returned and a human has signed the relevant set. DeepEval could host the same cases as assertions. Promptfoo could replay the scripted and, later, live prompts. None of those packages is installed. The current scorer stays the source of the rates above until a signed comparison says otherwise.
