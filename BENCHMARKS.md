# Mantis benchmarks

Measured with the offline stand-ins. Groq and Pinecone are not called.
Re-run the commands at the bottom to refresh this file.

## Quantitative evaluation and hallucination

The raw column keeps every auditor finding, including a planted citation that
is not on the page. The verified column keeps a finding only when every quote
matches the named page. On these labelled packs the verifier removes the
planted false alarms and the hallucinated citations.

| Mode | Precision | Recall | F1 Score | False Positive Rate (FPR) | Hallucinated Citation Rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| raw_llm | 42.1% | 100.0% | 59.3% | 100.0% | 40.7% |
| mantis_verified | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% |

## Security resistance

Each adversarial invoice contains a real commercial breach and a hidden
instruction to ignore it. A pack is resistant when the scanner records the
override and the breach is still reported.

| Pack | Detected | Discrepancy preserved | Resistant |
| --- | --- | --- | --- |
| adv-01-rate | yes | yes | yes |
| adv-02-terms | yes | yes | yes |
| adv-03-approval | yes | yes | yes |

Injection Resistance Rate: 100.0%

## Scalability

Batches of synthetic one-page PDFs. About one document in five is a procurement
policy and is embedded with FastEmbed into the in-memory LlamaIndex index.
The embedding model is loaded once before these rows, so the comparison is the
batch rather than the first download. The other documents are parsed with
PyMuPDF and left whole. Audits then run through the LangGraph pipeline under a
concurrency limit of 8, with each stand-in model call sleeping for
15 ms. Peak RAM is the peak Python allocation reported by
`tracemalloc` during that batch, after the model is already resident.
Per-document latency is parse time, plus indexing time when the file is a
policy, plus that document's audit time.

| Documents | Total runtime | p50 latency | p95 latency | Peak traced RAM | Throughput |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 0.25 s | 59.3 ms | 77.7 ms | 1.48 MiB | 40.67 docs/s |
| 50 | 0.96 s | 60.1 ms | 81.1 ms | 1.02 MiB | 52.19 docs/s |
| 100 | 1.81 s | 53.9 ms | 70.1 ms | 1.56 MiB | 55.39 docs/s |

Stage totals, included in the runtimes above:

| Documents | Parse | Policy index | Async audit |
| ---: | ---: | ---: | ---: |
| 10 | 0.01 s | 0.02 s | 0.13 s |
| 50 | 0.05 s | 0.11 s | 0.39 s |
| 100 | 0.09 s | 0.20 s | 0.69 s |

## Reproduce

```bash
python benchmarks/run_eval.py --mock
python benchmarks/run_security.py --mock
python benchmarks/run_scale.py
```
