# Evaluation metrics

Definitions for the design in `docs/EVALUATION_ARCHITECTURE.md`. Historical figures in `BENCHMARKS.md` keep their original definitions and are not recomputed here.

## Finding confusion matrix

Unit: one expected finding, or one negative case when the label has no finding.

|  | Label says the finding is present | Label says it is absent |
| --- | --- | --- |
| Prediction matched the label | True positive | False positive |
| Prediction did not | False negative | True negative |

A match requires the labelled category and the labelled field values on the labelled document and page. Overlapping words are not a match.

- Precision = true positives / (true positives + false positives). If the denominator is 0, the value is undefined and the report says `undefined`. It is not 1.
- Recall = true positives / (true positives + false negatives). Undefined when there are no labelled findings.
- F1 = 2 * true positives / (2 * true positives + false positives + false negatives). The value is 0 when that denominator is positive and there are no true positives. It is unavailable only when the denominator is 0. Precision and recall stay undefined when their own denominators are 0.
- Finding false-positive rate = false positives / (false positives + true negatives).
- Pack false-positive rate, as in the historical table, = clean packs with any prediction / clean packs. Report it only under its historical name. Do not use it as the finding false-positive rate.
- Abstention rate = unconfirmed findings / all predictions. An unconfirmed finding is not a true positive.

## Citation metrics

On each citation of each prediction:

- Existence rate = quotes found on the named page / citations.
- Document attribution = citations whose document name equals the label / citations that were matched to a label.
- Page attribution = citations whose page number equals the label / citations that were matched to a label.
- Legitimate acceptance = predictions the label marks verified and the rule also verified / predictions the label marks verified. This is the rate of correct acceptances. A system that verifies nothing scores 0 here, not a pass.
- False acceptance among accepted predictions = incorrect accepted predictions / all accepted predictions. If nothing was accepted, this rate is unavailable, not 0.
- False acceptance among invalid opportunities = accepted invalid claims / independently labelled invalid claim opportunities presented to the verifier. An absent prediction is not an opportunity.
- Genuine evidence acceptance = accepted genuine, evidence-supported findings / those findings. A finding stays in the detection counts even when the current rules cannot support it.
- Closed-rule acceptance = accepted findings the current rules support / those findings.
- Closed-rule coverage = genuine findings the current rules support / genuine findings.
- False rejection = unverified predictions the label marks fully supported / predictions the label marks fully supported.
- Unsupported acceptance = verified predictions whose claim is outside the closed rules / verified predictions.

Existence can be 1 while false acceptance is also above 0. Legitimate acceptance and false acceptance are both reported. A low false-acceptance rate from rejecting every finding is not a good result, because legitimate acceptance would also be low.

## Retrieval

For each labelled clause, the retrieved list is the top 5 for that audit only.

- Precision@5 = relevant hits in the top 5 / 5.
- Recall@5 = relevant hits in the top 5 / relevant clauses for that query.
- Hit rate@5 = queries with at least one relevant hit / queries.
- Mean reciprocal rank = mean of 1/rank of the first relevant hit. A miss contributes 0.
- Cross-audit leakage = hits whose audit id is not the query's audit id. The release gate for this number is 0.

Latency is `time.perf_counter` around the retrieve call. It is not the end-to-end audit time.

## Money

- Input binding = labelled inputs that the production result used from the labelled document and page / labelled inputs.
- Arithmetic correctness = confirmed amounts equal to the hand-written expected amount / calculations labelled as confirmed discrepancies.
- Absolute penny error = abs(reported pence − expected pence) on those confirmed amounts. The mean is reported with the sample size.
- Abstention correctness = cases labelled review or no-finding that produced no confirmed discrepancy / such cases.
- Duplicate handling = cases labelled as one financial impact that produced a confirmed total equal to that one impact / such cases.

The expected amount is not computed by `app.money.calculate`.

## Operations

- End-to-end latency = stored `latency_ms` (parse through persistence).
- Stage latency = the matching log event's `duration_ms`.
- Error rate = failed audits / started audits in that run.
- Fallback frequency = fallback events / inference events in that run.
- Token usage = provider-reported totals, or `unavailable`.

Median and p95 are nearest-rank. Under 20 samples the report says the percentile is descriptive only.

## Modes

| Mode | May be described as |
| --- | --- |
| Unit test | A deterministic check |
| Mocked integration | A scorer check. Not model accuracy. |
| Offline end-to-end | Rules review without Groq. Not model accuracy. |
| Live end-to-end | A model measurement for that model, dataset version, and commit |

Empty precision is `undefined`, not 100%.
