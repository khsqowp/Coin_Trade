# V38 result: BTC exposure scaling 0..2x (train, frozen prereg)

Run 2026-12-24. Prereg: docs/research/V38_PREREG_btc_scaling.md (sha256 d74b3923...). Runner: scratchpad/strategy_bt/harness/V38_btc_scale.py. Output: trading_data/cache/v38_train/results.json.
**Verdict: REJECT. 0 of 12 configs pass.** Registry not written, nothing committed.

## 1. Registry check (near duplicates)
- 383 XS6, BTC/cash by the same four daily signals (equal weight, cash otherwise): 13.5x vs 5.2x BTC, MDD -50 vs -77, p 0.20, VALIDATION_REQUIRED. V38 GATE_m1 is this rule on a fixed grid, so the four-signal part is not new here. Only GATE_m2 (2x) and the vol-scaled variants are new.
- 361 L1 (BTC SMA hysteresis, de-risk, regime leverage): BLOCKED at oracle gate, no real-data cell. BTC leverage above 1 was never evaluated.
- 377 E2 (US vol-target / drawdown-scaled SPY exposure): NOT_EVALUABLE, oracle gate failed.
- 48 and 49 (US mom126 with vol-target overlay): REJECT. 48 cut CAGR 22.4% to 14.4% while MDD fell 34% to 24%. 49 missed all criteria narrowly. Equities only.
- 332 (Z47 defensive BTC/ETH trend, cash or BTC switch): REJECT, 0/18. 356 (Z73 vol-managed market): REJECT, 0/38.
- 408 (F4 on US 1926-2018): REJECT.
Finding: exposure scaling was tested for equities and for a BTC/ETH trend switch, but no coin scaling with exposure above 1 has a real-data result. V38 is the first.

## 2. Primary cell (lag 2, cost 20 bp). Strategy / BTC hold.
| config | P1 CAGR | P1 MDD | P2 CAGR | P2 MDD | P3 CAGR | P3 MDD | C all 3 | neighbours C | p raw / adj |
|---|---|---|---|---|---|---|---|---|---|
| VT_40_c2 | 0.970 / 1.510 | -0.339 / -0.532 | -0.069 / -0.140 | -0.574 / -0.669 | 0.159 / 0.244 | -0.644 / -0.832 | no | 0.00 | 0.884 / 1.00 |
| VT_60_c2 | 1.401 / 1.510 | -0.487 / -0.532 | -0.144 / -0.140 | -0.748 / -0.669 | 0.150 / 0.244 | -0.802 / -0.832 | no | 0.00 | 0.467 / 1.00 |
| VT_80_c2 | 1.467 / 1.510 | -0.622 / -0.532 | -0.289 / -0.140 | -0.840 / -0.669 | 0.159 / 0.244 | -0.870 / -0.832 | no | 0.00 | 0.335 / 1.00 |
| VT_40_c1 | 0.830 / 1.510 | -0.339 / -0.532 | -0.061 / -0.140 | -0.556 / -0.669 | 0.159 / 0.244 | -0.599 / -0.832 | no | 0.00 | 0.945 / 1.00 |
| VT_60_c1 | 1.038 / 1.510 | -0.476 / -0.532 | -0.116 / -0.140 | -0.643 / -0.669 | 0.237 / 0.244 | -0.704 / -0.832 | no | 0.00 | 0.961 / 1.00 |
| VT_80_c1 | 1.299 / 1.510 | -0.497 / -0.532 | -0.135 / -0.140 | -0.666 / -0.669 | 0.289 / 0.244 | -0.762 / -0.832 | no | 0.00 | 0.923 / 1.00 |
| GATE_m1 | 1.673 / 1.510 | -0.253 / -0.532 | 0.018 / -0.140 | -0.362 / -0.669 | 0.567 / 0.244 | -0.635 / -0.832 | **yes** | 0.00 | 0.512 / 1.00 |
| GATE_m2 | 3.118 / 1.510 | -0.488 / -0.532 | -0.055 / -0.140 | -0.607 / -0.669 | 0.684 / 0.244 | -0.896 / -0.832 | no | 1.00 | 0.043 / 0.51 |
| CMB_60_c2 | 1.491 / 1.510 | -0.259 / -0.532 | 0.023 / -0.140 | -0.467 / -0.669 | 0.536 / 0.244 | -0.542 / -0.832 | no | 1.00 | 0.504 / 1.00 |
| CMB_80_c2 | 1.813 / 1.510 | -0.339 / -0.532 | -0.035 / -0.140 | -0.535 / -0.669 | 0.705 / 0.244 | -0.639 / -0.832 | **yes** | 0.00 | 0.350 / 1.00 |
| CMB_60_c1 | 1.131 / 1.510 | -0.252 / -0.532 | 0.013 / -0.140 | -0.354 / -0.669 | 0.457 / 0.244 | -0.491 / -0.832 | no | 0.00 | 0.775 / 1.00 |
| CMB_80_c1 | 1.437 / 1.510 | -0.253 / -0.532 | 0.019 / -0.140 | -0.361 / -0.669 | 0.567 / 0.244 | -0.552 / -0.832 | no | 0.00 | 0.625 / 1.00 |

BTC hold: P1 1.510 / -0.532, P2 -0.140 / -0.669, P3 0.244 / -0.832. Mean exposure and time above 1 are in results.json.

## 3. Reading
- Two configs (GATE_m1, CMB_80_c2) beat BTC on CAGR and drawdown in all three periods, which is the registry-type pattern. Both fail the other rules: neighbours fail (GATE_m2 fails P3 drawdown, -90% vs -83%; CMB_60_c2 fails P1 CAGR) and the bootstrap fails (raw p 0.51 and 0.35, adjusted 1.0).
- Exposure above 1 (GATE_m2, CMB_80_c2, VT_*_c2) raised drawdown in P2 and P3 and did not beat the 1x versions on the rule.
- Cost 10 bp versus 20 bp and lag 1 versus 2 change p-values but not the pass table (see results.json).

## 4. Caveats
- The frozen mean-excess bootstrap is biased against de-risking. In a rising P1 and P2 sample, a config with average exposure below 1 has negative expected daily excess, so the test rejects it even when CAGR and drawdown are better. A CAGR-gap or log-excess test would be a different prereg. Not changed here.
- P3 (2017-2019) uses the assumed 10% a year borrow on exposure above 1 and no funding data. Its leveraged results depend on that assumption.
- Warm-up exposure is neutral (1.0), so P1 includes the SMA200 warm-up until about 2020-07.
- The panel pickle was loaded whole; the file itself has 1405 rows, all dated before 2023-11-06, and only filtered rows were used. No row dated 2023-11-06 or later was opened or printed. Binance input read only for 2017-08 to 2019-12.
- Train only. P2 is in-sample; no forward evidence. BTC only, no coins.
