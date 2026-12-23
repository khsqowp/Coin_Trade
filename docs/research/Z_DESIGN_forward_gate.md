# Z design: supplying the 180-day trailing funding for the 2027-01-01 forward gate

Status: written 2026-12-23. DESIGN ONLY. No AWS, no new trial cell, no data dated 2026-12-01 or later was read, nothing was fetched or run, no scheduler. Descriptive only: no pass claim. Any choice below is a new prereg or A4 addendum, not an edit to frozen F1/F2 text.

## 0. The gap (from E10_FORWARD_NAV_PORT.md sec 3 item 4, E7_FORWARD_PROTOCOL.md sec 3, scripts/research/E10_forward_nav.py)
- A4 sec 3 gate at a quarterly decision day d: mean of the daily funding sum over [d-180, d-1] > THETA (1e-4/day). `gate_series()` in E10 computes exactly this from `r` (3 settlement rates per UTC day).
- First forward decision 2027-01-01 needs rates for about 2026-07-05 .. 2026-12-31 (BTC; ETH only for the C3 leg). Later decisions (2027-04-01, ...) use progressively more forward-only days.
- E7 protocol reads only /mnt/hdd2tb/tick_archive/YYYY/MM/DD/HH/crypto_funding.jsonl ("nothing else is read"). Observed by file listing only (contents not read): crypto_funding.jsonl hour files exist from 2026/10/28/00 onward (1332 files up to 2026/12/23/04), so the feed covers at most about 65 of the 180 days (2026-10-28 .. 2026-12-31). Missing: about 2026-07-05 .. 2026-10-27 (about 115 days). The A3 cache (trading_data/cache/goal_20261223/a3) ends 2023-10-31 and does not help.
- E10 `dry_run()` already states "nav not computed: 180-day gate history is not in the forward feed".
- Rate definition to match: the settlement rate = last funding_rate before next_funding_ts from markPrice@1s rows (E7 sec 3). Any substitute must be the Binance USD-M realised settlement rate per 8h (fundingRate series), checked for equality against the tick-derived rate on the overlap days before use.

## 1. Option A: public data.binance.vision fundingRate dumps for the missing days (+ tick feed for the overlap)
- Source: https://data.binance.vision/data/futures/um/{monthly,daily}/fundingRate/BTCUSDT/BTCUSDT-fundingRate-YYYY-MM[-DD].zip. Static public files, no key, no API rate limit tied to the live IP.
- What exists: app/rs_vision_fetch.py already implements this download (monthly files, daily files for the current month, SLEEP 0.15 s, serial) and app/rs_map_api_fetch.py has a host whitelist containing data.binance.vision. scripts/research/verify_usdm_archives.py has the fundingRate filename pattern and checksum verification. The default cache dir app/.rs_cache/vision/funding was NOT found on the server (listing returned nothing), so the files are probably not downloaded. No script writes a forward-gate history file.
- What is missing: (1) a fetch of BTCUSDT (and ETHUSDT for C3) for 2026-07 .. 2026-10 only, as raw zips, with CHECKSUM verification; (2) a one-time parser to a `gate_history.json` of {settlement_ts, rate} limited to dates before 2026-10-28; (3) an overlap test on days where both sources exist (2026-10-28 .. a pre-December cut, no December read) that the vision rates equal the tick-derived settlement rates; (4) a prereg amendment adding this source and its hash to the read rule (E7 "nothing else is read" is otherwise violated).
- Risk: month-end timing of the monthly file (the current month only has daily files, up to yesterday; the 2026-12 days must come from the tick feed or daily files at decision time). The fundingRate dump row ts has millisecond jitter around 00/08/16 UTC, so the key must be rounded to the settlement slot (parser rule). If a monthly file is missing or fails its checksum, the days are NOT filled (E7 missing-data rule applies, more than 2 missing settlements per 30 days voids the window). Source is a different pipeline than the forward feed, so a source-mixing check (overlap equality) is mandatory; it is the only independent check. If the vision site ever blocks, stop; do not rotate IPs or headers.

## 2. Option B: free public REST endpoint, GET /fapi/v1/fundingRate (no key), for the missing days
- Source: https://fapi.binance.com/fapi/v1/fundingRate?symbol=BTCUSDT&startTime=...&endTime=...&limit=1000. Public market-data endpoint, no key. One call returns up to 1000 settlements, so 115 days (345 settlements) is a single request per symbol.
- What exists: app/funding_arb_*.py and app/rs_lev_r2b_fetch*.py touch fapi/fundingRate (usage not reviewed here); the repo's own vision fetcher notes it avoids the REST API to stay clear of IP rate limits that could affect the live bot. A conservative client (serial, one request per symbol, honour HTTP 429/418 and Retry-After, then stop) does not exist as a reusable gate-history script.
- What is missing: the same parser, overlap test and prereg amendment as option A, plus a recorded response sha256 saved with the history file (the REST answer is not reproducible later the way a static dump is).
- Risk: the live bot shares the egress IP, so a 429/418 would hit it; keep the request count at 2 and stop on any non-200 (no retry loop, no proxy, no header tricks). REST history depth is limited to what the exchange serves; it does not give checksums; the response can change retroactively less likely than not but is not versioned. Use only as a cross-check for option A or as fallback if vision files are unavailable.

