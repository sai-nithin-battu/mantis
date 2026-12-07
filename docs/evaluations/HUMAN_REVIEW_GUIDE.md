# Human review guide

This guide is for the existing evaluation sets. It does not sign a label, it does not mark a dataset human-validated, and it does not execute the held-out split.

`v2-eval-0` has 24 development cases and 24 held-out cases. `label_origin` is `ai_generated` and `review_status` is `pending_human_review`. `retrieval-dev-0` is a separate unsigned query set. Checksums for `v2-eval-0` are `evaluations/datasets/v2-eval-0/CHECKSUMS.sha256`. Adding a file inside that directory changes the checksum.

## Inspect the source documents

Open the PDF named by the case JSON. Use a viewer that shows page numbers, then extract the same page with PyMuPDF if the viewer and the parser disagree. The parser is the text the desk sees.

Stay on the development split unless a review protocol has already frozen the held-out files. Do not run the scorer on the held-out split while you are still changing rules.

## Verify document and page references

For each expected finding, read `document_name` and `page_number`. The quote must appear on that page, not on another page of the same file. A citation of a contract rate on an invoice page is a bad reference even when the number is familiar.

## Decide whether a discrepancy is genuine

Recompute the commercial difference from the pages:

- Write down the billed rate, the contracted rate, the quantity, and the page of each.
- A genuine overcharge needs the billed rate above the contracted rate, with both figures on the documents.
- Equal rates are not a loss.
- A billed rate below the contract is a possible credit, not a confirmed loss.
- Two invoices are two findings even when the amounts match.
- VAT that is already correct is information.

Evidence on the page is not the same thing as support from the current closed rules. A person can mark a discrepancy genuine and still mark `closed_rule_support` false when the rules do not yet cover that pattern.

## Calculate the money independently

Use Decimal, half-up to pence. A unit-rate loss is `(billed - contracted) × quantity` when the quantity is on the same document and page as the billed rate. The contracted rate must not be on that same page. If the quantity is missing, do not invent one. Compare your amount with the label's amount and with the calculator output. Record all three when they differ.

## Incorrect or ambiguous labels

An incorrect label names the wrong document, page, amount, or effect. An ambiguous label can be read in two ways that change the amount or the expected decision. Do not edit the JSON to match the program. Write the disagreement in a note outside the checksummed directory, as `docs/evaluations/dev-21-label-adjudication.md` does.

## Retrieval relevance

A retrieved chunk is relevant when it contains the clause the query needed, on the right document. A nearest neighbour with a high cosine score can still be irrelevant. For a query that has no relevant clause, an empty list is the preferred result. A returned chunk is a false hit. Do not add a cutoff only to improve a score if relevant and irrelevant scores overlap.

## Document a disagreement

Record the case id, the field you dispute, the page quote, your calculated amount, and whether you think the evidence is genuine. Do not change `review_status` to a signed value in the same edit as the note.

## Approve a new dataset version

1. Copy the dataset to a new version directory.
2. Apply the agreed label edits.
3. Regenerate `CHECKSUMS.sha256` from that directory.
4. Set `review_status` only after a named person has reviewed the cases.
5. Keep the previous version readable so a score can name its dataset.

## Freeze a held-out set

Freeze the held-out files, checksums, and labels before any evaluation run. After the freeze, do not open those cases to change rules or prompts. A run after the freeze is the first time those cases are scored.

## The existing dev-21 disagreement

`dev-21-two-invoices` states an amount of 400.00 and components of 200.00 + 200.00. The fields and the formula note imply `(140.00 - 100.00) × 5 + (190.00 - 100.00) × 5 = 650.00`. The calculator follows the fields and produces 650.00. This guide does not choose £400 or £650. The label stays unsigned until a person adjudicates it.
