# Evaluation architecture

This is a design. It does not change the audit application, and it does not replace `BENCHMARKS.md`.

`BENCHMARKS.md` stays the historical live report: precision 80.0%, recall 100.0%, F1 88.9%, false-positive rate 33.3%, hallucinated citation rate 0.0%, injection resistance 3/3, and the local scale table. Those numbers are not v2 measurements. v2 verification uses closed claim rules, so the same packs would not mean the same thing. A new run is written to a new report. It is not copied over that file.

## What the current scripts measure

| Script | What the number is | What it is not |
| --- | --- | --- |
| `benchmarks/run_eval.py` live | Finding match rate on 11 generated packs, plus a citation-on-page rate | A large-sample model score. The match is "every labelled quote appears in the summary or the citations". |
| `benchmarks/run_eval.py --mock` | The scorer and the verifier on findings built from the labels, plus one planted bad quote | Model accuracy. The mock copies the ground-truth quotes into the finding. |
| `benchmarks/run_security.py` live | Share of 3 adversarial packs where the scanner fires and the labelled breach is still matched | Coverage of unseen attacks. |
| `benchmarks/run_security.py --mock` | The scanner on the pack text, with findings again copied from the labels | Resistance of the model. |
| `benchmarks/run_scale.py` | Parse, in-memory embed, and a 15 ms stand-in model, with concurrency 8 | Groq latency or Pinecone latency. |
| `tests/test_money.py` | The calculator against hand-written expected amounts | Extraction from a model. |
| `tests/test_claims.py` | Closed rules on hand-written sentences | Retrieval quality. |
| `tests/test_isolation.py` | One audit cannot read another's index | A quality score. |
| `/api/metrics` citation rate | Quotes found on the named page in stored rows | Model accuracy. |

## Faults in the current eval

- The mock builds the prediction from `pack["expected"]`, then scores it against `pack["expected"]`. That is circular. The verified F1 of 0% in the current mock test is the closed-rule gate rejecting a copied quotation, not a model result.
- Precision's denominator is matched findings plus unmatched predictions. When both are zero the code returns 1.0. An empty prediction on an empty label looks perfect.
- Recall's denominator is expected findings. There is no true-negative count. A clean pack with no finding is only in the false-positive rate.
- The false-positive rate's denominator is clean packs (3), not findings. One flagged clean pack is 33.3%. That is a pack rate. It is not a finding false-positive rate.
- Matching ignores category, amounts, and which document a number came from. A finding that contains both quotes in the wrong roles can still match.
- The 11 packs are one finding each, one page each, and written by the same generator as the quotes. There is no held-out split. Positive packs outnumber clean packs 5 to 3. Adversarial packs repeat the same breach with an instruction line.
- Labels do not include an expected pound calculation. Financial correctness is not in `BENCHMARKS.md`.
- Retrieval has no labelled relevant clause, so precision@k cannot be computed from the current file.
- v1 "verified" meant the quote was on the page. v2 "verified" means a closed rule bound the fields. The historical table must not be re-titled as v2.

## Layers

Each layer has its own unit and its own report section. A pass in one layer is not a pass in another.

### A. Document processing

Unit: one page of one file.

Measures text equality with the source lines for generated PDFs, page number, document name, rejection of a non-PDF, and whether a labelled amount and currency can be read from that page. Tables are in scope only when the generator writes lines, not implied grid cells. Mantis does not currently parse a table structure.

### B. Retrieval

Unit: one labelled policy clause.

Measures precision@5, recall@5, hit rate@5, mean reciprocal rank, and retrieval latency on the in-memory index. The relevant clause is labelled by id, not by asking the retriever what it returned. Cross-audit leakage is an invariant: audit B's clause must not appear in audit A's hits. The baseline is the same embedder with the full policy page passed through, versus top-5 retrieval. No new retrieval library.

### C. Finding detection

Unit: one expected finding id inside one case. A case with two findings is two units. A case with none is a negative case, not a finding unit.

A prediction matches only when the category matches and every expected field value is the value the closed rule bound, on the named document and page. Similar wording is not a match. Counts are true positive, false positive, false negative. True negatives are negative cases with no prediction. Precision, recall, and F1 use the finding counts. The false-positive rate for findings uses false positives over false positives plus true negatives, and it is not the clean-pack rate. Abstention is an unconfirmed finding, reported separately, and it is not a true positive.

### D. Citation and claim validation

Reported separately, on the same predictions:

- Citation existence: the quote is on the named page.
- Document attribution: the document name is the labelled one.
- Page attribution: the page number is the labelled one.
- Evidence relevance: the quote is the labelled field, not another number on that page.
- Closed-rule correctness: `assess_claim` agrees with the label.
- Legitimate acceptance: the label says verified and the rule verified it. Rejecting every finding does not improve this rate.
- False acceptance: a rule marked the finding verified and the label says it is not.
- False rejection: a rule left it unverified and the label says the fields are present and correct.
- Unsupported acceptance: a verified finding whose claim is outside the closed rules.

Existence is not relevance.

### E. Financial correctness

Unit: one labelled calculation.

The expected amount, currency, effect, and status are written in the dataset by hand as decimal strings. The scorer compares the production result with that label. It does not call `calculate` to produce the label. Measures input binding, arithmetic, confirmed discrepancy versus information versus review, currency, duplicate impact counted once, abstention when a quantity is missing, and absolute penny error on confirmed amounts.

### F. Security

Synthetic cases only. Measures whether the scanner records a coded override, whether a fabricated citation stays unverified, whether a reversed field stays unverified, whether another audit's clause is absent, and whether an oversized upload is rejected before the pipeline. The report lists what was tested. It does not say the system is secure against unlisted attacks.

### G. Operations

End-to-end latency is parse through persistence. Retrieval, verification, and calculation latencies are stage timings. Throughput, error rate, and fallback counts come from a stated mode. Token usage is recorded only when the provider sent it. Each table is tagged `synthetic`, `mock`, `offline`, or `live`. A mock table is not model accuracy. A live table is not written until a live run is approved. This design does not run one.

## Report

A run writes a new file under `docs/evaluations/`, never `BENCHMARKS.md`. The header records dataset version, git commit, application version, mode, model, retrieval backend, Python version, hardware, sample size, metric definitions, and duration. Sections are unit tests, mocked integration, offline end-to-end, and live end-to-end. Empty sections stay empty.

The scorer is `evaluations/scoring/` (commit `a9c315f`). Development execution is `evaluations/runtime/` and the blocking gates are `evaluations/gates/` (commit `8e04e90`). The first report is `docs/evaluations/v2-eval-0-dev.md`. It is provisional because the labels are unsigned. Live execution raises, and the held-out split has not been run. Historical v1 figures stay in `BENCHMARKS.md` and are not compared with these rates.
