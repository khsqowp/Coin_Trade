# D3 Root-cause diagnosis of registry non-passes (DESCRIPTIVE)

Label: DESCRIPTIVE. Post-hoc diagnosis of results already recorded in `docs/research/registry.jsonl`. It adds no pass claim, runs no new trial, reads no CONFIRM-class data and no closed holdout. No earlier criterion was relaxed. Source of every number: registry fields (`headline_metric`, `note`, `bar`, `verdict`) and the DEV-range report `scratchpad/strategy_bt/harness/REPORT_US_L2_20261222.md`. Classifier: `scripts/research/D3_root_cause.py` (keyword rules, first match wins).

## 1. US equity / ETF families

Benchmark throughout: SPY buy-and-hold, DEV range 2002-07..2018-10. The family's multiplicity denominator is M_cum about 373 to 376 cells (rows 360, 365, 366).

| Family | Rows | Verdict | What the registry records | Descriptive read |
|---|---|---|---|---|
| ETF timing: dual momentum, weekly SMA hysteresis, RS vs IEF (64 cells) | 360 | REJECT | 19 cells beat SPY CAGR (8.8-11.3% vs 8.8%); all 64 cells cut MDD to -12..-23% vs SPY -55%; switches 0.4-4.6/yr; exposure 62-86%. Best raw p 0.039, Holm 1.00. S4, S5, S7 pass 0/64. | Excess exists only in the 2003-08..2010-12 window (dA > 0 in all 19). 2011-18 is negative in every cell (dB < 0). Excluding 2007-10..2009-03, d < 0 in all 64 cells. The "edge" is one crash episode. |
| Cost (same family) | 360 | - | 5 bp base, 10 bp stress | Upper bound on cost drag is about switches x 10 bp, i.e. at most about 0.5%/yr at 4.6 switches/yr. Cost is not the binding term for this family. |
| Whipsaw / lag (same family) | 360 | - | Switch counts only | Whipsaw losses and lag cost are not measured in the registry. Not decomposable from recorded numbers. |
| Vol-target overlay on mom126 (15% and 22% targets) | 48, 49 | REJECT | 15%: MDD 34.2 -> 24.2 but CAGR 22.4 -> 14.4. 22%: CAGR 18.3, MDD 30.9, Sharpe 0.93 (all three bar items narrowly missed) | Drawdown saved is paid in bull-market return. Opportunity cost, not 2008 dependence. |
| SMA200 trend gate on SPY (monthly and daily variants) | 26 | VALIDATION_REQUIRED (out of REJECT scope, cited for mechanism) | US MDD essentially unchanged; CAGR about -5 pt | Pure lag and whipsaw cost: the gate does not even save drawdown on US. |
| Sector rotation, breadth regime, RS rotation | 40, 41, 185, 349, 354 | REJECT | 40: CAGR/Sharpe below SPY and MDD worse (-61.7 vs -55.4). 41: MDD better, CAGR 8.0 vs 15.0. 354: 0/11 beat benchmark in both eras, family p 0.694. 349: 0/15 pass, min Holm 0.369. | Mostly bull-market opportunity cost plus multiplicity. |
| Cross-sectional low-vol / low-skew / MAX | 38, 45, 46, 47 | REJECT (45 excluded at prereg) | 38: SPY wins in-sample (9.5 vs 5.2) and later (7.1 vs 14.8), regime flip. 46: US base CAGR 20.7 / MDD 26.2 / Sharpe 1.07 passes, but fails under stress (14.8); the Gen17 +17.3 pt edge was 2 of 7 tickers and vanished on 92 names. 47: US 3.0 vs B&H 16.6. | Regime flip plus sample concentration (row 46 note). Row 46 is the only US row that passes the bar at base cost, and it does not survive stress. |
| Overnight / gap / intraday | 43, 57, 114, 252 | REJECT | 43: under SPY, MDD -72%. 57: US mean -0.39% / -1.25% stress. 114: best EV -14.6 bp. 252: best EV 16.9 bp, PF 1.17, 0 candidates. | Event-level edges of order 10-20 bp per trade against round-trip cost. Cost-limited (class "cost > edge"). |
| Macro / VIX / credit / regime allocation overlays | 222, 268, 272, 273, 278, 279, 282, 284, 287, 289 | REJECT | 278: net Sharpe 1.28-1.44 vs SPY 1.76, MDD 0.10-0.16 vs 0.55, 2008 +4..+12% vs SPY -37%. 273: net 1.95-2.11 vs SPY 1.71, MDD 0.36-0.42, but winner at grid edge, interior and 2018-bear checks fail. 222: all three SPY excess returns negative. | Drawdown saved, bull return forgone (278). 2008 is where the gain lives (278). Near-miss on return (273) fails on grid edge and 2018 bear. |
| Multi-cell grids generally (winner at edge) | 267, 268, 279, 280, 282, 284, 287 | REJECT | Winner cells sit on grid edges; many cells fail 2x cost or 2018 | Multiplicity: about 12-48 cells per family, plus the shared DEV range consumed by about 10 US families (row 360 note). |
| Calendar / options-expiry / month-end | 70, 179, 189, 216, 250 | REJECT / NOT_EVALUABLE | 0/4 pass (70); 0 candidates (179); 0/24 train (216); calendar revisions changed entry/exit (250) | Small samples plus denominator changes. Not a cost story. |
| Pairs / mean reversion | 89, 253 | REJECT | 89: CAGR -10.5 / -9.6 median. 253: EV 13.1 bp, 0 candidates | No edge. |
| Data-blocked or oracle-failed | 35, 39, 251, 257, 258, 259, 320, 314 | BLOCKED / REJECT | 320: PIT coverage 64%, survivorship bias +148..+231 pt. 258/259: COT and VIX-curve vintage and settlement times not verifiable. 314: 1990-2004 synthetic bonds, dot-com -46% vs 60/40 -11%. 39: NumPy overflow, no output. | No performance result. Data class, not strategy class. |
| Oracle gate failures (drawdown brake to IEF) | 365, 366 | NOT_EVALUABLE | 365: rule-level oracle d = +0.0038, p = 0.70. 366: recovery 0/20 on all cells. | Lane closed before any real data. The method itself could not recover a planted effect, so it has no evidence either way. |

