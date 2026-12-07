# Deterministic financial engine

## The idea

A language model can notice that an invoice and a contract disagree. It should not be the thing that decides the pound amount. Multiplication, rounding, and currency checks are business rules. They have one right answer for a given set of inputs, so ordinary Python can own them.

## Why floating point is a poor fit for money

Binary floating point cannot represent every decimal fraction. `0.1 + 0.2` is not `0.3` in `float`. For a rate of £0.10 that error can land on the wrong penny. Mantis now uses `decimal.Decimal`, which stores base-10 values, and rounds money to two places with `ROUND_HALF_UP`. `10.005` becomes `10.01`. `10.004` becomes `10.00`.

## Deterministic and probabilistic programs

A deterministic function returns the same result every time for the same inputs. `calculate("unit_rate_overcharge", inputs)` is that kind of function. The model call is probabilistic: the same documents can produce different wording. Mantis lets the model propose a finding and a reported figure. The calculator either confirms an amount from the cited inputs or leaves the amount for review.

## What the calculator accepts

Three calculation types are implemented.

- Unit-rate overcharge: `(invoiced rate - contracted rate) × quantity`, in GBP. £160 against £110 for 10 hours is £500.00.
- Spending limit: expenditure minus the approved cap or threshold, in GBP. £650 against a £500 cap is £150.00.
- VAT: `net × rate / 100`, only when both the net amount and the rate are on the same page. £100 at 20% is £20.00. That is a valid calculation. It is not an overcharge, and it is not added to the confirmed loss total.

A missing quantity does not become 1. The unit difference can be £50.00, and the total stays unconfirmed. Equal rates or a zero quantity produce £0.00. That is a valid calculation of no difference. It is not a confirmed financial violation. A lower invoiced rate is left for review because it may be a credit note. USD mixed with GBP is not converted. NaN, Infinity, and amounts above £1,000,000,000,000 are rejected. More than six decimal places is rejected. A quantity must come from the same document and page as the invoiced rate. The contracted rate must not be on that same page. A net amount and a gross amount together make the tax treatment ambiguous, so VAT is not confirmed.

Two findings that describe the same £500 loss on the same invoice are counted once. The same £500 on a second invoice is a second loss, so the total is £1,000. If a rate rule and a spending-limit rule both apply to the same document and page, the losses may overlap. The confirmed total is then withheld for review instead of being added up.

## Evidence and the reported figure

Each input records the document, the page, and the quote. The arithmetic can be correct in isolation. `impact_confirmed` is true only when the inputs are valid, the quotes are on the named pages, and the calculation status is `confirmed`. `financial_impact` stays the reported figure. It is never copied into the confirmed amount.

The same `calculate` function is used by the offline reviewer and by the verifier after a Groq finding. A duplicate confirmed calculation is added once to `confirmed_financial_total`.

## What this does not prove

A confirmed amount means the cited inputs passed these rules. It does not mean every breach was found, and an unconfirmed observation is not a finding that the claim is false. Late-fee percentages can validate as a claim without becoming a GBP amount. There is no exchange-rate table.

## How to test it

```bash
PYTHONPATH=. python3 -m pytest tests/test_money.py -q
```

The expected £500, £50, £150, and £20 are written in the tests. They are not taken from a model reply.

## Interview answer

"I do not let the model set the money. I parse the contracted rate, the invoiced rate, and the quantity from cited lines, then multiply with Decimal and half-up rounding. If the quantity is missing I confirm only the unit difference and I do not invent a quantity of one. If the currencies differ I stop. The model's sentence stays labelled as a reported figure. A second copy of the same calculation does not increase the confirmed total."

## Exercise

Without importing Mantis, write `overcharge(invoiced: str, contracted: str, quantity: str | None) -> str | None` using `Decimal` and `ROUND_HALF_UP` to two places. Return the total when quantity is present, and `None` when quantity is missing. Assert that `("160", "110", "10")` is `"500.00"`, `("160", "110", None)` is `None`, and `("160.005", "110", "1")` is `"50.01"`.
