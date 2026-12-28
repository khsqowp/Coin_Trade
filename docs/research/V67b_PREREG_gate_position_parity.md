# V67b prereg: replace the return-correlation parity check with a gate-position parity check

Written before any V67 rule outcome is computed. Parent: `V67_PREREG_gate_oldbtc.md` (rules, costs, pass rule, regime labels, window and Amendment A unchanged).

## Disclosure

- V67 first ran its parity gate on daily log-return correlation (threshold 0.98) between Kraken XBTUSD and Binance BTCUSDT closes. It failed: 0.9745, with the median absolute close difference at 0.25 percent. Diagnosis: USD vs USDT divergence on about seven days in Dec 2017 to Feb 2018 (`V67_RESULT.md`).
- No rule result has been computed. The data check is revised here, with the failed check kept on record. The coordinator authorised this revision.
- The return-correlation check is dropped. Reason: the rule uses only the gate weight, so the check that matters is whether the gate weight agrees.

## New parity check (gate position on the whole overlap)

- Overlap: all days from 2017-08-17 (Binance start) to 2018-12-31, present in both series. No day is dropped.
- Common history: both gates use closes from 2017-08-17 onward only, so both have the same information set. The gate is the F4 rule unchanged: weight w_t = mean of the four signals on each day, with the 200-day average needing 200 closes.
- Agreement on a day: the Kraken weight and the Binance weight are equal (exact match of the four-signal mean).
- Primary gate: agreement on at least 95 percent of overlap days. The number is reported to two decimals.
- Secondary, reported but not gated: agreement on the days where both gates have full 200-day history (from 2018-03-05).
- Note: before 2018-03-05 both gates are cash by construction (no valid 200-day average), so those days agree trivially. Their count is reported.
- Kept from V67: median absolute relative close difference on the overlap must be at most 1.0 percent.
- Reproduction check (XS6 numbers, 2018, 20 bp) unchanged. Must pass.

## Decision

- If the gate-position agreement is below 95 percent, or the median check fails: stop for good. No V67 rule result will be computed on this substitute, and V67_RESULT.md stands as the final record.
- If both pass: run the V67 rules unchanged on Kraken 2013-10 to 2018-12, with the V67 pass rule, costs, regime labels and window. Results go to `V67b_RESULT.md`.

## Outputs

- Runner: `scratchpad/strategy_bt/harness/V67_gate_oldbtc.py` (parity block replaced; evaluation unchanged).
- Check JSON: `trading_data/cache/v67_gate_oldbtc_20261228/checks_v67b.json`.
