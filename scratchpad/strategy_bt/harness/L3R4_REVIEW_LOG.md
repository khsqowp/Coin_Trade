# L3R4 review log (L3 round 4)

## (a) Sanity checks of earlier round-4 claims (2026-12-23)

### E1_NONE (7d47fe2): OK
- Recomputed from trading_data/cache/d1_diag/D1_cells_*.csv: 399,200 cells, F_regime 112,640.
- F_regime gross > 0 = 85.5%, median gross +1.37%, median net -4.01%, net > 0 = 20.3%. All match.
- The turnover-cut table is a model on stored totals and was not re-derived.

### E2_NONE (1d070a2): OK
- Reran E2_usvt.oracle_gate on the server (synthetic only, no real read): V(20,0.15) 0.9506, V(20,0.20) 0.9309, V(63,0.15) 0.79492, V(63,0.20) 0.8078. null false-pass 0.02.
- ok_recovery = False, because V(63,0.15) < 0.80. Matches the 0.795 claim and the NONE verdict.
- This is a gate failure on the frozen threshold. It is not a code defect. Any change would need a new prereg.

### E4_FEE_AUDIT (179a71d): OK
- Reran E4_fee_audit.py in full (20 cells, about 2 min). The output directory was overwritten with the same content.
- Same 20 cell_ids as before. Net rerun vs stored D1 net: max diff 1.3e-15. Rerun vs earlier output: max diff 0.0.
- factor_turn = 1.0 on the 18 cells with turnover (2 D_carry cells are zero turnover, NaN). ratio_fee_lin in [0.9999999999999992, 1.0000000000000004]. Liquidations 0.
- Confirms fee = 7 bp x traded notional. The 0.83 compounded drag is a compounding effect, not an overcharge. D_carry zero turnover on all cells confirmed.

## (b) E5 (docs/research/E5_NONE.md, a4bf793): OK, NONE reviewed

- No E5_PREREG_* or E5 job exists on the server. E5_NONE.md is present, so the poll ended on it.
- Usage claim checked: registry rows 349-352, 353 and 356 (Z65, Z66, Z67, Z68, Z73) exist and cover 1926-07..2002 windows. Z66 (1927-1992) and Z73 (three eras including pre-2002) match the note. REPORT_Z66/Z67/Z73 and MANIFEST_Z66.csv exist. So 1926-2002 is not pre-sample, and no prereg was opened. The decision is correct.
- Descriptive power re-run: 20,256 days, 75 full years, annual Mkt-RF+RF mean 12.20%, sd 20.44%, iid MDE 6.61%/yr. Matches the note. The note correctly says the clustered MDE is not computed.
- Nothing after 2018-10-26 or 2026-12 was read.
- If main later opens an E5 prereg on this range, it is a replication of Z65-Z73 and must be labelled as such. I will review it when it appears.
