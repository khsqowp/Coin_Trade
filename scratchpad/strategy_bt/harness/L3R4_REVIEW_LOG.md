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

## R3 fact check (docs/research/GOAL_20261223_FINAL_R3.md, commit 66c7abb), 2026-12-23

Counts: about 75 numbers, dates and commit hashes checked against source files (D1-D4, E1, E2, E3, E4, E5, E6, E7, E8, E9, L1R3_RESULT, registry rows 360, 363, 365, 366, 370, 375-377, QUEUE_* files, results/w0/l1r3_fw4, FINAL_R2). Every cited commit in sections 2 and 4 exists in git (checked with cat-file).
Wrong, fixed in place (4 numeric or claim fixes + 2 status fixes):

1. L10 "BTC 수익의 81%가 2020H2+2021 펀딩 (D2 §2)". Source (D2 §2): the share of the trade-window funding SUM is 81%, not of return. Fixed to "거래 창 BTC 펀딩 합계의 81%가 2020H2+2021 (D2 §2)."
2. L12 "2011-18은 64셀 전부 음의 초과". Not in D3 or row 360. Row 360 says the 19 cells that beat SPY CAGR all fail the 2011-18 half. Fixed to "19개 우수 셀은 전부 2011-18 절반에서 탈락 (row 360)."
3. L38 "로컬 results/w0/l1r3_fw4 디렉터리 없음, S3 pull 필요". Wrong. The directory exists (pulled 2026-12-23 11:06 KST): 7 files, SHA256SUMS_PULLED sha256 check OK for all 7, STATUS exit_code 0. Fixed to "results/w0/l1r3_fw4 pull 완료 (2026-12-23 11:06 KST, 7개 파일, SHA256SUMS_PULLED 전부 OK)."
4. L60 "(E8 §3, E3 §2)" for +0.67 and +2.0 pt. Source is E8 §4 (the 10.09% total is in E8 §4). E3 §2 for +0.67 is correct. Fixed to "(E8 §4, E3 §2)".
5. L55 "L3R3 리뷰 3·4는 메타데이터 읽기도 규칙 위반으로 판정". Review 4 did not rule on metadata reads. Only review 3 said metadata-only does not meet the CONFIRM rule. Fixed to "L3R3 리뷰 3은 메타데이터 읽기만으로는 규칙을 충족하지 않는다고 판정."
6. L71 "[PENDING] S3에서 results/w0/l1r3_fw4 pull 및 sha 대조". Done (see item 3). Changed to [DONE 2026-12-23 11:06 KST].

Verified, no change needed (examples): D1 A_trend -1.20, A2_dual -1.38, F_regime gross +1.37 / fee -6.41 / net -4.01 / turnover 4.08 / 399,200 cells / bench -21.2; E_xs fee -5.54 (D1 line 25); D2 A1 5.5 vs 1.6, A2 6.6 vs 7, XS +12.2 vs -28.5, 81% share, 7.42 vs 8.34, 9.06 vs 9.54, HG 2.00; E1 c* 0.80 and 3.6x; E4 18/18 ratio 1.000 (rerun, L3R4 (a)); E8 A4 2022 1.5 vs cash 2.1, 2023 Jan-Oct 2.5 vs 5.4, excess +5.4, sideways -0.8, L = 1/(1+r+m), 114.5% -> 0.45 and 0.4545 realized; E8 §4 10.09% total and HG 2.9% realistic; E3 0.83 and +0.67; E9 C1 0.00 pt, C3 0.01 pt, stress 0.08 pt, v1 C1 7.76 / C3 8.96 / MDD -19 at acd3ff5; E6 BitMEX 302, REST 403 (addendum §6), verdict NO; E7 day 1 = 2026-12-24, R3 = 2027-12-24; registry 370 / 375 (-0.67 notbear), 376 (n 549, K 101, -11.5, -23.5, PASS=False), 377 (0.795), 365-366 NOT_EVALUABLE; D4 303 = 95 / 46 / 42 / 23; D5 wonyotti_bitmex label and E6 aoa execution log (2018-03-05..2021-12-31); E2 V(63,0.15) 0.795 rerun; L1R3 n=549 K=101 net12 -11.5 net24 -23.5 (STATUS exit 0, run.log C1 line); instance i-0e5899c3e57bb5356 c7i.8xlarge running, LaunchTime 2026-12-23T00:33:08Z (read-only DescribeInstances); QUEUE_UPLOADED 00:34:26Z; QUEUE_DONE VOID lines 2026-12-22T22:01:04Z and 22:03:50Z; FINAL_R2 w0/w1 instances 13:42-15:24 UTC; FINAL_R2 runner exit-0 defect.

Cost arithmetic (L39): 00:33:08 to 02:05 UTC = 1 h 31 min 52 s = 1.53 h. 1.53 x 1.5 USD/h = 2.30 USD. Correct. The 1.5 USD/h rate is the LEDGER assumption (trading_data/cache/goal_20261223/LEDGER.md line 18), not a billed rate. Instance is still running at 02:15 UTC: 1.70 h x 1.5 = about 2.55 USD. Not edited: suggest the report cite "02:15 UTC snapshot, about 2.5 USD, +1.5 USD/h until terminated".

Wording risk, not edited (rule: fix only clear numeric or typo errors). Please check:
- L9: "정책 없이 +12.2%". D2 calls this a diagnostic, not a gate. Suggest adding "(진단값, 통과 기준 아님)" so it does not read as a return that passes.
- L32: "E9 ... REPLICATED (A4 기본 헤드라인)". This is replication of the A4 numbers, and A4 failed its criteria (G1 and HG). Suggest "(재현 확인, 기준 미달)".
- L10: "순수익이 양수인 유일한 구조". True, but the same line states the criteria were missed, so it is acceptable.

Not verified: L10 "낙폭 0.3% 이하" for A4 (E9 gives MDD -0.3% for C1 in the replication, so it holds), and registry rows 36-44 and 91 doc_ref being directories (checked: they point to directories, matches R3 §4 item 3).
