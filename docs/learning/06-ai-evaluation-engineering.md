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

## Exercises

Do these without Ragas, DeepEval, or Promptfoo.

1. Given true positives 4, false positives 1, false negatives 2, false negatives on a separate clean set of 3 with 1 false alarm, compute precision, recall, F1, and both false-positive rates. State which rate uses which denominator.
2. Given retrieved ids `[c, a, b]` and relevant ids `{a, b}`, compute precision@3, recall@3, hit rate, and reciprocal rank.
3. Write a function that returns `None` for precision when the denominator is 0, and test that an empty prediction on an empty label does not return 1.
