# PREREG COIN L1 A3 (2026-12-23): delta-neutral BTC/ETH funding carry with a liquidation-safe collateral buffer, K <= 4 cells

Status: FROZEN before any run that reads prices, funding or marks. Any later change to rules, cells, windows, costs, thresholds or gates = new prereg. This file's sha256 is recorded in PREREG_COIN_L1_A3_20261223.sha256 before the first run.
Label: SCREEN-LEVEL on TRAIN-reused data (spot 2017-08..2023-10 and perp 2020-01..2023-10 were read by earlier rounds). A PASS is a candidate for a fresh-data prereg. It is NOT G and not evidence of beating buy&hold.

## 0. Prior trials and denominator (disclosed)
- A1 (carry band rule, 46 flips, cost-dominated): registry 362. A2 (BTC carry, K=1, 2x perp leverage, quarterly): registry 364; REJECT by G4 liquidation breach (41 days) on spot run-up days. A3 changes ONLY the leverage/collateral design and the funding alignment; it reuses the A2 idea and is NOT a fresh test of the same claim.
- XS chain (market-neutral cross-sectional carry, 17 names): v1 bb9459e8, v2 b76a867c, v3 90490aa2, v4a 926c239c, v4b aaa3c323; runs xs_002 VOID (NaN bug), xs_004 ABORTED (missing held data), xs_006 NULL (registry 367-370).
- Cumulative denominator: shared TrialLedger 7,263,586 cells (docs/research/DENOMINATORS.md, 2026-12-16) plus all L1 cells logged after that date (A1, A2, XS 16 cells x 3 attempts, L1 A3 4 cells). The number is recorded in the registry row for A3. Multiplicity inside this round is handled by the K-scaled threshold (section 6) and Holm (section 7).

## 1. Data (fixed)
- Source: trading_data/external/crypto/binance: spot_klines_1m/{BTCUSDT,ETHUSDT}, um_klines_1m/{BTCUSDT,ETHUSDT}, um_markPriceKlines_1m/{BTCUSDT,ETHUSDT}, um_fundingRate/{BTCUSDT,ETHUSDT} (calc_time = settlement time, last_funding_rate). Monthly parquet files only for months 2020-01..2023-10 (funding, perp, mark) and 2019-01..2023-10 (BTC spot, regime history only).
- Earliest UM perp and funding in this store is 2020-01 (no 2019-09 data exists in the store). Pre-2020 perp/funding is therefore NOT available and is not used.
- Daily bars (UTC): open = first 1m open of the day (00:00), close = last 1m close (23:59), high = max 1m high. Settlement records: the 00:00, 08:00, 16:00 UTC funding rates with the mark price open of the settlement minute.
- Windows: funding/perp lookback 2020-01-01; trading sample 2020-07-01..2023-10-31 (1,218 days; 2020-H2, 2021, 2022, 2023-Jan..Oct sub-years). Nothing after 2023-10-31 is read. The closed holdout (2023-11+) and sealed (2026-06+) are never opened. CONFIRM (2026-12-01+) and the 2026-12-16..21 extension are never opened.
- Cross-check: BTC daily close and funding rebuilt here must match the d1 panel (um_closes, um_funding over 2020-11..2023-10) to 1e-8 relative; mismatch = abort.
- QA (recorded, no strategy statistics): missing 1m minutes per series, count of settlements per day, mark-minute gaps. ETH inclusion rule: ETH is a sleeve only if, over 2020-07-01..2023-10-31, missing minutes <= 1% for spot, perp and mark, and exactly 3 settlements on >= 99% of days. Otherwise cells C3 and C4 are not run and K = 2.
- Gaps are NOT interpolated. A missing minute reduces the daily bar only if the bar has at least 1 minute; a day with no minutes = day missing = abort for any position held that day.

## 2. Structure and capital split (fixed)
- Long spot S (units u, notional X) and short USDT-M perp P (same units u). Delta-neutral: u_spot = u_perp = u.
- Perp collateral c = 1.2 x perp notional (perp leverage 1/c = 0.83x, i.e. below 1x notional). Capital per sleeve: spot X plus collateral 1.2X = 2.2X. So X = E_sleeve / 2.2.
- Return drag: funding is earned on X, so the return on equity is funding_yield x X/E = funding/2.2 (about 45% of notional yield). Cash earns 0 (no external yield assumed).
- Sleeves: C1 and C2 have one sleeve (BTC, E_sleeve = E). C3 and C4 have two sleeves (BTC and ETH, E_sleeve = E/2 each, re-split at each decision with no cost).

