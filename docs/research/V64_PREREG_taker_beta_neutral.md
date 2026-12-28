# V64_PREREG_taker_beta_neutral: F17 names with beta-neutral leg sizing (TRAIN only)

Status: frozen before any V64 run. Written 2026-12-28 on the server (/home/noroot/CODE/Coin_Trade). One variant only. No AWS, no paid data, no Codex, no registry write, no holdout read. Any change after this commit is a new lane.
Motivation: docs/research/V62_DIAG_taker_liquidity.md, reading 2: the V42 C_W28_K10_s+ legs flip between halves (H1 long-led, H2 short-led), so the book may carry market beta.

## 0. Registry check (2026-12-28, docs/research/registry.jsonl, 451 rows)
- Taker-share rows (#31, #32, #61, #107, #159, #264, #330, V42 entry) use no beta sizing. No duplicate.
- #437 (V49) used equal-weight dollar-neutral sleeves. Its V33 beta-neutral reference is not a clean test: V49_RESULT says its beta inputs reach 2023-11-05. This lane does not reuse V33.
- No prior run of this variant.

## 1. Data (same as V42_PREREG_taker sections 1 and 2)
- Universe: V25 non-crypto exclusion plus PIT top 45 by 30-day median quote volume (FSR.pit_mask, f12).
- Klines: binance_um_klines_1d_all archive. Columns: open, close, quote volume, taker buy quote volume. Monthly files with YYYY-MM <= 2023-10 only, chosen by file name before any read. BTCUSDT is read through the same loader (it is in the panel).
- Funding: v25 panel key F, rows after 2023-10-31 dropped. Data end 2023-10-31; last return day 2023-10-30.
- Halves: H1 = 2020-03-01..2021-12-31, H2 = 2022-01-01..2023-10-30 (return days). Truncation cells as in V42 (not part of this rule).

## 2. Selection (identical to V42 C_W28_K10_s+)
- Signal at close t: X = mean of s = taker buy quote / quote volume over the last 28 calendar days (all 28 required).
- Long the top K=10 by X, short the bottom K=10. Sign +1 only. Rebalance every 7 days from 2020-03-01.
- Fill lag L: 1 (next open) or 2 (one day later). Constant weights between rebalances. Funding and one-way fee as V42 (fee x sum |w_new - w_prev| at each effective rebalance). A name with a missing open contributes 0 (count recorded). If fewer than 20 valid names, hold zero.

## 3. The only change: beta-neutral leg sizes
- Beta_i,t = OLS slope of daily close-to-close returns of name i on BTCUSDT over the 90 calendar days ending at decision day t (inclusive). Uses data at or before t only. Needs at least 60 valid pairs; otherwise beta_i,t = 1.0 (count recorded).
- Each long name gets a/K, each short name gets b/K, with a + b = 1 (gross kept at 1, a, b >= 0).
- beta_L = mean Beta over the long names, beta_S = mean Beta over the short names.
- a = beta_S / (beta_L + beta_S), b = beta_L / (beta_L + beta_S). Ex-ante book beta = a*beta_L - b*beta_S = 0.
- Dollar net exposure a - b is not constrained. Dollar neutrality is intentionally dropped in this variant.
- If beta_L <= 0, beta_S <= 0, or beta_L + beta_S <= 0, hold zero at that rebalance (count recorded).
- Weights are set only at rebalance days, as in V42.

## 4. Cells and metrics
- Cells: fee in {10bp, 20bp} x fill L in {1, 2}, both halves. 8 cells.
- Baseline F17 = V42 C_W28_K10_s+ run through the same code path (equal weights, a = b = 0.5). The reproduction must match V42 results.json (10bp next open: H1 165.8%, H2 47.1%) before V64 is read.
- Per half and per cell: compounded net return; Sharpe = mean(daily net) / std(daily net) x sqrt(365) on the daily net series of that half; max drawdown = min over days of (equity / running peak - 1) on the compounded equity starting at 1.0 at the first day of the half.

## 5. Pass rule (primary cell only: 10bp, next-open fill, L=1)
V64 is called an improvement over F17 only if ALL hold:
1. H1: Sharpe(V64) > Sharpe(F17) AND maxDD(V64) > maxDD(F17) (shallower).
2. H2: Sharpe(V64) > Sharpe(F17) AND maxDD(V64) > maxDD(F17).
Both halves are required. One half is not enough.
The other 7 cells are reported and do not decide the rule.

A PASS on TRAIN is a screen-level result. It does not confirm anything without a forward window.

## 6. Realised beta (reported for both F17 and V64, all 8 cells)
- Regress each daily net return series on the BTCUSDT daily open-to-open return (O_{d+1}/O_d - 1) on the same days: slope, per H1, H2 and full period.
- Report the mean ex-ante book beta of V64 (a*beta_L - b*beta_S) over rebalance days as a diagnostic.

## 7. Outcome
- PASS: write docs/research/F21_PREREG_forward_taker_beta.md (forward window from 2027-01-03), frozen, same rule as F17 with the V64 sizing. No other change to F17.
- FAIL: report only. No F21. Gate G stays 0.
- Data from 2023-11-06 onward is not opened. The registry is not written by this lane.

## 8. Reporting
- Short, conclusion first: pass/fail, the primary-cell numbers for V64 and F17 (return, Sharpe, maxDD per half), realised betas, and the counts (symbols, missing opens, beta fallbacks, zero-hold rebalances, max data date <= 2023-10-31).
