# V45 preregistration: Binance USD-M metrics (open interest, top-trader long/short) cross-section

Status: written before any strategy result was computed. Data access so far: panel.pkl (O, C, Q, F) and the metrics archive download only. No PnL, no signal statistics were computed before this document.

## 1. Scope and data

- Panel: `trading_data/cache/v25_train/panel.pkl` keys O (daily open), C, Q (daily quote volume), F (daily funding sum, positive = longs pay). Panel ends 2023-11-05; this study uses data strictly before 2023-11-06.
- New source: Binance Public Data `futures/um/daily/metrics`, one zip per symbol-day (288 five-minute rows). Downloaded only for symbol-days that are in the point-in-time universe on signal day t or are the t-7 lookback of such a row. Files dated after 2023-10-31 are never requested. Stored under `trading_data/external/crypto/binance_um_metrics_train/` with `MANIFEST.csv` (status, bytes, sha256, url per file). No HTTP 403/429 was allowed to be worked around; the downloader stops on either.
- Metrics coverage starts 2021-12-01. Files before that date are not requested.
- Span: signal days t from 2021-12-08 (first day with a t-7 lookback) to 2023-10-31 (693 days).
- Halves split at 2022-09-30: H1 = signal days 2021-12-08..2022-09-30; H2 = 2022-10-01..2023-10-31.

## 2. Universe (point-in-time)

- On signal day t, rank symbols by the 30-day rolling median of Q ending at t (min 30 observations). Universe = top 45.
- A symbol-day with a missing or invalid metric is excluded from that day's ranking. Falls back to flat when fewer than 2K valid names exist.

## 3. Metric definitions (computed at close of day t)

Quality rules from the 2026-11-19 metrics audit: keep rows whose create_time falls inside the file's UTC date, keep only five-minute-grid timestamps (seconds 0, minute divisible by 5), dedupe by create_time keeping the first row. A file with fewer than 200 valid rows is a missing signal.

- OIV_t = sum_open_interest_value at the last valid row of day t.
- S1 `oi7`: ln(OIV_t / OIV_{t-7}).
- S2 `oivol`: ln(OIV_t / Q_t).
- S3 `tls`: ln(mean over valid rows of day t of sum_toptrader_long_short_ratio).

## 4. Portfolio and returns

- Score = sign x signal, with sign +1 (momentum) or -1 (contrarian).
- Long the top K by score, short the bottom K. Weights +0.5/K and -0.5/K, dollar neutral, gross 1.
- Fill lag L in {1, 2}: entry at open of f = t+L, exit at open of f+1 (one-day hold, rebalanced daily).
- Gross return on day f: sum_i w_i (O_i[f+1] / O_i[f] - 1).
- Funding on day f: minus sum_i w_i F_i[f] (F = daily funding sum, positive = longs pay).
- Cost: each day one entry and one exit at full gross, so cost = 2 x c x 1 per day, with c one-way in {10bp, 20bp}. This is a deliberately conservative reading of "one way" for a daily-rebalanced one-day hold.
- Net daily return = gross - funding - cost.

## 5. The 12 configurations

signal in {S1 oi7, S2 oivol, S3 tls} x sign in {+1, -1} x K in {5, 9} = 12 configs. Nothing else is tested. Each config is evaluated in 4 fill/cost cells: L in {1,2} x c in {10bp, 20bp}.

## 6. Pass rule (all must hold for a config to pass)

- P1 Sign: mean daily net return is positive in H1 AND H2, in all 4 cells (both costs, both fills), i.e. 8 half-cells.
- P2 Bonferroni: the full-span t-statistic of the primary cell (L=1, c=20bp) is at least the one-sided z for alpha = 0.05/12, i.e. z = Phi^-1(1 - 0.05/12) (about 2.64).
- P3 Neighbours: neighbourhood = the config and the other K value of the same signal and sign (2 members). At least 70% of the members (i.e. both) must satisfy P1.
- P4 Truncation: the primary cell remains positive in H1 and H2 after dropping the first 60 and last 61 signal days of the span (2021-12-08..2022-02-05 and 2023-09-01..2023-10-31).

A config that fails any rule is REJECT. A config that passes all four is CANDIDATE only, and still requires a fresh pre-registration before any further use. Nothing in this study is a live or forward result.

## 7. Prior work checked

- docs/research/registry.jsonl: OI-based rules were rejected before (rows 157, 160, 161 RB1000-COINA OI rules; row 275 NEWI-03 OI crash rebound), and the Z45 and CR-SPOTFLOW rows used taker flow, not these metrics.
- docs/research/binance-um-metrics-snapshot-audit-2026-11-19.md: metrics files have off-grid timestamps and boundary duplicates on some symbols (for example AERGOUSDT), so the quality rules in section 3 apply.

## 8. Outputs

- Runner: `scratchpad/strategy_bt/harness/V45_oi.py`
- Results: `trading_data/cache/v45_train/results.json`
- Result note: `docs/research/V45_RESULT.md`
