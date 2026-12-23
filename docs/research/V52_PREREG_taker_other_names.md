# V52_PREREG_taker_other_names: V42 taker-share rule on liquidity bands 46-100 and 101-200 (TRAIN only)

Status: frozen before any V52 run. Written 2026-12-24 on the server (noroot@100.67.12.32, /home/noroot/CODE/Coin_Trade). No AWS, no paid data, no Codex, no registry write, no containers. Any change after this commit is a new lane.
Runner (frozen before first run): scratchpad/strategy_bt/harness/V52_taker_bands.py. It imports V42_taker.py unchanged. Output: trading_data/cache/v52_train/results.json.
Parent: docs/research/V42_PREREG_taker.md and docs/research/V42_RESULT.md (config C_W28_K10_s+ passed the V42 screen on PIT top 45).

## 0. Purpose and limits
V42 traded only the PIT top 45 by 30-day median quote volume. V52 runs the same fixed rule on names V42 never traded: PIT ranks 46-100 (band B1) and 101-200 (band B2). It is partly independent: the names differ, but the period (2020-03..2023-10) and the data are the same as V42. It is not a holdout. A pass is screen-level only.

## 1. Data
- Universe: the V42 universe. USDT-M perpetuals with at least one archive monthly file dated <= 2023-10 that pass RO.why_excluded, which gives 232 names, and the f12 exclusion (FSR.excluded, level f12) applied inside the ranking, which gives 231 eligible names. Delisted names are included, since they are in the archive. Assert: universe is a subset of the V42 panel keep set.
- Klines: archive monthly zips trading_data/external/crypto/binance_um_klines_1d_all/zip. Files are filtered by name to YYYY-MM <= 2023-10 before any read. Columns: open, close, quote volume, taker buy quote volume. Aggressive-buy share s = taker buy quote / quote volume.
- Funding: daily sum of 8h prints from the v25 panel key F (V42 convention, missing = 0), rows after 2023-10-31 dropped. The raw binance_um_funding_all path is needed only for names not in the panel. Assert: no band name is outside the panel, so the raw path is not used.
- End: 2023-10-31. Last return day 2023-10-30. Halves H1 = 2020-03-01..2021-12-31 and H2 = 2022-01-01..2023-10-30 (V42 windows).
- No file or row dated 2023-11-06 or later is opened. Assert max data date <= 2023-10-31.

## 2. Ranking and bands (fixed)
- Rank each day t on 30-day median quote volume over the eligible names, causal, with at least 30 bars (the FSR.pit_mask rule, level f12). Rank 1 = highest.
- B1 = ranks 46-100. B2 = ranks 101-200. Control = ranks 1-45 (V42 universe).
- Assert: the control mask equals FSR.pit_mask(C, Q, 'f12') exactly.

## 3. Rule (fixed, identical to V42 C_W28_K10_s+)
- Signal at close t: X = mean of s over the last 28 calendar days (all 28 required).
- Rebalance every 7 days on dates with (t - 2020-03-01) divisible by 7. Single offset.
- Within the band at t: long the top K=10 by X, short the bottom K=10. Equal weight, long +0.5 total, short -0.5 total. If fewer than 20 names in the band have valid X, the target is flat.
- Fill lag: next open (L=1) and one day later (L=2). Weights are constant between rebalances.
- Daily return and funding as in V42 (missing open contributes 0 and is counted).
- Cost: one-way fee per unit traded, 10bp and 20bp (pass rule), and 30bp (reported only). Net = gross + funding - cost.

## 4. Pass rule (decided before the run, on band B1 only)
PASS iff both hold:
(a) Net compounded return > 0 in H1 and in H2, at 10bp and at 20bp, for both fills (next open and one day later). That is 8 cells.
(b) One-sided block t-test (V42 block_test: 7-day blocks over 2020-03-01..2023-10-30, net at 10bp next open) has p < 0.05. This is unadjusted because the config and band are fixed.
B2, the control, and 30bp do not enter the rule. They are reported.

## 5. Controls and reporting
- Control check: band 1-45 at 10bp next open should reproduce V42 C_W28_K10_s+ (H1 about 165.8%, H2 about 47.1%, block p about 0.0026). A mismatch means a harness bug, not a result.
- Report for B1, B2, and the control: the 8 cells, the 30bp cells, block p, active days (days with a nonzero book in the full period, per fill), the number of flat rebalances, mean valid names per rebalance, missing opens, gross and funding sums.
- Report max data date, files opened, and the number of universe names.
- A zero-pass result is an expected outcome. A PASS is screen-level only and needs a fresh pre-registered confirmation lane before it counts. Gate G stays 0.
