# D4 Root-cause pass on registry non-passes (DESCRIPTIVE)

Label: DESCRIPTIVE, post-hoc. Reads recorded registry fields (`headline_metric`, `note`, `bar`) and the existing reports they cite. No new trial, no re-run, no pass claim, no CONFIRM-class or closed-holdout read, no criterion relaxed. Machine-readable output: `docs/research/D4_rows.csv` (303 rows, one per non-pass registry row). Generator: `scripts/research/D4_root_cause.py`.

## 1. Coverage and method

- Scope: all 303 non-pass rows (REJECT, NOT_EVALUABLE, BLOCKED, NULL). Stock track first: 135 rows. Coin: 168 rows.
- 139 rows were re-read from their recorded numbers: the 138 that D3 left unclassified, plus row 360 (D3's "oracle failure" tag is a keyword misfire; the D3 doc itself reads it as regime concentration plus multiplicity).
- 164 rows keep the D3 class and are marked "D3 carried" in the CSV. They were not re-read. Family for these is keyword-assigned.
- Row 66 is excluded from analysis (abandoned by user decision, not a hypothesis test). Row 358 is an annotation row, not a result.
- Coin rows have no benchmark in the registry. For them, "excess" means net EV in bp against zero, after a 12 bp round-trip cost. The 12 bp figure is taken from the R21 report. Gross EV is estimated as net + 12 bp, and only for the class C labels.

Class codes: C cost > edge (gross positive, net negative within 12 bp); R regime/sample concentration; P power too low (N below minimum, or CI spans 0); L leakage/defect (survivor universe, aggregation or reproduction defect, timing collapse); D data unavailable (delisting gap, unadjusted panel, unverified vintage); O oracle/diagnostic failure; M overfit/denominator (batch or grid multiplicity, 0 pass after correction); B benchmark not beaten (opportunity cost in bull); DD drawdown not reduced; X-neg no gross edge (net EV or hit rate negative); X-bar edge present but a hit-rate/PF/M2 bar is missed; X-proc process or gate stop; EXCL excluded.

## 2. Totals (303 rows)

| Class | Rows | | Class | Rows |
|---|---|---|---|---|
| M overfit/denominator | 95 | | P power too low | 18 |
| D data unavailable | 46 | | X-bar bar missed, edge thin | 14 |
| X-neg no gross edge | 42 | | B benchmark not beaten | 11 |
| C cost > edge | 23 | | O oracle failure | 8 |
| X-proc process/gate stop | 20 | | R regime/sample concentration | 5 |
| L leakage/defect | 19 | | DD drawdown not reduced | 1 |
| EXCL | 1 | | | |

Hand-coded rows only (139): X-neg 42, M 29, D 14, X-bar 14, B 11, C 8, P 7, L 6, X-proc 4, O 1, DD 1, EXCL 1. These are the rows that D3 could not explain.

## 3. Per family

Families: F1 order-block/SMC (incl. FVG, BOS); F2 momentum/trend/breakout; F3 mean reversion/reversal/pullback; F4 pairs; F5 calendar/session/gap/overnight; F6 cross-sectional, ETF rotation, factor; F7 KR equity rule batch; F8 carry/funding/flow; F9 overlay/vol-target/macro; F10 multi-family grids, audits and data-lane rows (keyword fallback, mostly coin grids).

| Family | n (stock) | Dominant class (count) | Best-ever net excess (row id) | Most informative lesson |
|---|---|---|---|---|
| F1 order-block/SMC | 55 (3) | X-neg 18; C 8; D 8; M 8 | +81.26 bp EV, N=106 (row 143). Most robust: +50.55 bp, N=196, PF 1.548 (row 139) | Gross edge shows up in a few cells, but the sample and hit-rate bars fail. Adding conditions shrinks N and does not lift M2 above about 63%. |
| F2 momentum/trend | 36 (16) | M 18; D 7 | KR CAGR +1.94 pt vs B&H, but MDD 55.4 vs 38.1 (row 50) | Most cells are 100-config batches with 0 core passes. The KR panel is not corp-action adjusted, so its positive counts cannot be used. |
| F3 mean reversion | 33 (12) | X-neg 6; M 6; D 5; X-bar 5 | Best net-positive share 55.48%, but CI spans 0 (row 52). No EV above zero with a clean CI. | Win-rate-style positives do not carry through to mean net PnL. Most rows are stop-first or net-negative. |
| F4 pairs | 3 (2) | X-neg 1; M 1; X-proc 1 | None. Median CAGR -10.5% US, -9.6% KR (row 89) | The only pairs result is a clean negative. The family is too small to say more. |
| F5 calendar/session/gap | 28 (19) | M 10; O 5; D 3; X-neg 3 | KR +0.79% per event, CI spans 0, no portfolio computed (row 57) | Batch screens with 0 candidates dominate. Oracle failures here are diagnostics, not economic results. |
| F6 cross-section/ETF rotation | 40 (29) | M 15; L 6; D 5; B 4 | Stock: CAGR +2.5 pt vs SPY in 19 of 64 cells, only in 2003-08..2010-12 (row 360, D3 doc). Coin: median +33 bp over 60 configs, 0 pass correction (row 163). | Survivor or ETF-mixed universes (rows 47, 210, 216, 217) and a single crash window explain most positives. |
| F7 KR equity | 20 (20) | M 6; D 5; X-proc 5; X-neg 2 | PF 3.18, p 0.002, N=101, failing bar not stated (row 176) | Most KR results are untrustworthy: rows 199-207 use an unadjusted panel. The KR evidence base is weaker than the registry counts suggest. |
| F8 carry/funding/flow | 21 (1) | X-neg 7; M 5; D 3; C 3 | Median +6.2 bp, core pass 0 (row 155) | Funding and flow signals are near-zero on median and fail batch correction. Some are cost-limited (row 220). |
| F9 overlay/vol-target/macro | 16 (15) | M 6; D 5; B 2 | Net Sharpe 1.95-2.11 vs SPY 1.71 (row 273, D3 doc). Fails grid-edge and 2018-bear checks. | Data vintage blocks (rows 134, 135) prevent testing. Drawdown savings are paid in bull-market return (rows 48, 49). |
| F10 grids/audits/other | 51 (18) | M 20; X-proc 6; P 6; L 5; D 5; C 5 | Nothing above zero with a clean CI. Row 278 saves drawdown (2008 +4 to +12% vs SPY -37%) but Sharpe 1.28-1.44 vs 1.76 (D3 doc). | Multiplicity: 12 to 376 cells per family. This is the largest single class. |

Stock best-ever excess overall: row 360 (+2.5 pt CAGR over SPY in 19 cells, one window only). Coin best-ever EV overall: row 143 (+81.26 bp, N=106, fails sample bar).

## 4. Answer: any row positive after costs in more than one regime?

Yes, one row: **row 139 (OB-R21, coin)**. Net EV is +50.55 bp after 12 bp round-trip cost, PF 1.548. R23 (`scratchpad/strategy_bt/orderblock_loop/REPORT_R23_R21_ATTRIBUTION.md`) shows the result is positive for both long (+60.88 bp) and short (+38.64 bp) and for each 2020, 2021, 2022 and 2023 entry-year group (+69.64, +35.15, +66.97, +37.90 bp). Caveat: R23 itself says the entry-year groups cannot be treated as distinct market regimes, and 2020-2021 are small.

Why it was not promoted (recorded in the R21 and R23 reports):
- N=196, 4 below the 200 minimum.
- M2 63.27%, below 80%. Wilson lower bound 56.32%.
- Tests not run: OOS, 2x cost, 1-bar delay, random-entry null, parameter plateau, bear-market split, untouched symbol set.
- Data gate closed: 2018 derivatives, PIT, delisting and licensing.

No stock row shows a positive net excess in more than one regime. The stock rows that look positive all fail for another reason: row 50 (CAGR excess, MDD worse), row 57 (CI spans 0), rows 201, 205-207 (unadjusted KR panel), row 171 (18/24 configs but Sharpe <= 0.53).

## 5. Corrections to D3

- D3 cited rows 57, 114 and 252 as cost-limited. In this pass, row 114 has net EV -14.56 bp with no recorded cost basis or gross figure, so it is X-neg, not verified as cost. Row 57 has no portfolio figures. The cost label is not supported for these rows.
- D3 tagged row 360 as oracle failure. That is a keyword misfire. It is R (regime concentration) with multiplicity.
- Rows 40 and 43: the doc_ref points to a directory (`docs/archive/salvage_2026-11-15/oracle_server/isolated_research/kr_us_loop_v1`). Their evidence here comes from registry fields only. The directory-pointing doc_refs also cover rows 36-39, 41, 42, 44 and 91. Those rows are also registry-field evidence only.
- Keyword classification was 16 of 18 agreeing in D3's spot check. The 139 hand-coded rows here use recorded numbers instead.

## 6. Limits

- No return series was re-run. Numbers are from registry fields and the cited reports.
- The 164 D3-carried rows were not re-read; their class and family are inherited from D3's keyword rules.
- Coin "excess" is EV against zero, not against a benchmark. The 12 bp cost comes from the R21 report, and gross = net + 12 bp is an estimate.
- No CONFIRM-class data or closed holdout was read.
