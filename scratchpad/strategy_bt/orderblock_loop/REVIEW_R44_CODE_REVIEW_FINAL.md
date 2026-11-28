reviewer_type: independent
decision: APPROVE
reviewed_source_sha256: 9bb4f490556036dd9313ac50356425b266a505b9e66ab5551785dd8fe639dc5f
reviewed_on: 2026-11-27
independent_reviewers: 2

# R44 exact-hash static approval

Two independent reviewers recalculated the declared 27-file source hash and approved this exact version. They found no blocking issues in ledger row-shape validation, issued-signal M2 treatment including right-censored entries, data-path containment and lock/recovery writes, or forced next-open exit, cost, funding, and target-first scoring.

This record is a static code review only. It is not a backtest result, strategy approval, or evidence of profitability. The R44 runner still has to pass its own read-only ledger, path, cutoff, hash, cohort, lock, and disk-space preflight before any TRAIN rows are read.
