# Evaluation protocol freeze

Frozen before any further scoring. The holdout was not executed.

| Item | Value |
| --- | --- |
| Dataset | `evaluations/datasets/v2-eval-0` |
| Source at the start of this blocker pass | `6a695276395f5b00e70373eb726a5e1c1a757730` |
| Holdout versus GitHub `main` `5e54d25` | empty diff |
| Last commit that touched `evaluations/datasets/v2-eval-0/hold` | `7d8f208` (`feat: add versioned synthetic audit evaluation dataset`) |
| Labels | synthetic, `pending_human_review` |
| Human reviewer | none |
| Held-out run | refused by `evaluations/runtime/guard.py` |

This pass did not open holdout case files or holdout PDFs. The development injection example was read because it is the previously recorded miss, not because it is the holdout.

Checksums live in `evaluations/datasets/v2-eval-0/CHECKSUMS.sha256`. Check them with:

```bash
cd evaluations/datasets/v2-eval-0 && sha256sum -c CHECKSUMS.sha256
```

The worksheet for manual review is `evaluations/datasets/v2-eval-0/REVIEW_WORKSHEET.md`. Every decision line is blank. Filling those lines is a human task. Do not mark `review_status` as reviewed in the dataset until that worksheet is signed, and do not run the holdout split before that approval. The guard still raises if a run selects the hold split.
