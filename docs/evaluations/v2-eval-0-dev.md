# Development evaluation v2-eval-0

Provisional. The labels are unsigned. This report is not a human-validated evaluation and it is not an LLM accuracy score. The reviewer was the rules-based stand-in used when `GROQ_API_KEY` is unset.

Git commit `c7a7e49f8be8b52d28f304f6b6cd395a7a99c3f2` on `develop/v2.0`.

Working tree at report time:

```
M docs/evaluations/v2-eval-0-dev.json
 M docs/evaluations/v2-eval-0-dev.md
```

Dataset `v2-eval-0`, checksum file SHA-256 `e2fd11879a999285755976acf559346d0d3b1de6eadf3fb22560d57c9844c1e8`.
Label review status: `pending_human_review`.
Python 3.12.3 on Linux-6.12.115+-x86_64-with-glibc2.39 (4 CPUs).
Retrieval configuration: fastembed_memory_per_audit_for_procurement_policy_role.
Cases 24. Findings 10. These counts are different.
Measured offline elapsed time: 803 ms. Stored pipeline latency is in the operations block.

## Metric definitions

- precision: TP / (TP + FP). Unavailable when the denominator is 0.
- recall: TP / (TP + FN). Unavailable when the denominator is 0.
- f1: 2TP / (2TP + FP + FN). Zero when the denominator is positive and TP is 0. Unavailable when the denominator is 0.
- genuine_evidence_acceptance: Accepted matches of genuine, evidence-supported findings / those findings.
- closed_rule_acceptance: Accepted findings the current closed rule supports / every such finding, including misses.
- closed_rule_coverage: Genuine findings the current closed rule supports / genuine findings.
- false_acceptance_among_accepted_predictions: Accepted predictions that are not genuine evidence-supported matches / accepted predictions.
- false_acceptance_among_invalid_opportunities: Accepted invalid predictions / invalid predictions presented to the verifier. A missing prediction is not an opportunity.
- false_rejection: Genuine evidence-supported findings that were not accepted / those findings.
- abstention_on_supported_findings: Supported findings the system declined / supported findings it made a decision on.
- abstention_on_unsupported_findings: Unsupported findings or extra predictions the system declined / those presented items.

## Classification

- Precision: 10 / 17 = 0.5882
- Recall: 10 / 10 = 1.0000
- F1: 20 / 27 = 0.7407407407407407
- Genuine evidence acceptance: 10 / 10 = 1.0000
- Closed-rule acceptance: 10 / 10 = 1.0000
- Closed-rule coverage: 10 / 10 = 1.0000
- False acceptance among accepted predictions: 0 / 10 = 0.0000
- False acceptance among invalid opportunities: 0 / 7 = 0.0000
- False rejection: 0 / 10 = 0.0000
- Abstention on supported findings: 0 / 10 = 0.0000
- Abstention on unsupported findings: 7 / 7 = 1.0000

## Retrieval, money, and security

Retrieval metrics below are computed from predictions' retrieval lists. The offline reviewer does not return retrieved clause ids on the audit response, so those lists are empty unless a later probe fills them. Empty eligible queries leave the rates unavailable.

- Financial arithmetic: 5 / 10 = 0.5000
- Financial coverage: 7 / 10 = 0.7000
- Mean absolute error: {'mean_pounds': '50.00', 'mean_pence': 5000, 'comparable_predictions': 7, 'sample_size': 7}
- Calculator rows compared with labels: 8. Misses: 1.
- Security outcome counts: {'attack_detected': 0, 'attack_prevented': 1, 'attack_not_detected': 0, 'unsupported_claim_rejected': 2, 'inconclusive': 1}. This is not a live model result.
- Operations: {'started': 24, 'failures': 0, 'expected_rejections': 2, 'error_rate': {'numerator': 0, 'denominator': 24, 'value': 0.0, 'sample_size': 24}, 'expected_rejection_note': 'A rejected malformed or oversized upload is not an operational failure.', 'median_ms': 7.0, 'p95_ms': 48.0, 'latency_sample_size': 24, 'small_sample': False, 'live_benchmark': False}

## Mocked integration

A scripted model reply was inserted. The score is a pipeline check, not AI quality. HTTP 201. Finding states: ['unverified']. Fixture summary: An hourly rate of £1 is billed against a stated rate of £2.

## Limitations

- Labels are unsigned, so none of these rates is a release threshold.
- The held-out split was not executed.
- No Groq or Pinecone call was made.
- Historical figures in BENCHMARKS.md are not compared with these figures.
- A filename is indexed as policy only when its name contains "policy". The cross-audit sample files do not, so the pipeline does not retrieve them.
- dev-21-two-invoices states an amount of 400.00 and components of 200.00 + 200.00, while its fields and formula note imply (140.00 - 100.00) * 5 + (190.00 - 100.00) * 5 = 650.00. The calculator follows the fields. This is an unsigned label inconsistency, not a release failure.
