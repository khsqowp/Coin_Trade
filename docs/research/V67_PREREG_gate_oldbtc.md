# V67 prereg: F4 BTC/cash gate on old BTC data (2013-10 to 2018-12), plus a weekly variant

Frozen before any outcome is computed. Retrospective test. It does not count as F4 forward evidence (F4 evidence still starts 2026-12-24).

## Question

1. Does F4 (the four-signal BTC/cash gate, frozen in F4_PREREG_forward_btc_gate4.md) keep its drawdown reduction on BTC data it was not designed on (2013-10 to 2018-12)?
2. Does the same gate, evaluated only once a week, trade much less without losing that drawdown reduction?

## What F4 was built and tested on (from docs and registry.jsonl)

- Price input: Binance BTCUSDT daily closes (`external/crypto/binance_spot_1d_all`, panel `m1_panel.npz` column `BTC#0`). The XS6 descriptive run (registry row 383) covers 2018-03-05 to 2026-11. The 200-day average needs 200 closes, and Binance daily data starts 2017-08, so 2018-03 is the first valid signal day.
- XS6 and M5 were run on consumed data. F4 itself is a forward freeze (2026-12-24 onward). Its inputs were never run on 2013 to 2017 data.
- Kraken archive (`external/crypto/kraken/ohlcvt_full_2026-09-30`, coverage 2013-09-11 to 2026-09-30): no registry row or signal file uses it for F4, V7, M1-M6 or XS6. Its use here is new.

## Substitution (declared in advance)

- Binance has no BTCUSDT daily data before 2017-08, so F4's price input does not exist for 2013-10 to 2017-08. Substitute: Kraken `XBTUSD_1440.csv` (UTC daily bars, column 5 = close), member of `Kraken_OHLCVT_Full.zip`. Use rows with timestamp up to 2018-12-31 only.
- Kraken USD and Binance USDT are not the same price. Parity check, computed before any rule result:
  - on the overlap 2017-08-17 to 2018-12-31, daily log-return correlation of Kraken close and Binance close must be at least 0.98;
  - median absolute difference of the two closes (relative) must be at most 1.0 percent.
  - If either fails, stop: report a data-substitution failure and no rule result.
- Reproduction check: the runner's engine on the Binance column must reproduce the XS6 numbers for 2018-03-05 to 2018-12-31 at 20 bp (rule 0.58x, BTC 0.32x, to two decimals). If not, stop.

## Rule (F4 unchanged)

- At each daily close t: four signals, each 1 or 0. close_t above the simple average of the last 50, 100 and 200 closes (including t); close_t above close_{t-30}.
- Target weight in BTC w_t = mean of the four signals (0, 0.25, 0.5, 0.75 or 1). Rest in cash.
- Next-day fill, F4 timing: the weight set at close t is held over the return from close t+1 to close t+2 (the position is taken at the close of t+1).
- Costs: per unit of absolute weight change, one-way. Two cost levels, both reported: 10 bp (0.0010) and 40 bp (0.0040). Old exchanges were expensive, so 40 bp is the conservative case.
- Log accounting as in XS6: log(1 + held * r) minus log(1 - cost * |change in held|).

## Weekly variant (V67-W)

- Same four signals. The weight is only refreshed at the close of a Sunday (UTC, Python `weekday() == 6`).
- The weight set at a Sunday close s is held over the return from s+1 to s+2 and held until the next Sunday update.
- Turnover is charged only at those refresh points.

## Evaluation window

- Start W: the first day on which all four signals are valid (close 200 days in, which is about 2014-04). Position is cash before W.
- End: 2018-12-31.
- For each variant and each cost (10 and 40 bp), report: final multiple, CAGR (years = calendar days / 365.25), maximum drawdown of the equity path, turnover per year (sum of absolute weight change / years), and the number of weight changes per year.
- BTC hold: same window, no costs, log return of the Kraken close.

## Pass rule (fixed now)

A variant passes only if both conditions hold at BOTH 10 bp and 40 bp:

- (a) Drawdown reduction. BTC hold's maximum drawdown is worse than -40 percent in the window (otherwise the claim is not applicable and the variant FAILS). The rule's maximum drawdown is at least 15 percentage points shallower than BTC hold's.
- (b) Return not below hold. CAGR of the rule is at least CAGR of BTC hold.

Core (V67-C) and weekly (V67-W) are judged separately. No other criteria. Turnover does not decide pass or fail, but it is reported as the goal of the weekly variant. Only a descriptive comparison of weekly versus core turnover is made.

## Regime table (labels fixed now)

Each calendar year from 2014 to 2018 is labelled by BTC's calendar-year return on the Kraken close, measured from the last close of the prior year (for 2014, the close of 2013-12-31) to the last close of the year (for 2018, the close of 2018-12-31):

- bull: return of at least +50 percent,
- bear: return of at most -30 percent,
- sideways: anything in between.

For each label, report: the number of years, rule return and BTC return compounded over the window days of those years, maximum drawdown within those years for each, and turnover per year in those years. The sideways row is the key one for "trade little when sideways".

## Stop rules

- Parity or reproduction check fails: stop, no rule result.
- Any NaN in the price path inside the window: stop.
- No re-tuning of thresholds, windows, costs or labels after seeing outcomes. One run.

## Outputs

- Runner: `scratchpad/strategy_bt/harness/V67_gate_oldbtc.py`, run as `safe_run --mem 3G .venv/bin/python -X utf8`.
- Numbers JSON: `trading_data/cache/v67_gate_oldbtc_20261228/`.
- Result: `docs/research/V67_RESULT.md`.
- Registry: not edited here (the registry row is added separately by the owner).

## Amendment A (data QC, written before any outcome is computed)

- The Kraken daily file has 11 missing-day gaps in 2013-10 to 2014-12 (each 1 or 2 missing days; no zero or negative closes, no duplicate days, sorted). None is in the parity overlap (2017-08 onward).
- Rule for these gaps, the same as the repo's M1 panel convention: each missing day takes the previous close (flat price, zero return). The rule then trades on the full daily calendar, so the 2-day timing above holds in calendar days.
- This is the only change. Stop rules, costs, pass rule, regime labels and window are unchanged. The number of filled days is reported.