## 3. Rule (K <= 4 cells)
- Decision dates: 1 January, 1 April, 1 July, 1 October (UTC), i.e. 4 rolls per year (<= 4 per year). Robustness (section 8) shifts the schedule by a phase of 0..89 days.
- At decision date d, using data through the close of d-1 only:
  - Gate G_a(d): trailing 180-day mean of the daily funding sum (the sum of the 3 settlement rates of each day) over [d-180, d-1] is > theta.
  - If gate on: target units u = E_sleeve / (2.2 x S_open(d)) on spot and perp (short). If gate off: target 0 (flat).
- Cells (4, fixed):
  - C1: BTC, theta = 0.0001 per day (primary)
  - C2: BTC, theta = 0.0002 per day
  - C3: BTC + ETH sleeves, theta = 0.0001 each (only if ETH passes QA; otherwise not run)
  - C4: BTC + ETH sleeves, theta = 0.0002 each (only if ETH passes QA; otherwise not run)
- Cell count K = 4 (or 2 if ETH fails QA). No other grid point is run.

## 4. Execution, funding and costs (fixed)
- Base: fill at the open of day d (00:00 UTC) at S_open(d), P_open(d). Stress: fill at the open of day d+1 (1-day delay); days before the fill hold no position.
- Trade cost: 6 bp per unit traded per leg (base); 12 bp per leg (stress). Cost = fee x sum over legs of |du| x price. Booked on the fill day.
- Funding settlements (exact, no timing assumption): for each held position, each settlement s with calc_time t_s is credited if t_s is strictly after the fill time. Fill at 00:00 means the 00:00 settlement of the fill day is excluded; 08:00 and 16:00 of the fill day are included. Stress (delayed fill at 00:00 of d+1): settlements of day d are not held; all of day d+1's settlements after its 00:00 fill, i.e. 08:00 and 16:00, are included.
- Funding cash flow = last_funding_rate_s x u x mark_s (mark = mark price open of the settlement minute). Positive rate = the short receives.
- Basis and price P&L: over each day, spot P&L = u x (S_close - S_fill_ref), perp P&L = -u x (P_close - P_fill_ref), where the fill reference is the open of the fill day and the previous close for days after the fill.
- Equity: E_k = E_{k-1} + sum of P&L + funding - costs. Daily return r_k = E_k / E_{k-1} - 1. E starts at 1.0 on 2020-06-30.
- Cash earns 0. No leverage beyond the perp collateral rule.

## 5. Liquidation rule (perp short, explicit)
- Reference = perp fill price P_fill (open of the last fill). The breach test uses the daily perp high H_k: breach if H_k / P_fill - 1 >= c - 0.055 = 1.145 (c = 1.2 collateral; 0.005 maintenance; 0.05 safety). Under this rule a +100% price run does NOT liquidate (1.00 < 1.145).
- Any breach in a cell means that cell FAILS the no-liquidation gate. Breach count is reported.
- The collateral C = 1.2X is fixed between fills (no transfer from spot). Conservative, stated.

## 6. Claim threshold (K-scaled MDE, fixed)
- Base MDE for K=1 is 7.0%/yr (POWER_MDE_20261222 and A2 G1). For K cells the threshold is T(K) = 7.0% x z(0.05/K) / z(0.05), one-sided, normal quantiles.
  - K = 4: T = 7.0% x 2.2414 / 1.6449 = 9.54%/yr.
  - K = 2: T = 7.0% x 1.9600 / 1.6449 = 8.34%/yr.
- The threshold applies to the whole-sample annualized net return on E of the cell. No independence scaling by sqrt(K) is granted (funding is highly correlated across BTC and ETH), so the threshold is not reduced for pooling.

## 7. Gates (ALL must hold for a cell PASS)
- G1 (claim): whole-sample annualized net return on E >= T(K) (section 6).
- G2 (sub-years): positive annualized net return in each sub-year: 2020-07-01..2020-12-31, 2021, 2022, 2023-01-01..2023-10-31.
- G3 (drawdown): max drawdown of E over the whole sample >= -10%.
- G4 (liquidation): zero breaches (section 5).
- G5 (stress): whole-sample annualized net return under the stress set (12 bp, 1-day delay) > 0.
- G6 (significance): stationary bootstrap over days (Politis-Romano, mean block 20 days, B = 1,000,000 draws, seed 20261223), recentered on the observed mean, one-sided p for mean daily return > 0, Holm over the K cells, adjusted p <= 0.05.
- ROUND PASS = at least one cell passes G1 to G6. Otherwise the lane is closed NULL (no re-selection, no threshold changes).

