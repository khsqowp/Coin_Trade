# M6 RESULT: cross-sectional ML ranking on USDT-M perps (TRAIN only)

Verdict: **REJECT** (2 of 5 criteria fail). Prereg `M6_PREREG_ml_xs.md` (amendments A1, A2 written before any result).
Run: AWS ap-northeast-2, c7i.16xlarge, i-01cb577bfff8aeda7, 2026-12-27 19:21..21:15 KST, 200 refit-null replicates. A first instance (i-083e974023a9e7f83) ran with 1 worker because `nproc` honours OMP_NUM_THREADS; it was terminated after about 16 minutes with no result and relaunched. All 17 regions: no instance, spot request or volume left.
Outputs: `trading_data/cache/m6/aws/`, S3 `z12/m6_20261227/results2/`.

## Criteria (test window 2021-01..2023-10, 1,033 days)
| # | Criterion | Result |
|---|---|---|
| c1 | compounded net > 0 both halves, 10 and 20bp | FAIL (H1 +108% / H2 +3.1% at 10bp; H2 -9.3% at 20bp) |
| c2 | still > 0 with 24h delay | FAIL (H2 -15.7% at 10bp) |
| c3 | 7-day block p < 0.05 | pass (0.023) |
| c4 | refit permutation null p < 0.05 | pass (0.0099; lowest possible 0.005) |
| c5 | BTC + sleeve beats BTC | pass (CAGR 45% vs 6.3%, MDD -70% vs -77%) |

Sleeve at 10bp: CAGR 31%, MDD -25%, by year 2021 +56%, 2022 +50%, 2023 -8.5%. Turnover 0.27 per day.

## Against the simple rule
F17 (28-day taker buy share, top10/bottom10, weekly), same window: H1 +82% / H2 +41% at 10bp (+35% H2 at 20bp), Sharpe 1.32 vs M6 1.16, turnover 0.07. The ML ensemble did not beat it. Alpha over F17 26%/yr, t 1.71 (7-day blocks); correlation low (beta 0.12). Secondary, no pass role.

## Independent recomputation
`harness/m6/verify_result.py` reproduces the criteria (c4 not recomputed, needs refits). Daily values differ slightly because run.py breaks exact signal ties by float32 rounding noise (43 days, all differences within 1.1e-16 of the cut). Range over tie rules: Sharpe 1.134..1.164; c1 stays False. Determinism defect, not a prereg violation. Numbers above are run.py's.

## Post-hoc (not preregistered, do not use as evidence)
2023: gross +10.8%, funding -9.9%, cost -7.3%; long leg +15.9%, short leg -21.0% (TRBUSDT -11.4%, APTUSDT -7.8%).
Every model x horizon and every feature ablation also has a weak second half; no secondary rescues the verdict.

## Limits
TRAIN is reused by hundreds of experiments; the permutation null is conditional on this design and is not a correction for the whole search. No post-2023-11-06 data was opened. Metrics publication lag is assumed. A first-build look-ahead (metrics files downloaded only for days tied to future top-45 membership) was found before the run and removed by downloading all symbol-days.
