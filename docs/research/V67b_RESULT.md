# V67b result: F4 gate on old BTC (Kraken XBTUSD, window 2014-04-23 to 2018-12-31), rules unchanged

Prereg: `V67b_PREREG_gate_position_parity.md`. Disclosure: the V67 return-correlation parity check failed (0.9745 < 0.98, `V67_RESULT.md`) before any rule result. The revised gate-position parity was then run, with no rule outcome seen before it.

## Gates

- Gate-position parity (2017-08-17 to 2018-12-31, 502 days, no day dropped): agreement 96.22 percent (19 disagreeing days). PASS (threshold 95 percent).
  - 200 of the 502 days are warm-up (both gates cash), counted as agreeing.
  - Post-warm-up agreement, from 2018-03-05 (reported, not gated): 93.71 percent.
- Median absolute close difference 0.25 percent. PASS (threshold 1 percent).
- Reproduction (XS6, 2018, 20 bp: rule 0.58x, BTC 0.32x). PASS.

## Results (rules, costs and pass rule as in V67)

BTC hold, same window: CAGR 53.4 percent, max drawdown -83.6 percent, final 7.45x.

| Variant | Cost | CAGR | Max DD | DD reduction (pts) | Turnover per year | Changes per year | Pass |
|---|---|---|---|---|---|---|---|
| V67-C (daily) | 10 bp | 81.5 % | -61.8 % | 21.7 | 15.6 | 54.2 | yes |
| V67-C (daily) | 40 bp | 73.2 % | -63.9 % | 19.7 | 15.6 | 54.2 | yes |
| V67-W (weekly) | 10 bp | 68.8 % | -68.6 % | 15.0 (below 15 on exact value) | 6.2 | 17.9 | no (drawdown) |
| V67-W (weekly) | 40 bp | 65.7 % | -69.3 % | 14.2 | 6.2 | 17.9 | no (drawdown) |

Both variants pass the return clause (CAGR not below BTC hold). The weekly variant fails only the drawdown clause, by 0.8 points at 40 bp.

## Regime table (labels fixed in advance; calendar-year BTC return)

- 2014 bear (-56.9 percent, window from 2014-04-23), 2015 sideways (+35.1 percent), 2016 bull (+124 percent), 2017 bull (+1346 percent), 2018 bear (-73.6 percent).
- Only one sideways year (2015) falls in the window, so the sideways row is a single year.

| Regime | Years | BTC return | BTC max DD | V67-C return / DD / turnover per yr (10 bp) | V67-W return / DD / turnover per yr (10 bp) |
|---|---|---|---|---|---|
| bull | 2 | +3144 % | -34.9 % | +1888 % / -34.9 % / 11.5 | +1953 % / -34.9 % / 5.0 |
| bear | 2 | -82.8 % | -89.2 % | -50.1 % / -59.3 % / 17.5 | -61.4 % / -65.3 % / 6.3 |
| sideways | 1 | +35.1 % | -46.2 % | +65.2 % / -25.5 % / 15.0 | +46.8 % / -25.5 % / 6.5 |

## Reading (for the coordinator, not a verdict)

- Under the pre-registered rules, V67-C passes both clauses at both costs. This is a single retrospective run on one cycle, one substitute price series (USD, not USDT), and the 2017 bull year dominates the CAGR. A pass here is one more data point, not validation.
- The weekly variant does what the goal asked on turnover (about 60 percent less, and about 6.5 per year in the sideways year), but it gives up enough of the drawdown reduction to fail the pre-registered drawdown clause at 40 bp.
- Pre-registered labels give only one sideways year in the window, so the "trade little when sideways" claim rests on one year.

Files: runner `scratchpad/strategy_bt/harness/V67_gate_oldbtc.py`, check JSON `trading_data/cache/v67_gate_oldbtc_20261228/checks_v67b.json`, results JSON `trading_data/cache/v67_gate_oldbtc_20261228/v67_results.json`. Registry not edited.

## Descriptive split (added after the main result; no rule change, not a gate)

Split at 2018-03-05, the first day F4's 200-day signals are valid on the Binance data that F4 was designed on (XS6 start). Same formulas as the main run; each period starts at equity 1. Script: `scratchpad/strategy_bt/v67_probe/split.py` (probe, not committed as a harness file).

| Period | Cost | BTC hold CAGR / MDD | V67-C CAGR / MDD | V67-W CAGR / MDD |
|---|---|---|---|---|
| A: 2014-04-23 to 2018-03-04 | 10 bp | 125.7% / -73.9% | 134.2% / -44.4% | 118.0% / -49.3% |
| A: 2014-04-23 to 2018-03-04 | 40 bp | 125.7% / -73.9% | 124.0% / -44.8% | 114.3% / -49.4% |
| B: 2018-03-05 to 2018-12-31 | 10 bp | -74.6% / -72.2% | -44.6% / -39.8% | -49.0% / -42.6% |
| B: 2018-03-05 to 2018-12-31 | 40 bp | -74.6% / -72.2% | -47.7% / -42.5% | -50.2% / -43.7% |

BTC hold has no cost, so its row is the same at 10 and 40 bp. Period B BTC final 0.32x matches XS6's 2018 BTC 0.32x. Period B CAGRs are annualised from 9.9 months, so they are not directly comparable to the full-window numbers.

Parity caveat, stated for the record: the gate-position parity pass (96.22 percent) counts the 200 warm-up days (2017-08-17 to 2018-03-04) as agreeing, because both gates are cash there. Post-warm-up agreement from 2018-03-05 was 93.71 percent, which is below the 95 percent intended. The pass is therefore weaker than the 95 percent figure suggests.
