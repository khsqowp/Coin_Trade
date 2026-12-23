# M3 prereg: BTC core with a switch into the M2 rotation (2026-12-23)

Third look at the same 2019-01 to 2023-10 window, designed after M2 was opened (94x against 9.3x for BTC, stress tests passed, but p 0.142 and nothing left without 2021). M2 loses to BTC when only BTC rises (2019, 2023). Evidence from this window is therefore weak by construction, and nothing is tuned: the result is the equal average of all 16 variants, with no selection.

Rule, every 4 hours, signal at the close, trade one hour later. If the equal-weight index of the 20 most traded coins excluding BTC has beaten BTC over the last n days, hold the M2 walk-forward portfolio exactly as it was run. Otherwise hold BTC when BTC is above its m-day average, else cash. n is 14, 30, 60, 90; m is 50, 100, 200, or no average. Sub-accounts start equal on 2019-01-01 and are never rebalanced.
Costs: M2 stream net of its own 20 bp per side; every switch between legs pays a full exit and a full entry at 20 bp; BTC entries and exits pay 20 bp.

Criteria, all required: (1) growth above BTC, stationary bootstrap, 30-day mean block, 20,000 draws, one-sided p <= 0.01; (2) 2022 loss at least 15 points smaller than BTC; (3) smaller maximum drawdown on 4-hour marks; (4) above BTC at 40 bp, at four-hour lag and with 10 percent extra end-of-life loss; (5) above BTC without the best calendar year; (6) at least 12 of the 16 variants above BTC on their own.
If all pass, the rule is frozen and data after 2023-10-31 opens once. If any fails, REJECT and that data stays closed. Trials added: 16. PROVISIONAL, G pass 0.

## Defect and rerun (2026-12-23 15:46 KST)

The first run is void. BTC has no price in the very first bar, so the relative-strength series was NaN and the switch never turned on: rotation share 0.0 and identical results for every n. That run measured gated BTC only (11.9x, p 0.33). The rule and criteria above are unchanged; the series now starts at the first BTC price, and the check fails unless each switch is on between 5 and 95 percent of the time. The void output is kept as m3_results_VOID_switch_never_on.json.
