reviewer_type: independent
decision: HOLD
reviewed_source_sha256: 9bb4f490556036dd9313ac50356425b266a505b9e66ab5551785dd8fe639dc5f

# R44 independent code review

## Scope and method

Read-only review of the 27 files declared by the runner's `CODE_FILES`, the R44 runner and named synthetic tests, R44 preregistration, and `crypto.py`. Independently recomputed the composite SHA-256 twice; both results were `9bb4f490556036dd9313ac50356425b266a505b9e66ab5551785dd8fe639dc5f`. No tests or runner were executed; no ledger rows or market-price data were read.

## Blocking finding

**[HIGH] The approval artifact path does not match the file this review was instructed to update.** The runner sets `REVIEW_PATH` to `REVIEW_R44_CODE_REVIEW_FINAL.md` (`search_crypto_r44_opposite_bos_exit.py:20-21`), then requires that artifact to have an exact `APPROVE` decision and the current source hash (`:121-138, :429-437`). This review can update only `REVIEW_R44_CODE_REVIEW.md`; the runner does not consume that file. I did not inspect the separate `_FINAL` artifact because it was outside the permitted review paths. Therefore this review cannot establish that the runner's required approval artifact contains this independent disposition, and I cannot approve the reviewed source for execution.

## Static review notes

- Ledger summary streams rows, checks exact header shape, and rejects missing/extra cells (`search_crypto_r44_opposite_bos_exit.py:396-426`). Synthetic tests cover these cases (`tests/test_search_crypto_r44_opposite_bos_exit.py:174-207`).
- The prior retroactive-target defect is corrected: R44 passes `(exit_index, actual_open)` as a forced exit without changing target or replaying prior bars (`search_crypto_r44_opposite_bos_exit.py:141-174`; `crypto.py:392-424`). The new regression input covers prior high 107, original target 110, and next open 105 (`tests/test_search_crypto_r44_opposite_bos_exit.py:48-58`).
- Forced exits execute before the exit candle's subsequent high/low checks, as preregistered (`crypto.py:411-424`; `PREREG_R44_OPPOSITE_BOS_EXIT.md:13-15`). Long/short signs, adverse funding, same-exit-time ambiguity, and two-sided costs use the shared simulator arithmetic (`crypto.py:437-475`; short synthetic case at `tests/test_search_crypto_r44_opposite_bos_exit.py:60-73`).
- Entered right-censored signals are included as M2 failures through R14's `right_censored_trades` denominator term, while pre-entry censored setups remain distinct (`search_crypto_r44_opposite_bos_exit.py:161-162, 191-199`; `search_crypto_r14.py:189-192, 275-302`; `PREREG_R44_OPPOSITE_BOS_EXIT.md:14`).
- Append failures retain `write_attempted`, write one exclusive/no-follow reconciliation artifact, and do not retry the ledger append. Run-level `BaseException` handling records pre-append failures and avoids a second append after append handling begins (`search_crypto_r44_opposite_bos_exit.py:269-393, 477-520`).

The author reported passing synthetic tests; this review did not rerun them. This HOLD is due to the approval-artifact path mismatch, not a newly found defect in forced-exit calculations. No TRAIN result or strategy performance is approved.