## 3. Option C: redefine the forward gate to use only forward-feed days (no pre-freeze read), as an A4 addendum
- Design: gate for 2027-01-01 uses the trailing available window from the feed (2026-10-28 .. 2026-12-31, about 65 days) with a stated minimum-days rule, or the first decision is deferred until 180 feed days exist (about 2027-04-26, so first decision 2027-07-01 under the quarterly calendar).
- What exists: everything in E10 (`gate_series` only needs a window argument change). Nothing new to download.
- What is missing: a prereg stating the shorter window or the deferral; E10 `gate_series` currently hard-codes 180 and indexes d-180, so it would need a parameter and a new self-test; a note that the PASS criteria G1..G5 were frozen against a 180-day gate.
- Risk: it changes F1 semantics (gate noise: sd of a 65-day mean is larger than a 180-day mean, so the on/off decision differs from the gate that A4 numbers describe); deferral to 2027-07-01 removes about half a year of forward days from the carry evidence and shifts the R1/R2/R3 read dates. Both effects are stated, not measured here. It is the only option with no external read, no new data source and no mixing risk.

## 4. Comparison (descriptive)
| | A vision dumps | B REST | C redefine |
|---|---|---|---|
| cost | 0 | 0 | 0 |
| new external read | static files | live API (2 calls) | none |
| keeps A4 180-day gate | yes | yes | no |
| source mixing check | required | required | not needed |
| rate-limit / block exposure | low | non-zero (shared IP) | none |
| needs prereg amendment | yes | yes | yes |
| reuse in repo | rs_vision_fetch.py, verify_usdm_archives.py | partial | E10 gate_series |

Not chosen here. A and C can be combined (A for the history, C as the fallback if the overlap test fails). Choice is a decision for main; the amendment must be hashed before any forward day is read.

## 5. Spec: tick-to-daily-bar builder (missing; E10 `dry_run` only counts rows)
Name suggestion: scripts/research/E10_tick_bars.py. Output per symbol and UTC day, written under trading_data/cache/forward_E10/ (not under the archive), consumed as the dict of arrays that `run_sleeve` takes (`So, Sc, Po, Ph, Pc, r[3], m[3], dec`).
Inputs (read-only, per E7 sec 3): /mnt/hdd2tb/tick_archive/YYYY/MM/DD/HH/crypto_perp.jsonl (aggTrade), crypto_spot.jsonl, crypto_funding.jsonl (markPrice@1s with funding_rate, mark_price, next_funding_ts, exchange_event_ts).
Rules to define and self-test before any real read:
1. Day boundary: UTC 00:00:00.000 inclusive to next day exclusive, using the trade/event exchange timestamp (not the receive time). Records with a timestamp outside the hour dir are counted as `misplaced` and logged.
2. Perp bars: Po = first aggTrade price of the day, Pc = last, Ph = max over the day. Spot: So = first, Sc = last trade price. Convention to match the A3 daily cache ("open" = first trade at or after 00:00 UTC vs the 1m-kline open) must be checked against E9/A3 definitions before use; the A3 npz inputs P_o, P_h, P_c are from kline data, so the tick-based Po may differ slightly (state the expected difference, do not hide it).
3. Settlement rates r[0..2] at 00:00, 08:00, 16:00 UTC and marks m[0..2]: for each settlement time T, take the last funding row with exchange_event_ts < T whose next_funding_ts == T; r = its funding_rate, m = its mark_price. Slot missing or the last row older than 60 s before T => NaN and a logged missing settlement (not filled; E7 more than 2 per 30 days voids the window). Never forward-fill.
4. Feed integrity per hour: row counts per file, max gap in event time, duplicates by (symbol, exchange_event_ts, trade id for aggTrade). Gaps larger than a threshold set in the prereg (suggested 5 min) are flagged, bars computed from a flagged day are marked `suspect` and excluded from decisions unless the prereg says otherwise. High is only valid if the perp feed has no flagged gap, because Ph drives the breach test.
5. `dec` column: `is_decision(day)` as in E10 (1 Jan/Apr/Jul/Oct).
6. Output record: day, symbol, the arrays above, row counts, flags, sha256 of each input file used, written to the E7 hash-chained ledger (E7 sec 6). Write-once per day; re-run must reproduce the same sha256 or raise.
7. Self-test (synthetic temp archive, no real data): known trades give exact O/H/C; a missing settlement gives NaN and a log; a duplicated line does not change H; a record in the wrong hour dir is counted; rerun is byte-identical; E10 `run_sleeve` run on the builder's synthetic bars equals the same run on array-built bars.
8. Not in scope: any NAV decision output before the read dates (E7 sec 4), scheduling, any trading process.

## 6. Not checked
- Contents of any archive file (no data read); presence of crypto_perp/crypto_spot hour files for the same dates (only crypto_funding listing was checked); whether data.binance.vision currently serves the 2026-07..10 fundingRate files; endpoint behaviour of fapi; whether the vision rates equal the tick-derived rates; ETH availability; the usage in app/funding_arb_*.py; the A3 kline-vs-tick open convention.

## Corrections 2026-12-23 (from Z_DESIGN_FACTCHECK_B.md, main thread)

1. crypto_funding.jsonl hour files are not continuous from 2026/10/28: 17 hours are missing (11-04 18:00-22:59, 12-04 11:00-21:59, 12-14 11:00). The 12-04 gap crosses the 16:00 UTC settlement and may trigger the E7 missing-data rule. 2. Verify tool: verify_usdm_archives.py compares the manifest sha256 with the local file; it does not independently verify a checksum. 3. Gap arithmetic confirmed: 115 days missing (2026-07-05 to 2026-10-27), 65 days covered, 180 days reached 2027-04-25, first quarterly decision after that 2027-07-01.
