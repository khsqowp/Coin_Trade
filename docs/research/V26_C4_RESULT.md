# V26 C4 result: Heikin-Ashi base (family C, fourth leader) on the TRAIN span

Verdict: no survivor. Prereg `V26_PREREG_train_pit_reexamination.md`, family C, the leader listed as not_included. Data strictly before 2023-11-06 (panel asserted max date 2023-11-05). TEST not opened.

Runner `scratchpad/strategy_bt/harness/V26_C4.py`. Grid, rule choice and deviations written first in `trading_data/cache/v26_train/C4/grid.json`. Output `trading_data/cache/v26_train/C4/results.json`.

Rule: Heikin-Ashi base, long only, top 8, equal sizing, hold 20 days, next-open fill, rank by (HC-HO)/ATR14. Chosen over FRVP base because the catalog scorecard gives it the better base-rule return/drawdown (0.99 vs 0.92). Caveat: that choice is a judgement, the catalog has no formal ranking here.

| Config | Select 10bp | Select 20bp | Check 10bp | Check 20bp | Passes |
|---|---|---|---|---|---|
| ha_C (hold 20, centre) | 153.1% vs BTC 151.1% (delay 198.6%) | 145.8% (delay 190.3%) | -55.2% vs BTC -15.4% (delay -57.6%) | -56.6% | no |
| ha_h15 | 74.8% (delay 61.4%) | 67.8% (delay 54.9%) | -41.0% (delay -32.7%) | -43.3% | no |
| ha_h25 | 86.5% (delay 58.4%) | 81.8% (delay 54.4%) | -66.6% (delay -59.2%) | -67.5% | no |

- Select half: centre beats BTC hold with delay, both costs. Both neighbours fail the delay or benchmark test in the select half.
- Check half (2022-01..2023-11-05): all three lose 33 to 68% a year, against BTC -15%. Max drawdown 79 to 91%.
- Survival needs both neighbours to pass, so the centre is not a survivor. Nothing is frozen for forward observation.
- Deviations: 2023-11 funding file not opened, so 181 to 319 settlements in the check half are counted as missing (no funding paid). This only affects the last days of the check half and does not change the verdict. ATR is Wilder via ewm (ranking only). Bonferroni not computed (no per-config statistic in the prereg).
- Family C now has 24 configurations (21 + 3), at the cap.
