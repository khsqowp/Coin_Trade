# F18 forward prereg: F17 rule on the top 20, long 5 / short 5 (frozen 2026-12-28, window from the 2027-01-03 rebalance)

Observation only. No orders, no change to any running process. Frozen before any F18 forward outcome exists.

Rule: identical to F17 (`F17_PREREG_forward_taker.md`) in every respect except the two items below:
- universe: point-in-time top 20 by 30-day median quote volume (F17 used top 45), same exclusions, PERPETUAL only, same
  30-bar minimum and the same `pit_mask` logic with N = 20;
- K = 5 per side (F17 used K = 10), 0.5 gross per leg, so each name is 0.1 gross.

Unchanged: 28-day mean aggressive-buy share signal, weekly rebalance on the calendar from 2020-03-01, decision on the completed
day R with fill at the open of R+1, funding charged, constant weights between rebalances, exit rule for a name that stops trading,
costs 10 bp and 20 bp one way.

Rationale: capacity only. The top-45 names include thin books (see `docs/research/paper/F17_depth_20261228.json`: several names
have under 10k USD of depth within 20 bp, so a 500 USD leg is a large share of it). This is not a performance choice. No
performance evidence was used to pick 20 or 5.

Window: rebalances from 2027-01-03 (first decision R = 2027-01-03, fill 2027-01-04) through 2027-12-31, one review.
Keep only if all hold (same as F17):
1. Net total above zero at 10 bp and at 20 bp one way, next-open fill.
2. Net total above zero at 10 bp with the fill one day later.
3. One-sided t-test on 7-day block net returns at 10 bp has p below 0.05.

What is already known, so a pass is read with it:
- TRAIN (2020-03..2023-10) for this exact variant is run once after this prereg is committed, as a descriptive figure only.
  It has no pass role, nothing was tuned, and no other universe size or K was tried.
- F17 is the parent rule. F18 is a capacity variant of it, not an independent discovery, so a pass on F18 does not replace
  the F17 review.
- Data from 2023-11-06 onward is not used for TRAIN; the forward window is the only out-of-sample period.
- About a year of weekly blocks has low power; a fail does not prove there is no edge.

Ledger: `docs/research/paper/F18_ledger.jsonl` (separate from F17), written by `scratchpad/strategy_bt/harness/paper_f17.py --rule F18`
with the same guards as F17. Entries start only from the 2027-01-03 rebalance.
