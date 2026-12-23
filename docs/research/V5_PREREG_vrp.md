# V5 preregistration: BTC variance-risk-premium sleeve (phase 1 data, rule fixed)

Date: 2026-12-23. Parent: `docs/research/V2_WHY_NO_EDGE_20261223.md` section A.
Status: phase 1 (data collection) done. No strategy return, option P&L, or realized-versus-implied comparison has been computed. Written after the data pull, as ordered. The sample rule and collectors were fixed in the scripts below before the pull; the only later change was a fix to the summary step, which does not touch trade rows.

Code: `scratchpad/strategy_bt/harness/V5_deribit.py` (prints, weekly sample), `scratchpad/strategy_bt/harness/V5_deribit_settle.py` (delivery prices).
Data: `trading_data/external/crypto/deribit_options/` (MANIFEST.sha256 covers all files).

## 1. Data obtained (counts only)

Sample: every Friday 2019-01-04 to 2026-11-27 (413 Fridays), window 08:00-12:00 UTC. Nothing dated 2026-12-01 or later is kept.

| year | Fridays | Fridays with prints | raw BTC option prints | kept weekly-expiry prints | kept monthly-expiry prints |
|---|---|---|---|---|---|
| 2019-2023 | 52, 52, 53, 52, 52 | 0 each | 0 | 0 | 0 |
| 2024 | 52 | 6 | 31,392 | 5,584 | 1,097 |
| 2025 | 52 | 52 | 212,906 | 39,951 | 15,568 |
| 2026 (to 11-27) | 48 | 48 | 139,919 | 19,324 | 8,766 |

- Kept rows: 90,290 (weekly 64,859, monthly 25,431). Kept = listed expiry equal to the weekly or monthly target, strike within +-10% of the window median index price.
- Delivery (settlement) prices: 2,549 daily values, 2019-01-04 to 2026-11-30. All 413 Fridays covered.
- Listing fee field (taker_commission): 0.0003 of underlying on all 2024-2026 expiries.

## 2. Coverage problems

1. **No option prints before 2024-11-22.** 307 consecutive Fridays (2019-01-04 to 2024-11-15) are empty. Checked three ways: a weekly sweep, day-1 probes of every month, and lifetime-window probes on expired 2021, 2022, 2023 and 2024 contracts. All returned nothing from the history host. The V2 plan assumed this source covers 2021-2023; it does not.
2. **Consequence for the V2 test.** The V2 untouched window (2021-03 to 2023-10) cannot be run from this source. The only window available is 2024-11-22 to 2026-11-27. That window overlaps the BVOL period (2023-11 to 2026-10) that V2 used to derive the idea, so it is not an out-of-sample test of the idea.
3. **Short sample.** 106 Fridays with prints. Completed holds are at most 105, since the 2026-11-27 hold settles 2026-12-04, after the cutoff, and is dropped.
4. **No intra-week path.** Prints exist only in the Friday window. Any intra-week mark or margin check needs an outside path (section 3, margin row).
5. **DVOL not pulled.** Not needed for phase 1; needed only if a later check compares implied with realized.
6. **Endpoint note.** history.deribit.com returns 400 for the delivery-price and settlement-history methods. Delivery prices come from the same free public API on www.deribit.com (`get_delivery_prices`, index btc_usd).
7. Weeks with a missing ATM leg: 0 of 106 (ATM weekly call and put both printed in every week with prints).

## 3. Primary rule (fixed): V5-VRP-W1

Account: 1.0 BTC spot, no rebalancing, plus a weekly short volatility sleeve.

- **Sleeve structure.** Each sample Friday with prints: sell 0.5 BTC-contract of the ATM weekly call and 0.5 of the ATM weekly put. That is a 0.5x short straddle. Options are inverse-settled in BTC (1 contract = 1 BTC). Hold to expiry at 08:00 UTC seven days later. No roll, no early exit.
- **Strike.** Listed weekly strike nearest the window median index price. Both legs must have prints in the window. No fallback strike; a week without both legs is a no-trade week.
- **Entry premium.** Median print price of each leg in the window (BTC), summed. Sale fill = (1 - haircut) x premium. Haircut 10% for the primary rule, 20% for the pass test (section 4, C7). The haircut stands in for the bid-ask spread, since prints are not quotes.
- **Fees (taker rates).** Entry: min(0.0003 x index x contracts, 0.125 x leg price x contracts) per leg. Settlement: assumed 0.0003 x delivery price x contracts per in-the-money leg (assumption; verify before phase 2).
- **Hedging.** None. Delta hedges need intra-week prices, which this data lacks.
- **Settlement.** S_T = daily delivery price for the expiry date. Payoff in BTC: call 0.5 x max(S_T - K, 0) / S_T; put 0.5 x max(K - S_T, 0) / S_T.
- **Margin and liquidation (assumed; verify against Deribit margin rules before phase 2).** Initial margin 20% and maintenance 15% of the short legs' underlying notional, in BTC, plus the current value of the short legs. Path check uses hourly BTC index proxy from the server's `binance_spot_1h_all_BTC` (not a Deribit index). On breach, the sleeve closes at the path price with a 5% penalty on the closed notional.
- **Size guard.** No new sleeve if account wealth is below 0.6 BTC.
- **Accounting.** W in BTC. W_(t+1) = W_t + net premium - payoff - settlement fee. USD value = W x index.
- **Metric.** Weekly USD return of the account from entry index (window median) to expiry delivery price. Benchmark: 1.0 BTC hold over the same dates. d_t = R_account - R_BTC.

