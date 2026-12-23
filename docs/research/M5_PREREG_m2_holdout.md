# M5 prereg: M2 on the unopened period 2023-11-01 to 2026-11-30 (2026-12-23)

Authority: the user ordered on 2026-12-23 ("연다") that this period be opened. The M2 prereg said it opens only if all six M2 criteria pass; M2 failed two of them. This is an explicit user override of that condition and is recorded as such. It does not change M2's REJECT on 2019-2023. Written and committed before any file of this period was downloaded by this research line.

Procedure: M2 exactly as run. Same grid of 50,688, same quarterly top-50 walk-forward on past data only, same costs (20 bp per side), lag (1h), exclusions and asset-split rules. The panel is extended to 2026-11-30. December 2026 stays sealed. New stable or fiat tokens are excluded by name before any return is computed; the list is printed by the panel builder.
Order: (1) parity: the extended panel must reproduce the stored M2 result for 2019-01-01 to 2023-09-30 (total log difference under 0.02), otherwise stop without computing the holdout; (2) holdout result; (3) selection null.

Primary test window 2023-11-01 to 2026-11-30. Criteria, all required:
H1 growth above BTC buy and hold, 30-day stationary bootstrap on daily sums, 20,000 draws, one-sided p <= 0.05;
H2 final value above 1 after costs;
H3 maximum drawdown smaller than BTC;
H4 above BTC at 40 bp, at four-hour lag, and with 10 percent extra loss at asset end;
H5 above BTC after dropping the best calendar year;
H6 in every calendar year (or part year) of the window in which BTC fell, the strategy did at least 15 points better; not applicable if BTC fell in none;
H7 selection null p <= 0.05, 300 draws, scores permuted among eligible coins.
All pass: CONFIRMED_CANDIDATE, next step forward paper trading (never live orders without the user). Any fail: NOT_CONFIRMED, with the sign of the excess stated.

Power, stated in advance: three years at tracking volatility near 0.8 detects only an edge of roughly 1.1 log a year with 80 percent power. A positive but insignificant excess is likely even if the edge is real. It will be reported as not confirmed.

Secondary, reported without gates, all computed in the same single opening: the 50 configurations frozen at 2023-09-29 with no further selection; M1 daily walk-forward; M3 switch rule; per-year table; excess without the best 3 months.
Contamination: rows 65, 79 and 80 studied a related momentum rotation on 45 coins over 2022 to 2026-10, and tick data from 2026-10-28 was used by other work. So this window is unopened for this rule but not unseen by the project. Trials added: 1 primary. PROVISIONAL, G pass 0.
