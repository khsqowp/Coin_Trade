# Z63 preregistration (2026-12-15)

Frozen before any Z63 strategy result is computed. Lane: local server only, no AWS, no Codex, no paid data, no approval tokens. Holdout (coin > 2023-11-06, US/KR > 2018-10-26, sealed >= 2026-06-01) is never opened. G pass count stays 0.

## Purpose

Independent confirmation of the Z41 intraday family on spot hourly data over 2017-08 to 2019-12. Z41 was rejected on TRAIN (0/33, Binance USDT-M perpetual 1-minute data, 2020-11-01..2023-10-31). Z41 cells are not re-searched here: a fixed top-20 subset is carried forward.

## Selection rule (from Z41 TRAIN output only, never window A)

Inputs: `trading_data/cache/z41_20261214/train_verdict.json` (sha256 5c1f728648a153ea3cf3cfd74367b37617e168c76609711bf92939c22fe261c1) and `trading_data/cache/z41_20261214/trial_ledger.json` (sha256 c46914915965c2180cba2ac0bb2672fe687eba258a3153a9f68a13fa97a075b5).

For each of the 33 Z41 cells:
- n_pass = number of TRAIN checks equal to true among the nine keys in `checks` of `train_verdict.json`.
- p_raw = `metrics.p` of the trial-ledger row with key `["train","full",6,0,cell]`.

Rank by (-n_pass, p_raw ascending, cell label ascending). K = 20 = the first 20 cells. The code asserts that the derived list equals the pinned list below, in order:

1. vol 24 0.75 True
2. weekday 1
3. vol 24 1.25 True
4. weekday 5
5. weekday 4
6. weekday 6
7. lag -1 4
8. weekday 2
9. hour 20
10. lag -1 3
11. weekday 0
12. weekday 3
13. lag 1 4
14. hour 4
15. lag -1 2
16. lag 1 3
17. vol 24 1.25 False
18. hour 12
19. lag 1 2
20. hour 16

No cell is dropped or replaced after results. Family K = 20. Funding-clock cells are not selected (spot has no funding).

## Cell definitions (unchanged from Z41, applied to hourly bars)

Let bar i be the UTC hour starting at time t_i. Let open_i be its open. Let prevclose_i be the close of bar i-1. Every decision at bar i uses only information from bars up to i-1 (prevclose and earlier). The fill is at open_i. Holding runs from open_i to open_{i+1}.

- hour h (4-hour block, h in {0,4,8,...} as in Z41): long, equal weight over available members, active when floor(hour_i/4) == floor(h/4).
- weekday d: long, equal weight over available members, active when weekday(t_i) == d (Monday = 0).
- lag (direction s in {+1,-1}, hours k): BTC prevclose log return r_BTC over the last completed bar. Trigger when s * expm1(r_BTC) >= 0.005. Active for k bars including the current one. Weight equal over available alt members (all members except BTC).
- vol (fast window f in {6,24}, threshold th in {0.75,1.25}, high flag): per-symbol ratio = sqrt(mean_f(r^2) / mean_168(r^2)) on prevclose log returns r. Active if ratio > th (high) or ratio < th (low). Equal weight over the active available members.

## Universe and data

- Universe: the Z41 fixed five-symbol set BTCUSDT, ETHUSDT, BCHUSDT, LTCUSDT, XRPUSDT. Source: Binance Vision spot klines 1h monthly ZIPs. Reuse `archive()` in `z60_run.py` (raw manifest sha256 for pre-2020, `.CHECKSUM` verification for 2020+). Existing files under `trading_data/external/binance_vision_2017_2019/hourly/` are reused; missing files are fetched only if absent. No paid data.
- Window A (primary): bars 2017-08-17 00:00 UTC to 2019-12-31 23:00 UTC.
- Window B (reference only, previously used by Z41 early and Z60): 2020-01-02 00:00 to 2020-10-31 23:00 UTC. Bar 2020-01-01 23:00 is used only as prevclose and earns no return.
- Listing-aware membership (spot adaptation, a deliberate deviation from Z41 common-fill): a symbol is available from its first hourly open. Before listing it has zero weight and the sleeve is in cash. Cells use only available members. A cell with no available member holds cash. Any missing hourly bar for a listed symbol inside the window aborts the run (data insufficient, no imputation). The run reports first-bar dates.
- Funding: spot has no funding. Funding flows are zero.

