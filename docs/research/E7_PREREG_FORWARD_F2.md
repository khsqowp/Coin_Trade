# E7_PREREG_FORWARD_F2 (written 2026-12-23, FROZEN before the first forward day)

Name: F2 = F1 with maker execution (2 bp per leg on rolls and top-ups) as the primary variant. Labelled VARIANT.
Clock, feed, parameters, gates G1-G5 and G4 rule: identical to E7_PREREG_FORWARD_F1.md, except costs = 2 bp per leg.
Maker fill assumption (fixed): a maker order is filled at the first trade print at or through the limit within 60 s of the decision time; unfilled orders are NOT retried as taker (the roll is skipped and recorded as a missed roll). This must be counted and reported.
Collateral yield: NOT in the collector feed and NOT measured. Reported as yield = 0 (primary). Yield sensitivity (hypothetical, labelled, not a result): +0.5 pt per 1% yield on the idle share, computed as arithmetic only.
F2 PASS requires F2 gates AND F2 missed-roll count <= 5% of decisions. F2 cannot be credited as a result of collateral yield.