US-only conclusions (descriptive):
1. Every US ETF timing family that beat SPY on drawdown did so by sitting in cash through 2008 (rows 278, 360, 273). Return was then lost in 2011-18 (rows 41, 278, 360). Drawdown savings and bull-market opportunity cost are the same trade.
2. Costs are small for the ETF timing family (switch counts 0.4-4.6/yr). Costs bind for the event-level and intraday families (rows 57, 114, 252) and for high-turnover grids.
3. Multiplicity explains the rest: 64 to 376 cells, Holm across the family gives 1.00 (row 360, best raw p 0.039).

## 2. Class histogram (all registry rows with verdict REJECT, NOT_EVALUABLE, BLOCKED or NULL)

Total 303 rows: coin 168 (REJECT 142, NOT_EVALUABLE 12, BLOCKED 10, NULL 4); stock 135 (REJECT 83, NOT_EVALUABLE 32, BLOCKED 20). Not counted: VALIDATION_REQUIRED 66, PASS 1, VOID 1, PENDING 3, ABORTED 1.

| Class | coin | stock | total |
|---|---|---|---|
| overfit / denominator (multiplicity, grid size, Holm/Bonferroni) | 38 | 28 | 66 |
| data unavailable / blocked | 12 | 20 | 32 |
| cost > edge | 9 | 6 | 15 |
| leakage / defect | 7 | 6 | 13 |
| power too low | 9 | 2 | 11 |
| oracle failure | 3 | 4 | 7 |
| regime / sample concentration | 2 | 3 | 5 |
| other: process / gate stop (prereg, lane closed) | 5 | 11 | 16 |
| other: null / below bar, no cause recorded | 83 | 55 | 138 |
| **Total** | **168** | **135** | **303** |

