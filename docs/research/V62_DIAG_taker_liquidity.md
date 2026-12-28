# V62_DIAG: where the V42 taker-share return comes from (liquidity, impact, concentration)

**Post-hoc diagnostic. Not a new rule, not a confirmation, no pass role.** It re-cuts the positions of V42 `C_W28_K10_s+` (frozen as F17) after V42 was run. Nothing was selected, tuned or re-ranked. Gate G stays 0.

Runner: `scratchpad/strategy_bt/harness/V62_taker_liquidity.py` (imports `V42_taker.py` unchanged, same schedule and accounting). Output: `trading_data/cache/v62_diag/results.json`, name-week table `v62_name_weeks.csv`, log `run.log`. Server only.
TRAIN only: `V42.load_archive` keeps archive months <= 2023-10, filtered by file name before any read. 5,453 files, data max 2023-10-31. No holdout read, no registry write, no AWS, no paid data.

## Reproduction (V42 numbers, 10 bp next open, funding included)
| | H1 | H2 |
|---|---|---|
| 10 bp | 165.8% (match) | 47.1% (match) |
| 20 bp | 155.2% (match) | 40.2% (match) |

192 rebalances, 1,752 non-zero trades.

## (a) PnL by liquidity, by leg, by name
Liquidity = 30-day median daily quote volume at the decision date (the V42 PIT ranking measure), entry at next open. Values are additive sums of name-week PnL in % of equity, net of 10 bp and funding, held name-weeks only (exit costs of -4.3 pp are excluded here). Additive sums do not compound, so they do not sum to the compounded return.

Terciles, pooled over 3,720 held name-weeks: cut at $78.4M and $210.1M.

| bucket | H1 pp (n) | H2 pp (n) | full pp |
|---|---|---|---|
| T1 low (<$78M) | -1.4 (815) | -3.8 (425) | -5.3 |
| T2 mid ($78-210M) | +27.0 (436) | +36.3 (804) | +63.3 |
| T3 high (>$210M) | +80.4 (549) | +14.0 (691) | +94.4 |
| total | 106.0 | 46.4 | 152.4 |

Fixed dollar bands: `<1M` has 5 name-weeks (all H1, ignored); `1-10M` H1 -7.2 (n 180), H2 empty; `10-100M` H1 +1.5 (727), H2 +11.2 (648); `>=100M` H1 +112.2 (888), H2 +35.2 (1,272).

Legs (additive pp, by tercile T1 / T2 / T3):
- H1 long: +100.2 / +41.9 / +57.7 = +199.8. H1 short: -101.6 / -14.9 / +22.8 = -93.7.
- H2 long: +3.5 / -7.5 / -13.7 = -17.7. H2 short: -7.3 / +43.8 / +27.6 = +64.2.
- Funding (positive = received): H1 +7.9 pp, H2 +13.6 pp.

Per name (held, full period): top contributors DOGE +31.7, ETH +14.5, TRB +12.7, LINK +12.5, DYDX +11.9. Bottom: LUNA -15.5, XRP -8.5, MKR -8.4, AAVE -8.2, BCH -7.9. Full table in `v62_name_weeks.csv`.

## (b) Size-dependent impact
Model (same functional form as V50 Q3): per trade, cost = |dw| x Y x sigma x sqrt(Q / V), Q = account x |dw| in USD, V = 30-day median daily quote volume, sigma = std of 30 daily log returns, both at the decision date. Cost is charged once at the rebalance (one-way), on top of V42's fee and funding.

Calibration to V50 (same trades): daily proxy drag vs V50 published drag, %/yr (H1 / H2):
- 10k: 0.53 / 0.32 vs V50 0.56 / 0.33
- 100k: 1.69 / 1.01 vs 1.76 / 1.04
- 1m: 5.34 / 3.19 vs 5.57 / 3.30
- Mean price impact (bp, priced trades): proxy 1.7 / 5.5 / 17.2 vs V50 1.8 / 5.7 / 17.9 (10k / 100k / 1m)
- Ratio V50 / proxy is 1.03-1.05 in all six cells. Geometric mean Y_cal = 1.04. Y = 1.0 is V50's stated coefficient, so Y_cal is almost 1.

