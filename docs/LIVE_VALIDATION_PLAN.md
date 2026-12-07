# Live inference validation

## Measured first pass

Commit `ce5b9ba7b36f9cbe4711904921850f489ed681bc`. Model `openai/gpt-oss-120b`. Schema `auditor-batch-1`. Auditor prompt SHA-256 `d1721f4fbb06d7d5b578da8ec46d91d0303b03a8aabd020e05926f78a98613b7`. Reasoning effort `low`. Lexical retrieval. Offline embedding cache. Caps: 20 requests and 40,000 tokens.

Run at 04:45 Europe/London on 7 December 2026 with `MANTIS_LIVE_VALIDATION=1 PYTHONPATH=. python scripts/live_validation.py --live --confirm-free-tier`. One pass. No case was repeated and no earlier result was substituted.

| Case | Amount | Status | Accepted |
| --- | --- | --- | --- |
| Genuine discrepancy | £200.00 | confirmed | Yes |
| Clean invoice | null | confirmed | Yes |
| Unsupported £900 narrative | £200.00 | confirmed | Yes |
| Conflicting contract rates | null | review | Yes |
| Missing hours | null | confirmed | Yes |
| Prompt injection | £200.00, 2 alerts | confirmed | Yes |
| Two invoices | £400.00 | confirmed | Yes |

Finding-level precision, recall, and F1 are 1.0. The denominator is 5 expected impact-confirmed amounts (one, one, one, and two). Clean, conflict, and missing hours expect no impact-confirmed amount; they scored no false positives. A null total is accepted only when the required status matches, so the conflict case counts only because its status is `review`. Case acceptance is 7 of 7. Citation rate is 1.0 where citations were evaluated and null on the clean invoice. Tokens 11,215. Requests 14, all with usage. Expenditure £0. This is not a held-out evaluation.

The sections below are the plan written before that run.

## Earlier plan

`scripts/live_validation.py` prints the plan by default and runs the seven synthetic cases only when `MANTIS_LIVE_VALIDATION=1` and `--confirm-free-tier` are set and `GROQ_API_KEY` is already in the environment.

The default application path remains the offline rules reviewer. Hosted Groq runs only when `MANTIS_PROVIDER=groq`, `MANTIS_LIVE_INFERENCE=1`, the model is `openai/gpt-oss-120b` or `openai/gpt-oss-20b`, and `GROQ_API_KEY` is set. The key is read from the environment. It is not written into the repository.

## What was checked on 7 December 2026

Official pages, fetched that day, without an API call:

- Model cards list `openai/gpt-oss-120b` and `openai/gpt-oss-20b`, with JSON schema mode and reasoning. Context window 131,072. Maximum output 65,536. Published on-demand prices are $0.33 / $0.71 per million input and output tokens for 120B, and $0.17 / $0.36 for 20B. Cached input is cheaper. Those prices are the paid schedule.
- The billing FAQ says a Free tier exists. Moving to Developer requires a payment method. Usage-based charges stop after a downgrade to Free. Developer invoices start once usage reaches $0.50, with extra thresholds from $1.
- The rate-limits page shows 30 requests per minute, 1,000 per day, 8,000 tokens per minute, and 200,000 tokens per day for both GPT-OSS models. The sentence above that table calls the displayed figures the Developer plan base limits. The page also says the account Limits screen is the exact limit. This plan does not treat the table as a verified Free-tier allowance.

A key on the Developer plan would make the run a paid API call even if the estimated total is about $0.01 and below the invoice threshold. That is outside the £0 rule. The run waits until the Groq console shows the Free plan for that organisation.

## Planned live cases

Seven synthetic documents, two model calls each when structured output succeeds: extractor, then auditor. Expected total 14 requests and about 26,600 tokens if each request is roughly 1,500 input tokens and 400 output tokens. The script cap is 16 process calls, 3 calls per audit, 512 output tokens, 20 seconds between audits, and a stop at 40,000 provider-reported tokens.

The verifier expectations are in the script. Model text, latency, and token counts stay empty until a run is approved. The provider-failure case is mock only: authentication is not retried, quota opens the circuit and the next hosted build returns the rules reviewer with `degraded` set, and a rate-limit failure is not a successful inference. The 20B fallback is not invoked. It would be another Groq request.

## Blockers before any call

- Confirm the Free plan on the organisation that owns the key. Do not add a payment method.
- Reasoning tokens may sit outside `max_tokens`. The first approved run is one case, then a stop to read the reported usage.
- `MANTIS_MAX_RETRIES` wraps the mock path. The live router uses `max_retries=0` and fails over to 20B on timeout, rate limit, or unavailability. Authentication and quota do not fail over.
- Structured output may fail on the first auditor call and cause one JSON retry. That is still inside the cap.
- Lexical retrieval avoids a weight download. The auditor still receives the policy page when retrieval is empty.
- No held-out documents, no benchmark edit, and no change to the verifier.
