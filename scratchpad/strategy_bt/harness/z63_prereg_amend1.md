# Z63 amendment A1 (2026-12-15, written before any strategy or benchmark result)

This amendment changes only the data-gap rule. The original file z63_prereg.md (sha256 c1199314e7ee067f58c48c407db04de3594d44c7918a50d3f84c84e3fa7d9c8a) is kept unchanged. Its sentence in "Universe and data" that aborts the run on a missing hourly bar is superseded by this amendment.

## Why

The first run of z63_run.py stopped in the panel build with "missing hourly bars after listing: BTCUSDT" under the original rule. This was a data-quality stop. No strategy cell, benchmark, statistic or verdict was computed or written. Only the open and close presence was counted.

Gap census for window A (from the pinned archive loader, after each symbol's first hourly open):
- BTCUSDT: 139 missing hours in 13 runs, first 2017-09-06 16:00 UTC, longest 75 hours from 2018-02-08 01:00 UTC.
- ETHUSDT: the same 139 hours as BTC.
- LTCUSDT: 132 missing hours, first 2018-01-04 04:00 UTC.
- XRPUSDT: 56 missing hours, first 2018-06-26 02:00 UTC.
- BCHUSDT: the hourly files in the window start 2019-11-28 10:00 UTC (806 rows). No earlier BCHUSDT hourly bars are in the manifest. Group b (BCH and XRP) is therefore XRP only for most of window A. This is a data fact, not a result, and it is reported as such.

## Amended rule (adapts the Z41 gap rule: no signal from missing data, hold through the gap until the next valid fill)

1. Carry-forward: for a listed symbol, a missing hourly open or close is replaced by the last valid value. Price and return are zero over the gap bars. The price move during a gap is realized at the next valid open.
2. Gap flag: gap[i] is true if any listed symbol lacks open[i], close[i-1] or close[i-2]. At a gap bar the portfolio does not trade. Its drifted weights are held and zero turnover is charged.
3. Signals (vol, lag, hour, weekday) use the carry-forward closes. No decision is taken at a gap bar, so no order depends on missing data.
4. Delay scenario: targets shift by one bar as before, and the gap hold applies at the trade bar.
5. Listing rule, benchmarks, cost, scenarios, cell list, K = 20, Holm, half splits, concentration, stress and delay criteria are unchanged.
6. The audit records missing open and close counts per symbol and per window, and the number of gap bars.

## Limits

- Carry-forward zero returns inside a gap can slightly lower measured volatility in the vol cells for up to 168 bars after a gap.
- Holding through gaps can delay rebalancing. Both effects are measured by the audit and are not tuned.
- Window A remains the independent-sample claim only in the sense stated in z63_prereg.md (Z60 read the same span with a different family).

## Hash pins

- z63_prereg.md: c1199314e7ee067f58c48c407db04de3594d44c7918a50d3f84c84e3fa7d9c8a
- this file: recorded in the commit message and pinned as AMEND_PIN in z63_run.py.