## 8. Robustness (reported, NOT gates)
- Rolling start dates: all 365 sample start dates in 2020-07-01..2021-06-30 (trading truncated to the same end). Report distribution of the annualized net return and the share above T(K).
- All roll phases: 90 phases (decision schedule shifted by 0..89 days from 2020-07-01, 90-day spacing). Report distribution of the annualized net return.
- Leave-one-year-out: drop each year's days (2020-H2, 2021, 2022, 2023) and recompute the annualized net return on the remaining days.
- Regime profile (fixed BTC rule, from the L1 prereg): bull (close > SMA200 and 20-day slope > 0), bear (close < SMA200 and slope < 0), sideways otherwise. Per cell: days per label, sum of daily returns per label, label of day d-1 used for day d.
- Funding regime by year (BTC and ETH): mean and median of the daily funding sum, share of positive days, mean funding on gate-on days.

## 9. Self-tests (synthetic only, must pass BEFORE any real run)
- Closed form: one fixed pair (gate on at day 0, no roll), exact P&L, exact settlement set (fill at 00:00 excludes the 00:00 settlement), entry cost. Error <= 1e-9.
- Delayed-fill closed form: fill at day 1 open, no position on day 0. Error <= 1e-9.
- Liquidation threshold: breach iff H/P_fill - 1 >= 1.145. Test both sides of the boundary.
- Causality: all cells, 5 seeds, random cut per seed, garbage after the cut. Equity up to the cut identical.
- Oracle (planted edge, ONE attempt, 50 seeds): planted cell C1 with settlement funding mean 0.00025 (daily sum 0.00075, net about 12%/yr, about 1.26 x T(4)). Requirement: C1 passes G1 to G6 on >= 80% of seeds. Oracle synthetic prices: GBM daily vol 3% (BTC), basis noise 0.1%/day, intraday high from a Brownian bridge proxy.
- Null (50 seeds): zero-mean settlement funding noise (sd 0.00015 per settlement), same prices. Requirement: any-cell PASS rate <= 0.10.
- Failure of any self-test or of the oracle (one attempt) = the lane stops; no real result is produced.

## 10. Reporting
- JSON out/L1A3_results.json (all cells, gates, robustness, regime, funding-by-year, QA counts, ETH decision, data ranges, sha of this prereg and of the code). Registry row for A3 with the cumulative denominator. Report REPORT_COIN_L1_A3_20261223.md in the harness dir.
- If no cell passes: lane closed NULL; registry updated with each cell and all attempts.
- No CONFIRM, extension, holdout (2023-11+) or sealed data is read. The loader asserts the last file month is 2023-10 and the last row date is <= 2023-10-31.

## 11. Addendum 1 (data handling only; written after the data prep QA and BEFORE any strategy, oracle or real-run output)
- Funding calc_time carries a few-millisecond offset (e.g. 00:00:00.002). The settlement time is rounded to the nearest minute. Timing rules in section 4 apply to the rounded minute.
- Settlement mark: if the mark kline minute at the settlement is missing, the perp 1m OPEN of the same minute is used. Counts: BTC 24 of 4200 settlements, ETH 6 of 4200. This is a documented substitution, not interpolation (perp and mark are the same USDT-M contract).
- QA results (recorded): BTC spot missing minutes 2325 of 2,016,000 (0.12%), ETH 2326 (0.12%). Perp missing 0. Days with 3 settlements: 1400 of 1400 for both. Days with a partial spot bar keep the first open and last close available (no interpolation).
- ETH inclusion rule (section 1) therefore PASSES: K = 4 (cells C1-C4 run).
- Cross-check with the d1 panel (BTC, 2020-11-01..2023-10-31): perp daily close and daily funding sum match exactly (max diff 0.0).
- Sha256 of this file after this addendum is recorded in PREREG_COIN_L1_A3_20261223.sha256. The pre-addendum base is kept as PREREG_COIN_L1_A3_20261223_base.md.

## 12. Addendum 2 (written after L3 FIX on A3 review, BEFORE the oracle attempt and before any real-data strategy output; pre-addendum version kept as PREREG_COIN_L1_A3_20261223_add1.md)
- Roll-day funding crediting (the rule that section 4 left implicit). On a day when a position is switched at the open (a rebalance or a close), the OLD units are marked from the previous close to the open, and they are credited the 00:00 settlement of that day (they are still held at that instant). The NEW units are credited only settlements strictly after the open (08:00 and 16:00 of that day). No settlement is credited twice and none is skipped. Days without a switch credit all three settlements to the held units.
- Stress set uses the same rule with the one-day delay (section 4).
- Causality self-test (section 9) extended: after a random cut, the settlement rates and mark prices of every settlement on a day after the cut are replaced by random values, in addition to the price series and the daily funding sum. Five seeds, random cuts, all four cells. Equity up to the cut must be identical.
- Memory cap (engine only, no rule change): bootstrap chunks of 2,000 draws and a worker pool of at most os.cpu_count() workers.
- Label: all results are SCREEN-LEVEL. The K-scaled threshold and Holm are over this round's K cells. The cumulative ledger in section 0 is disclosed, not applied as a correction.
