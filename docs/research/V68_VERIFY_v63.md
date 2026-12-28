# V68: independent verification of V63 (TRAIN only)

Date 2026-12-28. Script: scratchpad/strategy_bt/harness/V68_verify_v63.py (own loaders, sleeve and accounting; only the V25 exclusion list `why_excluded` is reused). UM klines and funding with YYYY-MM <= 2023-10 by file name. One run under safe_run 3G, rc 0, output to stdout only. No new strategy variant. The frozen V63 verdict NO_PASS is unchanged.

## 1. Findings
1. **V63 numbers reproduce** under the runner's behaviour: max difference in CAGR and MDD against results.json 2.7e-15 (core, g=0.5, g=1.0; 10 and 20bp; FULL, H1, H2).
2. **The runner does not follow the prereg warmup rule.** Section 3 says the weight is 0 until 200 closes exist. The runner switches each signal on as soon as its own lookback exists. The prereg also says BTCUSDT UM data start 2019-09; the files start 2020-01-01, so the 200th close is 2020-07-18. The runner was therefore invested in months the frozen text puts in cash, and reported CAGR is higher than the text gives (table below). This is not look-ahead. MDD is unchanged. P5 fails either way (14.45 and 15.54 per year against 12), so the verdict holds.
3. **No look-ahead found in the gate timing.** The weight from close t applies to close t+1 -> t+2, one day more conservative than next-close execution.
4. **Regime labels are ex post** (a quarter's own return), as the prereg states. They feed only the regime table and P7, not trading. 2020Q1 has no 2019-12-31 close in the files, so it falls to "sideways" by default, not by the stated formula.
5. **No double counting of BTC.** The sleeve is long BTC on 1205 of 1339 days and never short. The two exposures add (net BTC up to 1.05 at g=1.0), returns and funding are linear, and there is no extra cost against a netted position. Max gross w+g is 2.00.
6. **V63 "Reading" overstates the sleeve in bears.** Over bear days the sleeve moves the compounded return only from -29.2% (core) to -26.8%, and deepens in-regime MDD from -32.8% to -41.0%. The smaller bear loss against BTC (-76.0%) comes from the gate.

## 2. Recomputed results, 20bp, 2020-03-01..2023-10-30
CAGR / MDD. "text" = prereg section 3 as written; "runner" = V63 behaviour (V63_RESULT.md values).

| account | warmup | FULL | H1 | H2 |
|---|---|---|---|---|
| BTC hold | both | 27.32% / -78.93% | 99.79% / -55.60% | -19.02% / -68.13% |
| core only | text | 41.18% / -52.46% | 102.50% / -27.96% | -1.73% / -36.75% |
| core only | runner | 46.07% / -52.46% | 116.73% / -27.96% | -1.73% / -36.75% |
| core + 1.0x | text | 100.11% / -46.19% | 237.26% / -35.45% | 18.45% / -36.96% |
| core + 1.0x | runner | 106.89% / -46.19% | 260.47% / -35.45% | 18.45% / -36.96% |
| core + 0.5x | text | 69.40% / -48.28% | 164.11% / -31.48% | 8.44% / -35.86% |
| core + 0.5x | runner | 75.20% / -48.28% | 182.47% / -31.48% | 8.44% / -35.86% |

Regime table (compounded return / MDD over the label's days):

| regime | days | BTC | core text | core runner | 1.0x text | 1.0x runner |
|---|---|---|---|---|---|---|
| bull | 485 | +1535.4% / -27.4% | +592.1% / -27.4% | +682.9% / -27.4% | +960.5% / -35.4% | +1096.5% / -35.4% |
| bear | 182 | -76.0% / -78.2% | -29.2% / -32.8% | -29.2% / -32.8% | -26.8% / -41.0% | -26.8% / -41.0% |
| sideways | 672 | -38.3% / -54.4% | -27.6% / -52.0% | -27.5% / -52.0% | +64.1% / -29.1% | +64.3% / -29.1% |

## 3. Margin check with cash counted as collateral (descriptive correction only)
Runner weights, same daily worst-move bound, maintenance 5%, 20bp equity path.

| convention | g | liquidation days | initial margin fail days | min collateral / maintained notional |
|---|---|---|---|---|
| frozen (cash not collateral) | 0.5 | 383 | 549 | -0.177 |
| frozen | 1.0 | 384 | 767 | -0.177 |
| cash USDT + core as BTC collateral (80%) | 0.5 | 0 | 0 | 1.125 |
| same | 1.0 | 0 | 0 | 0.486 |
| all equity USDT, core as perp (matches the return convention) | 0.5 | 0 | 0 | 0.481 |
| same | 1.0 | 0 | 0 | 0.323 |

- The suspicion is confirmed: 382 of the 384 frozen liquidation days are days with core weight 0, where the frozen formula leaves no collateral at all. Notional under maintenance is the sleeve g, except in the perp row where it is w+g.
- With cash counted, no liquidation day under either convention; the lowest ratio is 0.323 against a 0.05 requirement. The text-warmup weights give the same ratios and 0 days.
- The frozen P6 result stays "fail". Even with P6 met, P4 (runner p 0.095, not recomputed here) and P5 fail, so there is still no pass.

## 4. Not checked
1h path margin and exchange tier/bracket rules; bootstrap p values; spot-data version of the gate. Inherited, not changed: constant weights between rebalances (daily re-sizing carries no cost); sleeve fill at open t+1, the same instant as the signal close; a missing next open counts as 0 return; the V42 universe function needs 59 bars in practice although its text says 30.
