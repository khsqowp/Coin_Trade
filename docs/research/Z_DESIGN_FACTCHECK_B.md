# Z design fact check B (read-only; docs and listings only)

Checked 2026-12-23 server clock (TZ=Asia/Seoul). No data content read; archive checked by file listing only. Z docs not edited. P = Z_DESIGN_carry_regime_gate_prereg_DRAFT.md, F = Z_DESIGN_forward_gate.md. D2/E8/E7/E10 = docs/research files; E10py = scripts/research/E10_forward_nav.py.

## MATCH
- P:6,10 A4 C1 excess +9.8/+16.7/-0.6/-2.8; bull +14.5 (462 d), sideways -0.8 (477 d, CI -1.9..+0.2), bear +0.0 (279 d, CI -1.1..+1.2): E8:21-24,28-30.
- P:11 daily funding means 0.000524/0.000839/0.000114/0.000170 and above-break-even 90/92/73/85%: D2:26-29. Break-even ~0.000040: D2:32. Rederived 0.67%/yr x 2.2 / 365 = 0.0000404 (ok).
- P:12 D2 theta table: A4 HG 2.00% unchanged 0..1e-4, 2e-4 gives 0.40%; A3 C1 9.06% unchanged: D2:112,116. "8-27% of days" = 100-92 .. 100-73 (ok). Cash 2.1% (2022), 5.4% (2023): E8:23-24.
- P:13 derived 0.054 x 2.2 / 365 = 0.000325 (~0.00033) > 0.000170: arithmetic ok.
- P:22-27 days 1218 = 462+477+279 = 184+365+365+304 (ok): E8:19-25. 4 periods, per-period SD about 9 (recomputed 9.1 from the four A4 C1 excess values): E8:77. Full-sample +5.4: E8:25 table, E8:77.
- P:31 E8 bootstrap quote (20-day blocks, "treats the sample as one regime mix and understates regime risk"): E8:15,77.
- P:39 TRAIN 2020-07..2023-10, holdout 2023-11+, CONFIRM 2026-12-01+: E8:3.
- P:16 6 bp per leg: E8:12. P:44 docs/research/INDEX.md and scripts/research/registry.py exist.
- P:33 4.5 = 9/sqrt(4); t(df=3, 97.5%) = 3.18; 80% power +0.98 (t quantile 0.8, df=3 is 0.978): ok. Ratios 6x and 30x follow from MDE ~18 vs 2.8 and 0.6.
- F:50-55 gap: E10 sec 3 item 4 (E10_FORWARD_NAV_PORT.md:73), E7 sec 3 (E7_FORWARD_PROTOCOL.md:16 "Nothing else is read", :16 last funding_rate before next_funding_ts, :19 more than 2 missing per 30 days voids). gate_series trailing 180 over [d-180,d-1], THETA 1e-4: E10py:12,41-46. r is 3 settlement rates per day: E10py:38. dry_run string "nav not computed: 180-day gate history is not in the forward feed": E10py:224. run_sleeve inputs So,Sc,Po,Ph,Pc,r,m,dec: E10py:37-38,175. is_decision = 1 Jan/Apr/Jul/Oct: E10py:25-26. F:72 "hard-codes 180": E10py:46.
- F:53 listing: crypto_funding.jsonl first file /mnt/hdd2tb/tick_archive/2026/10/28/00 (2026/10/27 dir absent), last 2026/12/23/04, count 1332 (listing).
- F:53 gap arithmetic: window for 2027-01-01 = 2027-01-01 minus 180 d = 2026-07-05 .. 2026-12-31 (ok). Missing 2026-07-05 .. 2026-10-27 inclusive = 115 days (ok; (10-28 minus 07-05) = 115). Feed 2026-10-28 .. 2026-12-31 = 65 days (ok); 65 of 180 (ok).
- F:70 deferral: 180 feed days from 2026-10-28 ends 2027-04-25 (day 180), so ~2027-04-26 ok; next quarterly decision 2027-07-01 ok.
- F:59 app/rs_vision_fetch.py: monthly + daily-for-current-month (:71-84), SLEEP 0.15 (:22), serial, no REST use (docstring :3). app/rs_map_api_fetch.py whitelist contains data.binance.vision (:9). verify_usdm_archives.py has fundingRate filename pattern (:13) and sha256 check (:34-48). Default cache app/.rs_cache/vision/funding absent (listing). A3 cache trading_data/cache/goal_20261223/a3 exists; ends 2023-10-31 (E10py:34).
- F:65 app/funding_arb_*.py and app/rs_lev_r2b_fetch*.py exist.

## MISMATCH
- F:53 "hour files exist from 2026/10/28/00 onward (1332 files up to 2026/12/23/04)" implies continuous coverage. Listing shows 17 hours missing of 1349 expected: 2026-11-04 18-22 (5 h), 2026-12-04 11-21 (11 h), 2026-12-14 11 (1 h). The 2026-12-04 hole spans the 16:00 UTC settlement, so the feed already has at least one missing settlement slot (E7:19 rule). "at most about 65 days" is still right, but "covers" is optimistic.
- P:33 "minimum detectable effect is about 18 pt/yr": (3.18+0.98) x 4.5 = 18.7. Ratios then 6.7x and 31x. Immaterial, wording "about 18" rounds down.
- P:25-26,5 vs E8:25,31 : full-sample A4 C1 excess is +5.4 in the table (E8:25) but +5.2 for "all days" bootstrap (E8:31). P:27 uses +5.4 (matches E8:25,77). E8 itself is inconsistent; P does not flag it. Not an error in P.
- P:29 says autocorrelation of funding/regime "NOT IN DOCS ... none". E7:35 gives an ASSUMED 30-day block (N_eff = N/30, 180 d ~6, 365 d ~12) and E8:45 gives negative-funding run lengths (longest 8 d). Neither is a measured autocorrelation, so "not measured" holds, but source "none" is not strictly true.
- F:59 "checksum verification ... in verify_usdm_archives.py": it verifies sha256 of local files against rows of a manifest (:34-48), not Binance .CHECKSUM files. Partial match only.

## CANNOT VERIFY
- P:3 "no data dated 2026-12-01 or later was read": not checkable from files. This check also read none (names only listed; the listing included 2026-12 file names).
- P:13/F:61 Binance behaviours (fundingRate row ts jitter around 00/08/16, vision files for 2026-07..10 exist, fapi 1000-row limit, 429/418 behaviour): no network, out of scope.
- F:65 "repo notes it avoids REST": confirmed in rs_vision_fetch.py:3 only; usage in funding_arb_*.py not reviewed (F:101 admits this).
- P:12 claim that a trailing-window gate is "not identical" to D2 theta test and prior is weak: judgement, not a number.
- P:16 "SE/power with 4 periods": 2020-H2 and 2023 are partial periods (E8:10 says half-year annualization is not meaningful); treating them as 4 equal observations is a design choice, no source.
- F:93 A3 npz P_o/P_h/P_c "from kline data": not checked in this pass.
