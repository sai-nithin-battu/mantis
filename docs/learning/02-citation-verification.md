# Citation verification and confirmed risk

## The idea

A citation can be present and still fail to support the sentence above it. "The page contains this sentence" is not "this sentence proves the finding" and it is not "this finding should change the risk score".

Mantis now asks those three questions separately. Only the third one changes the confirmed risk score.

## Why the old check was not enough

`citation_is_supported` used to return true when the quote, after case and whitespace were flattened, appeared on the named page. The risk score then added 40, 15, or 5 for every finding, including findings whose `verified` flag was false. A model could cite a real sentence and make a different claim, and the score still moved.

## How this version works

1. `normalise_text` flattens case, whitespace, curly quotes, and dashes. The same text from a PDF and from the model can then be compared.
2. `citation_is_supported` returns true only when the quote is on that document and that page, and the quote is long enough to identify a clause. A quote under 20 characters fails. A longer quote needs four words, or a digit, so `Invoice total: £27,500.` can pass and `£900` cannot. This only answers "the quote exists".
3. `assess_claim` in `app/claims.py` answers two further questions, and only for a closed list of sentences.
   - Evidence relevance: the citations contain the named fields, such as an hourly rate billed and a contracted hourly rate.
   - A validated claim: those fields hold the values the sentence assigns, and the relationship holds. £160 billed against a stated £110 is validated only when the billed line says £160 and the contract line says £110. The reverse sentence is not validated. £1,200.00 and £1200 are the same amount.
   - A real quotation used for a different finding, a severity label, two citations that disagree, or a line that says "unless" stays unconfirmed. Matching numbers in the wrong fields do not pass.
   - A sentence that is not one of those patterns is not confirmed. Copying the quotation into the summary is not a validated claim.
   - `financial_impact` is not read. `impact_confirmed` stays false until the Decimal calculator exists.
4. `verify_discrepancies` sets `quote_on_page` on each citation. `finding_state` is `verified` only when every quote is on the named page and `assess_claim` validates the claim. Otherwise the state is `unverified` and `review_reason` says why. That state means the observation is unconfirmed. It does not mean the observation is false.
5. `calculate_risk_score` adds the severity weight only when `finding_state` is `verified`. Severity itself is not evidence. `review_confirmed` is reserved and scores 0. The desk calls the number a rule-checked risk and says it is not a guarantee of complete audit correctness.
6. A new audit is stored with `scoring_label` of `confirmed`. An old row has no such label. Reading that row does not calculate a new score. The average on the metrics endpoint skips those rows and counts them as `legacy_audit_count`.

## Python ideas worth naming

- `model_copy(update=...)` returns a new Pydantic model. The verifier does not mutate the auditor's object.
- `Literal[...]` limits `finding_state` to four strings. A typo fails validation instead of becoming a new state.
- Optional fields with defaults let a v1 JSON row load. Missing `scoring_label` means legacy. It does not mean confirmed.

## Functions

| Name | File | Role |
| --- | --- | --- |
| `citation_is_supported` | `app/graph.py` | The quote is on the named page. |
| `assess_claim` | `app/claims.py` | Binds values to fields and checks the relationship. |
| `verify_discrepancies` | `app/graph.py` | Sets the finding state. |
| `calculate_risk_score` | `app/graph.py` | Sums weights for verified findings only. |
| `get_metrics` | `app/database.py` | Averages confirmed scores and counts v1 rows apart. |

## What can still go wrong

- Only the closed sentence patterns are validated. A true breach written in different words stays unconfirmed and is listed for review.
- Severity is the reviewer's label. The rules do not prove it. It changes the score only after the claim itself is validated.
- "Rule-checked risk" counts those validated findings. It is not a statement that every breach was found or that every unconfirmed observation is wrong.
- `review_confirmed` does nothing until a later phase has a real reviewer identity.
- The mock evaluation copies source quotes into the summary. Those findings stay unconfirmed. The mock table is not a live model score. `BENCHMARKS.md` is still the historical live report.

## How to test it

```bash
PYTHONPATH=. python3 -m pytest tests/test_graph.py -q
```

`test_short_unrelated_and_wrong_citations_stay_unverified` checks a short quote, an unrelated sentence, a wrong number, the wrong document, and the wrong page. All five stay unverified and the score stays 0.

## Interview answer

"Finding a sentence on a page only proves the sentence exists. I then ask whether that sentence contains the field the claim names, and whether the value and the relationship match. I only do that for a few fixed sentence shapes. If I cannot validate the claim, I leave it for review. I do not call it false. Only a validated finding changes the rule-checked risk score, and that score is not a guarantee that the audit is complete. Older audits keep the score stored in SQLite."

## Exercise

Write `counts_toward_score(state: str) -> bool` that returns true only for the string `verified`. Assert that `unverified`, `proposed`, `review_confirmed`, and `""` all return false. Then write `legacy_label(scoring_label)` that returns `"v1 risk score"` when the label is missing or `"v1"`, and `"Confirmed risk"` only when the label is `"confirmed"`. Do not import Mantis.