Net compounded return (%, impact at Y_cal):

| account | H1 | H2 | full |
|---|---|---|---|
| no impact (fee + funding) | 165.8 | 47.1 | 291.0 |
| 10k | 163.1 | 46.2 | 284.7 |
| 100k | 157.4 | 44.3 | 271.4 |
| 1m | 140.0 | 38.5 | 232.3 |

At 1m the book keeps about 84% of the H1 compounded return and about 82% of H2 under this model. Impact is largest in the low-liquidity bucket: at 1m it costs -6.0 pp additive in T1, -2.3 in T2, -0.9 in T3. Net of impact at 1m, T1 is -11.3 pp, T2 +61.0, T3 +93.5 (all terciles). Participation is small at daily scale: max 0.08% / 0.76% / 7.6% of 30-day median volume at 10k / 100k / 1m, with no trade above 10%. V50's hourly-volume basis gives a much higher figure (7.2% of 1m trades above 10%), so the daily proxy is less conservative on participation.

**Weakness of the impact model (read this before using the numbers):**
- The square-root law with Y = 1 is a stated coefficient, not an estimate from fills. Agreement with V50 (3-5%) shows the daily proxy matches V50's own model. It does not validate Y against real fills.
- Daily proxy: sigma and volume are 30-day trailing daily figures. Intraday shape, fill-window timing and the first-hour path are not modelled. V50 Q1 found first-hour fill costs of about 2.4 bp trade-weighted (p90 148 bp), which are not in this net return.
- Temporary impact only, one print at the open. No spread, no order-book depth, no permanent impact, no capacity feedback. Account size is held fixed in USD.
- Trailing sigma under-reacts to regime breaks (DOGE, Jan 2021), which is where most of the H1 PnL sits.
- Impact scales with sqrt(account), so 10m would be roughly 3.2x the 1m drag under this model. This is a scaling statement, not a run.

## (c) Concentration
Top 10 held name-weeks (additive net, 10 bp, funding included):
- H1: 64.4 pp of 106.0 (61%). Top name-week alone is DOGE 2021-01-24 long (30d median $23M) at +19.8 pp. All 10 of the top H1 name-weeks are longs.
- H2: 29.1 pp of 46.4 (63%). Top name-week is WAVES 2022-05-29 long (+4.3 pp). TRB appears 4 times in the top 10. Two shorts (IDUSDT 2023-06-04, GALAUSDT 2022-01-16).
- Full period: 65.0 pp of 152.4 (43%). Removing those 10 name-weeks leaves about 87 pp additive, roughly 42 pp of it in H1 and 17 pp in H2 (additive, not recomputed compounded).

## Reading
1. The return does not come from the illiquid tail. The lowest tercile is net about zero in both halves. Its H1 long (+100 pp) and short (-102 pp) legs offset each other. The gain comes from names above $78M, mostly above $100M.
2. The leg that carries the result changes by half. H1 is a long-leg result (+200 pp long, -94 pp short). H2 is a short-leg result (+64 pp short, -18 pp long). Dollar-neutral weights did not give PnL-neutral legs. Beta or market direction was not tested here.
3. The H1 number depends on a few name-weeks, DOGE in January 2021 above all.
4. Under the stated impact model, a 1m account keeps about 84% (H1) and 82% (H2) of the frictionless return. 10k and 100k lose under 2% of the H1 return. The model is weak in the tails (see the list above), so treat 1m as an upper bound on what the impact model allows, not a capacity estimate.

Not done: no rule change, no new variant, no holdout, no offset or universe re-run, no V50 fill-timing overlay (V50 Q1 costs not added). Next step, if any, needs a new prereg.

## Corrections after audit V65 (2026-12-28)
- Removing the top 10 name-weeks leaves 45.3 / 42.1 pp (H1 / H2); "42 / 17" was 10 removed from each half separately.
- "10k and 100k lose under 2% of H1 return" holds for 10k only; 100k loses about 5% (165.8% to 157.4%).
- Tercile cuts used the whole period. Cut at each decision date, the low tercile is -27.7 pp in H1 and H2 is not concentrated in high liquidity.
- Scaling order size with account growth at 1m gives 214% (p 0.0084), not 232%.
