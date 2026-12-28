# F20 forward prereg: F4 BTC/cash gate core plus F17 taker sleeve at 1.0x (frozen 2026-12-28, evidence starts 2027-01-03)

Plain statement: this is a combination of two rules that were each seen on TRAIN. It is not a new rule with out-of-sample support. The combined version was tested on TRAIN in V63 (docs/research/V63_RESULT.md) and did NOT pass the V63 rule (P4 bootstrap p 0.095, P5 core turnover 15.5 against 12, P6 margin convention). This F20 is an observation record only. It makes no claim of edge.

## Rule (exactly the V63 rule at g = 1.0)
- Core: F4 four-signal BTC/cash gate. At each daily close t, weight = (signals on)/4 on close > SMA50, SMA100, SMA200, and close > close 30 days earlier, rest cash, no leverage. Weight set at close t applies to the return from close t+1 to t+2.
- Sleeve: F17 / V42 C_W28_K10_s+ at gross 1.0 (long 10 at +0.5/10, short 10 at -0.5/10), rebalanced every 7 days from 2020-03-01 on the V42 grid, fill at next open, point-in-time top 45 perpetuals (V42 universe and exclusions).
- Account return = core return + 1.0 x sleeve return. Cash earns 0. Costs at 10bp and 20bp one way, funding charged on both legs (long pays).
- Headline cost: 20bp. 10bp reported.

## Window and review
- Evidence window: 2027-01-03 to 2027-12-31. Nothing before 2027-01-03 counts. Single review on 2027-12-31.
- The record is recomputed from the public archive at review time with the V63 runner's formulas (scratchpad/strategy_bt/harness/V63_gate_sleeve.py). No logger, no order is placed by this research.

## Keep rule (the V63 pass rule applied to the forward window only)
Keep (promising) only if all hold at 20bp on the forward window:
- P1: CAGR > BTC hold CAGR.
- P2: MDD shallower than BTC hold by at least 10 pp.
- P3: CAGR above BTC hold in both halves of the window (2027-01-03..2027-06-30 and 2027-07-01..2027-12-31).
- P4: one-sided block bootstrap p < 0.05 for the mean daily excess over BTC (block 7 days, 5000 resamples, seed 54).
- P5: core turnover <= 12 per year.
- P6: no liquidation day under the V63 daily margin convention, and gross <= 2.0.
- P7: account return over bear-labelled days is greater than BTC's, where bear is a calendar quarter with BTC return < -20% (labels fixed in V63 section 6, from the quarter's own close).

## Known limits (read before any pass)
- V63 failed P4, P5 and P6 on TRAIN. A pass here would be one small window. A fail closes F20.
- One review, one window, about 12 months, so the power is low. A fail does not prove no edge.
- Core and sleeve use different conventions (core close-to-close on perp, sleeve open-to-open next-open). Kept as in V63.
- Margin is the daily bound with cash not credited, as in V63. Exchange margin is not verified.
- No change to F4, F17 or any running process. F17's own forward window (from 2026-12-25) is separate and unaffected.
- Using this record for a live decision needs the user's approval.
