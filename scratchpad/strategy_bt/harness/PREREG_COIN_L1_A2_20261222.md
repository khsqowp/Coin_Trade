# PREREG COIN L1 A2 (2026-12-22): one fixed low-turnover delta-neutral funding-carry rule, K=1

Status: FROZEN before any real-data read. Supersedes nothing. The earlier prereg (76be5fe2...c3278, BLOCKED) and
A1 (7c4936e5...1252a, REJECT by cost churn) stay on record.
Label: SCREEN-LEVEL on TRAIN-reused data. Judged on its own absolute net return, regime profile and drawdown, NOT vs
directional buy&hold. A PASS is a carry-sleeve candidate for a future fresh-data prereg. It is not G, and it is not
evidence of beating buy&hold.

## 0. Basis for K=1 and the claim
- L3b: carry is the only claim type with a plausible MDE (~7%/yr at K=1, 3 years BTC).
- A1 showed a 46-flip rule loses to costs. A2 has at most 4 decision dates per year, so rolls are <= 4/yr.
- The in-sample gross funding (+14.7%/yr, 2020-11..2023-10) is a regime fact, not an edge. A2 reports whether it persists.

## 1. Data (fixed)
- Daily panel `trading_data/d1_daily_panels_20261206.npz`: `um_closes` (BTCUSDT perp), `spot_closes` (BTCUSDT spot),
  `um_funding` (BTCUSDT daily funding, sum of the three UTC settlements of that day), date axes `um_index_ms`,
  `spot_index_ms`. Dates by UTC day. Rows dated 2023-11-01 are excluded (settlement row).
- Window: 2020-11-01..2023-10-31 (TRAIN reuse). The rule only trades from 2021-04-01, because a 90-day trailing window needs
  2021-01-01..2021-03-31 history inside the sample. Sub-years: S1 = 2021-04-01..2021-12-31, S2 = 2022, S3 = 2023-01-01..2023-10-31.
  Note: the 2020-11..2021-03 period is not evaluated (the in-sample "+14.7%/yr" figure includes it).
- Not read: CONFIRM (2026-12-01+), the 2026-12-16..21 extension, 2023-11-01 onward, sealed (2026-06-01+).
- DEV tick (2026-10-28..11-30): used ONLY for the settlement-timing verification in section 2. No rule evaluation there.

## 2. Funding timestamp alignment (explicit)
- Verified on the DEV tick funding events (`tick_bars_20261216/funding/funding_events.parquet`, BTCUSDT, DEV rows only):
  settlement time = the value of `next_funding_ts` when it changes; the rate settled is the last `funding_rate` before that
  change. The check (run in section 6) asserts settlements fall on 00:00, 08:00, 16:00 UTC, and reports the rate-jump timing.
- Consequence for the daily bar: all three settlements of UTC day D fall inside bar D. A position filled at the open of day D
  (00:00 UTC) is exposed to the 08:00 and 16:00 settlements of D for certain. The 00:00 settlement is at the fill instant,
  so it is excluded for the entry day (conservative). Entry-day funding weight g = 2/3 (see section 3).
- The d1 `um_funding` is treated as the day-D sum of the three settlements. This cannot be checked on TRAIN (no per-settlement
  series). It is checked only by magnitude (median 0.00025/day, consistent with 3 x 0.008%). This is a stated caveat.

## 3. Rule (K=1, no grid)
- Decision dates: 1 January, 1 April, 1 July, 1 October (UTC), from 2021-04-01 to 2023-10-01 (11 dates, about 4 per year).
  Between decision dates nothing changes; no intraperiod trading except the daily hedge drift (section 4).
- At decision date q: F_q = mean of um_funding over the 90 days ending the day before q.
  Active_q = (F_q > 0). If Active_q, the pair is held until the next decision date. If not, the book is held in cash.
- Pair: long spot BTC (u units), short BTC perp (u units). Perp leverage cap = 2x: collateral = u * P_perp / 2,
  so u = E / (S + P/2) at the rebalance (S = spot close, P = perp close, E = equity), where E is the book's equity.
- Rolls (position changes at decision dates) <= 4 per year by construction.

## 4. Book, P&L and costs (fixed)
- Units u are fixed between decision dates. Daily equity:
  E_k = E_{k-1} + u * (S_k - S_{k-1}) - u * (P_k - P_{k-1}) + g_k * u * P_k * f_k - cost_k.
  The basis PnL is inside (S - P). f_k = um_funding_k (short perp receives when positive). g_k = 2/3 on the entry day, 1 else.
- Cost: 6 bp per unit traded per leg (base). Entry (flat to active): 6bp x u*(S + P). Exit (active to flat): same.
  Active-to-active rebalance: 6bp x |u_new - u| x (S + P). Stress: 12bp per leg, and g_k = 0 on the entry day.
- Daily returns r_k = E_k / E_{k-1} - 1. Cash earns 0.
- Hedge drift: u is not re-hedged daily. The quarterly rebalance is the only hedge trade. This is a stated simplification.

## 5. Liquidation buffer (perp leg, explicit)
- Perp leverage cap 2x (collateral = 50% of notional). Maintenance margin 0.5%.
- Reference price = perp close at the last rebalance. Breach if P_k / P_ref - 1 >= 0.45 (cap-implied liquidation at +50% less
  0.5% maintenance margin, with a 5% safety margin). Any breach = FAIL (section 7 G4).

## 6. Metrics and gates (fixed, K=1)
- Annualized net return per sub-year: (E_end/E_start)^(365.25/days) - 1, for S1, S2, S3, and for the whole sample.
- Max drawdown of E over the whole sample (from the running peak). Also reported per sub-year.
- Regime profile: each day labelled by the BTC spot rule (SMA200, 20-day slope, label at day k-1). Net return by label, days in each label.
- Funding regime by calendar year: mean, median and share of positive days of um_funding; mean funding on active days.
- Absolute claim, the only success test:
  - G1: whole-sample annualized net return >= 7.0%/yr (MDE from A1's synthetic power: 0.02%/day, about 7%/yr).
  - G2: annualized net return > 0 in each of S1, S2, S3 (positive in each sub-year).
  - G3: max drawdown of E >= -10%.
  - G4: no liquidation-buffer breach (section 5).
  - G5 (stress): whole-sample annualized net return under stress >= 7.0%/yr.
- Round PASS = G1 and G2 and G3 and G4 and G5. Otherwise FAIL (screen-level NULL). No re-selection after results.
- Not a gate: any comparison with buy&hold, any bull or bear return target.

## 7. Failure criteria (explicit)
- Any of G1-G5 fails -> FAIL. Thresholds fixed here.
- If the DEV timing check (section 2) fails its assertions (settlements not on 00/08/16 UTC), the result is UNVERIFIED and not
  reported as PASS, even if G1-G5 pass.

## 8. Reporting
- JSON `trading_data/L1A2_carry_20261222.json`; registry entry (track coin, phase L1-A2); report `REPORT_COIN_L1_A2_20261222.md`
  in the harness dir; path-specific commit; no CONFIRM, extension, holdout, or sealed reads.