Top 3 named classes (residual "null / below bar" excluded):
1. overfit / denominator, 66 rows. Evidence: stock 85, 87, 103, 109, 267, 268, 272, 273, 278, 279, 280, 282, 284, 287, 289, 298, 327, 338, 349; coin 5, 11, 19, 34, 56, 61.
2. data unavailable / blocked, 32 rows. Evidence: stock 35, 39, 251, 257, 258, 259, 314, 320; coin 29, 55, 117, 124.
3. cost > edge, 15 rows. Evidence: stock 82, 84, 88, 90, 92, 93; coin 81, 98, 104, 132, 144.

Largest bucket: 138 rows (46%) fail the bar with no recorded cause. The registry does not say why those specific results were null. This is the largest blind spot in the record.

## 3. Spot check (20 rows, seed 20261223)

- doc_ref resolves to a file for 18 of 20. Rows 40 and 43 point to a directory (`docs/archive/salvage_2026-11-15/oracle_server/isolated_research/kr_us_loop_v1`), so they cannot be checked. This is a registry defect.
- Class agrees with the doc for about 16 of 18 checkable rows. Keyword misfires found: row 108 tagged "leakage" from the word "invalid" (true reason is a fill-basis data gap); row 68 tagged "oracle" from a method word (true reason is multiplicity and cost cells).
- Rows 346 and 330: doc exists, title line not found by automated match. Not confirmed.

Keyword classification is therefore approximate (16 of 18 checkable rows agree, about 89%). Treat histogram counts as +/- a few per class.

## 4. Top-3 conclusion (DESCRIPTIVE)

Why the strategies make no profit, in order of evidence:
1. Multiplicity. Most passing-looking cells are the best of 12 to 376 cells in a shared DEV range, and the best one sits at a grid edge or fails the interior check (rows 273, 360, 278). After Holm, none survive.
2. Regime concentration. The US edge is one crash episode (2008). Outside it, the same rules lose to buy-and-hold in every cell (row 360). Drawdown saved equals bull-market return forgone (rows 48, 41, 278).
3. Data gaps and blocks. Many US and coin families never reached a clean test (rows 35, 320, 258, 259). Some results can therefore not be called non-edges.

Cost is a real but secondary cause, limited to event-level and intraday families (rows 57, 114, 252).

## 5. What data and power would be needed to ever detect an edge

Approximate power calculation (assumptions stated, not from the registry; no trial run):
- Row 363 records a US timing MDE of about 3.1%/yr at K=1. Row 363 gives no K=64 figure.
- Required years of data for a 3%/yr mean excess return at 80% power, one-sided alpha 0.05, with annual excess-return volatility sigma: T = ((1.645 + 0.84) x sigma / 3)^2. For sigma = 5%, T is about 17 years. For sigma = 10%, T is about 69 years.
- With Bonferroni over K=64 (z about 3.17 + 0.84 = 4.0): T is about 44 years at sigma = 5%, about 178 years at sigma = 10%.
- The US DEV range is 2002-2018 and has been consumed. The only remaining US data is closed holdout. Reading it is out of scope for this diagnosis and would need a fresh pre-registration.

What would change the picture:
- Independent samples, not more time on one index: cross-sectional breadth across many liquid names with point-in-time membership (row 320 shows current coverage is 64%).
- Event-level data with enough trades to estimate edges of 10-20 bp (rows 252, 253) at tight cost, which needs intraday data and execution data.
- Vintage-correct macro series (rows 251, 257, 258, 259) so overlays can be tested without look-ahead.
- Any data purchase or paid API needs explicit user approval first.

## 6. Limits

- Keyword classifier; see section 3 for agreement.
- No returns series re-run; all numbers are from recorded text.
- Power figures are approximate.
- No CONFIRM-class data or closed holdout read. Only the DEV-range report and registry text were read.
