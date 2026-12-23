# V49_RESULT: BTC hold plus market-neutral overlay on margin (TRAIN only)

Prereg: docs/research/V49_PREREG_overlay.md (sha256 prefix 7465a48d3b6637ea, frozen before the run). Runner: scratchpad/strategy_bt/harness/V49_overlay.py. Output: trading_data/cache/v49_train/results.json.
Run: 2026-12-24, server only, one run, foreground. Files opened: UM klines 5,453 and funding 5,410 zips, all YYYY-MM <= 2023-10 (chosen by file name). Panel pickles: none opened. No holdout read, no registry write, no commit, no AWS.

## Verdict
NO_PASS. 0 of 5 mixes pass the pre-registered rule. Gate G stays 0. This is a TRAIN screen and it is selection-biased (the sleeves were chosen because they were positive on this same data; see the prereg, section 1).

## Benchmark and sleeves (CAGR / max drawdown)
- BTC hold (UM BTCUSDT, open to open): H1 +150.7% / -53.2%; H2 -14.8% / -66.9%; full +46.3% / -76.7%.
- Sleeve A (V42 C_W28_K10_s+): 20bp next open H1 +66.5% / -17.9%, H2 +20.3% / -19.8%. 10bp: H1 +70.2%, H2 +23.5%. Reproduction of V42 cumulative returns: all 8 cells match (reproduction True).
- Sleeve F (funding-2d, dollar-neutral, not beta-neutral): 20bp next open H1 +91.4% / -18.6%, H2 -1.2% / -25.5%. 10bp: H1 +105.0%, H2 +5.3%.
- Premise check: sleeve F is negative in H2 at 20bp next open. The V33 H2 +5.5% holds only at 10bp (V33 used 6bp). The selection premise for F is fragile.

## Mixes (20bp, next-open fill; the headline cell)
| mix | overlay | CAGR H1 / H2 | MDD H1 / H2 | full CAGR | block p | min margin ratio | min start equity (5 USDT) |
|---|---|---|---|---|---|---|---|
| M1 | A x1.0 | +321.1% / +2.5% | -53.2% / -66.4% | +108.1% | 0.006 | 0.26 | 105 USDT |
| M2 | F x1.0 | +378.0% / -16.4% | -47.9% / -73.8% | +100.3% | 0.003 | 0.22 | 748 USDT |
| M3 | (A+F)/2 x0.25 | +192.0% / -12.7% | -50.6% / -67.4% | +59.9% | 0.001 | 1.75 | 7,155 USDT |
| M4 | (A+F)/2 x0.5 | +239.1% / -10.7% | -49.8% / -68.1% | +74.3% | 0.001 | 0.83 | 3,365 USDT |
| M5 | (A+F)/2 x1.0 | +353.3% / -6.8% | -50.1% / -69.6% | +106.0% | 0.001 | 0.29 | 1,490 USDT |

## Why each mix fails the rule
- M1: passes every CAGR test (all 8 cells beat BTC). Fails one drawdown cell by 0.01 percentage points: H1 at 20bp next open (-53.2% vs BTC -53.2%). A near tie under a strict rule.
- M2: H2 drawdown worse than BTC in 4 cells (up to 7.0 pp), and H2 CAGR below BTC at 20bp next open (-16.4% vs -14.8%).
- M3 to M5: H2 drawdown worse than BTC in 3 of 4 cost x fill cells (by 0.2 to 2.7 pp). The pair's H2 losses coincide with the BTC drawdown, so the overlay adds to the worst part of the path.
- No cell has a liquidation or margin failure (liq days 0 in all cells).

## Caveats (apply to all numbers)
- Selection: both sleeves were picked for being positive on this data, so the excess shown is optimistic.
- Margin parameters are assumed, not exchange-verified: BTC collateral haircut 20%, overlay initial margin 50% of gross, maintenance 5% of gross. Overlay P&L was not credited as collateral (conservative). With these numbers, liquidation was never binding; the margin ratios above are the worst intraday values.
- BTC leg: UM perpetual price as the BTC proxy, no rebalance, entry and exit cost ignored.
- Min starting equity assumes a 5 USDT minimum notional per order (assumption, not checked against each symbol's rule). It is set by the smallest overlay weight change at 20bp.
- Sleeve F uses equal-weight dollar-neutral positions. V33 used beta-neutral weights, which were not reproduced, because its beta inputs come from a panel that reaches 2023-11-05. This F is not identical to V33 F.
- The mix equity uses the prereg's daily-resized BTC leg (1.0 x equity), a documented simplification.
- Block p values are not corrected for the 5 mixes beyond the 0.01 threshold, and the excess is driven by H1.

## Next (not done; needs a new prereg)
- A drawdown-targeted overlay (for example, scaling g down in drawdown regimes) is a new hypothesis and needs its own prereg. M1 is the only near-pass; a rerun on it would be a selection after the fact.
- Any further use of either sleeve needs a new prereg. A confirmation run on data after 2023-11-06 needs the user's approval.