## Execution and cost

- Decision at bar i from information through bar i-1. Fill at open_i. Delay scenario: target shifted by one additional bar.
- Cost: one-way 6 bp on traded notional, as in Z41. Scenarios: 6 bp base, 12 bp stress. Entry and final liquidation are charged. Turnover is measured in equity units against pre-trade equity, with the fixed-point iteration used in Z41.
- Hold semantics: a bar with no trade keeps drifted weights with zero turnover. Target bars trade to target.
- Cash earns zero.

## Benchmarks (same axis and same costs as the scenario being compared)

- btc: 100% BTCUSDT spot, rebalanced each bar (costs only on entry and exit).
- btc_cash: 50% BTC, 50% cash, rebalanced each bar.
- ew_daily: equal weight over the available members of the five-symbol set. Reset to equal weights at the first bar of each UTC day (00:00) and hold drifted weights between resets. This replaces Z41's hourly-rebalanced equal benchmark, per the Z63 task definition.

## Scenarios

For window A and reference window B, each run uses: (full, 6 bp, delay 0), (full, 12 bp, delay 0), (full, 6 bp, delay 1 h), (group a = ETH+LTC, 6 bp, delay 0), (group b = BCH+XRP, 6 bp, delay 0). Each window: 20 cells + 3 benchmarks, 5 scenarios, 115 cells. Both windows: 230 cells.

## Statistics and verdict (window A only; B is reference)

- Daily log excess (UTC daily sums). p-value: one-sided Newey-West HAC with 14 lags, normal approximation, as in Z41. Per cell p = max over the three benchmarks.
- Holm adjustment within K = 20 family. Cumulative Bonferroni denominators reported for 4,327,751 and 5,205,418 (reported, not used for pass/fail).
- A cell is CONFIRMED only if all of the following hold:
  1. Same-sign net-of-cost advantage: full-period 6 bp net excess log return is positive versus each of btc, btc_cash and ew_daily.
  2. Half-split consistency: both time halves of the window are positive versus all three benchmarks.
  3. Symbol halves: group a and group b both positive versus all three benchmarks (full period, 6 bp).
  4. Year concentration: largest positive contribution year is at most 70% of the positive BTC-excess total, and BTC excess without that year is positive.
  5. Stress: 12 bp full net is positive and positive versus all three benchmarks.
  6. Delay: 1-hour delay full net is positive and positive versus all three benchmarks.
  7. Holm p at K = 20 is at most 0.05.
- Also reported descriptively: direction replication (sign of window A 6 bp full excess versus BTC compared with sign of TRAIN full excess versus BTC, per cell). Not a pass criterion.
- Window B: reported with the same criteria, marked REFERENCE. It does not affect the verdict.
- Pass count reported. G pass count = 0.

## Required tests

- Unit tests: family and selection pin; no-look-ahead (changing open_i or closes at and after bar i does not change target_i); cost monotonicity; hand-computed toy path with entry and exit cost; listing-aware zero-weight before listing; daily EW reset and hold behaviour.
- Mutation tests (each must be detected by a test assertion): (a) cost removed, (b) same-bar fill (signal uses bar i's own close), (c) sign flip of the lag direction.

## Deviations from Z41 (declared before results)

1. Hourly spot bars instead of 1-minute perpetual bars with 1-minute fills (fill at open of the bar).
2. No funding (spot), so funding_clock cells are dropped.
3. Listing-aware membership instead of Z41 common-fill, because XRP lists in 2018-05 and LTC/BCH in 2017-12.
4. Benchmark ew_daily (daily reset) instead of Z41's hourly-rebalanced equal benchmark.
5. Survivorship: the five symbols are current survivors. This biases results upward and is a limitation.
6. Shared TrialLedger is not used. A local JSON ledger of cell IDs is kept under `trading_data/cache/z63_20261215/`.

## Limits stated in advance

- Survivorship bias and spot-versus-perpetual difference (both above).
- Window A was already read by Z60 (a different Z46 family, 0/40 pass on this same span). Window A is therefore not a fresh market sample for this family; it is an independent run of Z41 cells on data that Z60 also used.
- Window B was read by Z41 (early) and Z60 (reference). It is reference only.
- A confirmation under these limits is not an admission to G.