Secondary (report only, not a pass criterion): same rule with the monthly expiry, one hold per four weeks, overlapping.

## 4. Pass criteria (all required; evaluated in phase 2 at 20% haircut)

Let n = completed holds (entry and settlement both present).

- **C1 Coverage:** n >= 100. Otherwise the result is "insufficient," not a pass.
- **C2 Mean:** mean d_t > 0.
- **C3 Block bootstrap:** moving-block bootstrap of d_t, block length 4 weeks, 10,000 resamples. The one-sided 95% lower bound of the mean must be > 0.
- **C4 Placebo:** permutation placebo. Re-pair each week's entry premium with the settlement outcome of a randomly drawn other week (10,000 permutations, seed recorded). One-sided p = share of permutations with mean d >= observed. Must be <= 0.05.
- **C5 Drawdown:** USD max drawdown of the account must be no worse than the BTC hold over the same weeks. No single week may lose more than 25% of W in BTC.
- **C6 Stress:** in the 5 worst BTC weeks, no liquidation under the margin rule and no breach of the maintenance line on the path check. Excess return in those weeks is reported with no threshold.
- **C7 Haircut:** C2 to C5 are evaluated at 20%. The 10% results are reported only.

**Power note.** From V2's stated per-month signal-to-noise of 0.36 (quoted, not recomputed here), weekly signal-to-noise is about 0.17. Over 105 weeks the expected t-statistic is about 1.8, which is below the usual bar even if the premium is real. A failure here is weak evidence against the idea. A pass is a candidate, not evidence of a tradable edge.

## 5. Benchmark

BTC hold: 1.0 BTC, no trades, same entry and exit dates, USD returns. The rule must beat it on the criteria above, not just in absolute return.

## 6. What rejects the rule

Any one of these rejects it:
- C2 fails at 20% haircut (mean d_t <= 0). This is V2's kill criterion applied to this window.
- C3 or C4 fails.
- C5 fails: drawdown worse than BTC hold, or any week losing more than 25% of W in BTC.
- Any liquidation or maintenance breach in the C6 stress weeks under the margin rule.
- Any single week with account USD loss below -15% (V2's worst-period threshold, applied per week).
- C1 fails (n < 100). This is not a rejection, but the idea cannot be called supported on this sample alone.

A pass here permits only a forward test at a fixed size, under V2's forward stop rules. It does not permit live trading.

## 7. Self-check plan (phase 2; not yet written)

Each check is an assert-style function run before any return is computed:
- `check_cutoff`: max trade timestamp < 2026-12-01 00:00 UTC.
- `check_manifest`: recompute sha256 for every file; zero mismatches against MANIFEST.sha256.
- `check_counts`: sum of kept_prints in weeks.jsonl equals the data rows in trade CSVs (90,290 now); raw >= kept for every week.
- `check_alignment`: each kept row's expiry equals its week's weekly or monthly target; |strike / index_median - 1| <= 0.10.
- `check_atm_legs`: both ATM weekly legs present in every traded week; fail loudly if not.
- `check_inverse_payoff`: unit test. Short 0.5 straddle at S_T = K gives payoff 0; at S_T = 0.9 K gives known BTC values by hand.
- `check_premium`: 0 < ATM straddle premium (BTC) < 0.2.
- `check_fees`: each fee <= 12.5% of its leg price.
- `check_haircut`: sale fill equals (1 - h) x premium to 1e-12.
- `check_settlement_join`: every hold's expiry date has a delivery price; the 2026-11-27 hold is excluded.
- `check_seed`: permutation and bootstrap seeds recorded in the output.

## 8. Open risks

1. Source gap: no pre-2024-11 option data, so the V2 window cannot be tested.
2. Overlap: the only available window overlaps the BVOL period V2 used.
3. Short sample and low power (section 4).
4. Prints, not quotes. The haircut is a stated assumption.
5. Margin, settlement fee and liquidation rules are assumptions to verify before phase 2.
6. Intra-week path is proxied from spot hourly data, not from Deribit.
7. Settlement prices come from the www host, not the history host.

## Amendment 2026-12-23, before any result
A1 C4 is removed. Permuting payoffs across weeks keeps the total premium and the total payoff, so it cannot test whether premium exceeds payoff; it would reject a real premium about half the time. C3 (block bootstrap of the mean) remains the significance test.
A2 "Listed weekly strike" is read from the strikes that printed in the window (either leg); the nearest one to the median index is used and a week without both legs at it is not traded.
