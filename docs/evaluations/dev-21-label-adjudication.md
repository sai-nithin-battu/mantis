# Adjudication note: dev-21-two-invoices

This note does not change the dataset. `evaluations/datasets/v2-eval-0` and `CHECKSUMS.sha256` stay as committed. The case remains `pending_human_review`. No signature has been added.

## What disagrees

Case `dev-21-two-invoices` says each invoice overcharges by £200.00 and sets:

- `expected_calculation.amount`: `400.00`
- `expected_calculation.components`: `200.00` and `200.00`
- `expected_calculation.formula_note`: `(140.00 - 100.00) * 5 + (190.00 - 100.00) * 5`

The finding fields are:

| Finding | Invoiced rate | Contracted rate | Quantity |
| --- | ---: | ---: | ---: |
| `rate-a` | 140.00 | 100.00 | 5 |
| `rate-b` | 190.00 | 100.00 | 5 |

Using those fields:

- `(140.00 - 100.00) * 5 = 200.00`
- `(190.00 - 100.00) * 5 = 450.00`
- Total implied by the fields and the formula note: **650.00**

The stated total of 400.00 does not follow from the fields. The production calculator follows the fields. It was not changed to match 400.00.

## Proposed correction, if a reviewer agrees

A later dataset version could set the amount to `650.00` and the components to `200.00` and `450.00`, and keep the fields. The other consistent choice is to change the second quantity or the second rate so that both gaps are £200.00. This note does not choose for the reviewer.

## What must not happen

Do not edit `dev-21-two-invoices.json` in place. Do not regenerate checksums for a silent correction. A corrected dataset is a new version after human approval. The held-out split was not opened for this note.
