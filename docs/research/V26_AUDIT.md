# V26 independent audit

Scope: TRAIN only (data before 2023-11-06, no TEST row read). Audited: `docs/research/V26_RESULT.md`, prereg `V26_PREREG_train_pit_reexamination.md`, runners `V26_A.py`, `V26_B.py`, `V26_C.py`. Audit runner `scratchpad/strategy_bt/harness/V26_audit.py`; output `trading_data/cache/v26_audit/results.json`. No existing runner, result, registry entry or doc was edited.

## Verdict

- A and B: no implementation error found that changes a verdict. From-scratch re-implementations reproduce the stored numbers (A: `A_L60_LF_V30`, `A_L14_LS_V30`, all 8 cells, max CAGR diff 1.6e-15; B: `B00`, `B20`, all 8 cells, max total-return diff 0.0).
- C: the "no survivor" verdict is not robust. C is benchmarked against BTC hold gross (no fees, no funding). A and B's convention is net. With BTC hold net of the same fees and funding, 4 of the 7 `don_*` configurations pass both halves at both costs with the delay and their neighbour rule: `don_lb60`, `don_lb80`, `don_h30`, `don_y05`. With the gross benchmark, none does. This is a wrong-reject risk and the RESULT's C conclusion should be treated as provisional.
- C funding accounting is post-hoc and does not reduce sizing (`net = eq + cash.cumsum()`). An in-cash re-run gives lower select CAGR (`don_h30` 10bp: 2.14 stored vs 1.78; `don_C`: 1.50 vs 1.18). Entries and trade counts are identical (88 select, 46 check) and the engine without funding matches exactly (9.9717), so the gap is entirely funding treatment. It does not change the gross or net verdicts above.

## Checks

1. Funding scale and sign. `panel.pkl` F equals the daily sum of 8h settlement rates: BTCUSDT 2021-01 and 2023-05, ETHUSDT 2022-06, max abs diff vs raw Binance files 1e-18, FO equal. Long pays when F > 0 in A (`cash -= units*open*F`), B (`-H*F`) and C (`-qty*open*rate`). Each day is charged once in A and B (no double count); C charges per settlement. Sign test: long with F=+0.0003 loses 0.03 of notional. Listed coin-days with FO = 0 are 0.3% to 1.8% per year (the "215 days treated as zero" is consistent with this).
2. Look-ahead and lag. A: decision on close t, fill at open t+1; target uses C up to t only. B: target uses F through day t (complete at close) and open t; position earned from open t+1. C: Donchian upper uses `shift(1)`, volume baseline uses `shift(1)`, BTC regime uses close t; entry at open t+1 (engine `next_open`). Dual Thrust threshold uses today's open with the close as trigger, which is not leakage. Synthetic test: a decision on close 100 with an open spike on day 101 gives NAV 0.5 on day 101 with lag 1 and 1.0 with lag 2, so the fill is at the next open.
3. One-day delay. In all three runners the base is fill at open t+1 and the delay is fill at open t+2 (A and B lag 2; C shifts the signal one row, which is the same). The per-symbol row shift in C differs from a union-calendar shift only for symbols with gaps; not material.
4. Cost units. A: 0.001 per notional (10bp). B: `bp/1e4 * sum|dH|`, 0.001 at 10bp. C: `fee_pct_one_way=0.10` percent, 0.001. Consistent. The synthetic equivalence test with shorts exposed a fee on short covers; V26_A charges |notional| on both signs and is correct.
5. Delisting. A sells at the last close before the first missing open, with fee. C adds a pad bar at last close and exits at its open with fee. B freezes the position at the last open: zero return afterwards, no exit fee. In B00, 3 long and 6 short positions were still held when their coin's data ended (7 frozen position-days); in B20, 5 long and 3 short (8 frozen days). Median 5-day move before the last open: longs -95% (B00) and -19% (B20), shorts -9% and -8%. Losses after the last open are not counted; this is the one place where B can be optimistic for longs.
6. Pass rule, written vs coded.
   - A: coded matches the prereg (4 cells x 2 halves, neighbour >= 70%; corner configs have 2 neighbours, so both must pass). OK.
   - B: coded also requires the truncation test (all 24 pass, no effect). Bonferroni not computed (disclosed). Neighbour rule OK.
   - C: benchmark is gross BTC, not in the prereg's "plus funding" wording and not the A convention. Neighbour rule: `don_C` (6 neighbours; needs 5 of 6) and the five other `don_*` configs with one neighbour `don_C` (must pass). The `don_h30` failure is therefore entirely `don_C` failing the select half (1.502 vs gross 1.511, or 1.177 in-cash), which is a benchmark-convention result.
7. Multiplicity. A's Bonferroni uses 89 trials. V25 family C has no configs in `grid.json` (counted as 0) but `results.json` records `trials_run` = 24, so the corrected total is 113. A's LS p-values (0.0205, 0.0235) give Bonferroni 1.0 under either count; no change. V25's own `n_bonf` is 96, which does not match either count and should be reconciled.

## Numbers (10bp, CAGR)

| config | cell | stored | audit in-cash | BTC gross | BTC net |
|---|---|---|---|---|---|
| don_h30 | select | 2.145 | 1.780 | 1.511 | 0.958 |
| don_h30 | select delay | 1.901 | 1.670 | 1.511 | 0.958 |
| don_h30 | check | -0.011 | -0.004 | -0.154 | -0.191 |
| don_C (neighbour) | select | 1.502 | 1.177 | 1.511 | 0.958 |
| don_C (neighbour) | check | -0.104 | -0.097 | -0.154 | -0.191 |

Net survivors (audit, in-cash): `don_lb60`, `don_lb80`, `don_h30`, `don_y05`. Gross survivors: none.

## Suggested next steps (not run)

- Rerun C under the prereg with the benchmark net of fees and funding, funding in cash, and recorded as new trials. Count multiplicity from 113 (or the reconciled V25 count). TEST stays closed; any survivor needs a new prereg before it is treated as a candidate.
- Reconcile V25 `n_bonf` (96) against the 113 implied count.
- For B, stress the frozen-position assumption (exit at last open with fee, or a fixed loss on delisting).
