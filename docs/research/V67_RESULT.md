# V67 result: F4 gate on old BTC (2013-10 to 2018-12). STOPPED at the parity gate

Status: STOP per the prereg (parity check failed). No rule result, no drawdown or CAGR comparison, no weekly-variant result, no regime table was computed. This is a stop, not a verdict on F4.

## What was run

- Kraken XBTUSD daily (`XBTUSD_1440.csv`, 2013-10-06 to 2018-12-31) substituted for Binance BTCUSDT (F4's input; Binance has no data before 2017-08).
- Amendment A applied: 12 missing days (11 gaps, 1 or 2 days each) filled flat with the previous close (`kraken_filled_days` in `checks.json`). Done before any outcome.
- Reproduction gate: PASS. The XS6 formulas on the Binance column reproduce 2018-03-05..2018-12-31 at 20 bp: rule 0.58x, BTC 0.32x.
- Parity gate: FAIL. Overlap 2017-08-17..2018-12-31 (502 days):
  - daily log-return correlation 0.9745 (rule needs at least 0.98);
  - median absolute relative close difference 0.25 percent (rule needs at most 1.0 percent, pass).

## Why the parity failed (diagnostic only, after the stop, not used for any rule result)

- The gap is not a timing or level error: the median close difference is 0.25 percent.
- Seven days differ by more than 5 percent in log return, clustered in Dec 2017 to Feb 2018 (worst: 2017-12-23 at 9.5 percent, also 2017-09-04, 2018-01-16, 2018-02-08, 2018-11-14). The likely cause is that Kraken XBTUSD is quoted in USD and Binance BTCUSDT in USDT, and USDT traded off its peg in those months. This is an inference, not checked against a USDT price series.
- Kraken XBTUSDT has no data in the 2017-08 to 2018-12 overlap, so it cannot be checked the same way.

## Facts established from docs and registry (before the run)

- F4 and its signals were built on Binance BTCUSDT daily, 2018-03-05 to 2026-11 (XS6, registry row 383). The F4 forward freeze starts 2026-12-24.
- The Kraken archive had not been used for F4 signals, V7, M1 to M6 or XS6 (no registry row or harness file references it for these).

## Options (need your decision; none run)

1. Accept Kraken USD as a substitute with a different parity rule (for example, drop the USDT-premium days or use a median-based test). That would change the prereg after a failure, so it needs a new prereg, V67b, committed before any run.
2. Look for a pre-2017 BTC source whose quote currency matches the one F4 used. Not checked.
3. Stop. F4 has no old-BTC test on this server; its forward record (from 2026-12-24) is the only test.

## Files

- Prereg: `docs/research/V67_PREREG_gate_oldbtc.md` (commits 022b4c6 and c0e9e7d, before any outcome)
- Runner: `scratchpad/strategy_bt/harness/V67_gate_oldbtc.py`
- Check output: `trading_data/cache/v67_gate_oldbtc_20261228/checks.json`
- Registry: not edited (per instructions)
