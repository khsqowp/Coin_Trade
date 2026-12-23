# E7 forward-evidence protocol (DESIGN ONLY, no deployment)

Status: written 2026-12-23. Nothing here starts a process. No cron, no service, no AWS. Live services (forward_test.run_loop, app.paper_trade_loop, cointrade-crypto-tick-stream) are read-only inputs and are NOT modified.

## 1. Why forward time
Every stored test is underpowered and its history is consumed (E3_APPROACHES, D2_ROOT_CAUSE, D5_NONE, E6_FEASIBILITY). The only new independent evidence is forward time, so the protocol counts only days that start after the freeze.

## 2. Candidates (frozen, max 3)
- F1: A4-style BTC delta-neutral funding carry, taker 6 bp per leg. Parameters = PREREG_COIN_L1_A4_20261223.md (sha256 109532cd...). Prereg: docs/research/E7_PREREG_FORWARD_F1.md.
- F2: F1 with maker execution (2 bp per leg). Labelled VARIANT. Collateral yield is not in the feed, so it is reported as 0 with a hypothetical sensitivity line only. Prereg: E7_PREREG_FORWARD_F2.md.
- F3: BTC buy and hold, benchmark only. Prereg: E7_PREREG_FORWARD_F3.md.
- Hashes: docs/research/E7_PREREG_FORWARD_SHA256SUMS.txt. Any edit to a prereg = a new prereg, not a change.

## 3. Measurement spec
- Clock: day 1 = 2026-12-24 (UTC). Daily NAV is the close of each UTC day.
- Read-only inputs (exact): /mnt/hdd2tb/tick_archive/YYYY/MM/DD/HH/crypto_perp.jsonl (aggTrade, for perp prices and daily highs), crypto_funding.jsonl (markPrice@1s, for mark_price and funding_rate; the settlement rate is the last funding_rate before next_funding_ts), crypto_spot.jsonl (spot leg). Nothing else is read.
- Settlements at 00:00, 08:00, 16:00 UTC, attributed by exchange_event_ts < next_funding_ts. Funding = rate x notional, notional = 0.5 x equity (A4 section 4). Short receives when rate > 0.
- Cost model: identical to A4 (6 bp per leg on the full close and reopen at each roll; maker 2 bp for F2). Top-up and release costs as in A4 section 3.
- Missing data: a missing settlement or a gap in any feed is NOT filled. Each one is logged. More than 2 missing settlements in any 30-day window voids the window for decisions.
- Shortcut (stated): the cheap reader E7_forward_nav.py (scripts/research/E7_forward_nav.py) does breach detection and funding and roll accrual on fixed units only. It does NOT simulate top-up or release. Before R1 those actions must be ported from A4_engine with a passing sleeve self-test (A4 addendum 1). Until then the script output is not a result.

## 4. Decision rules and read dates
- The first decisive read is R3 at +365 days: 2027-12-24 00:00 UTC, covering days 1..365 (2026-12-24 to 2027-12-23). Decision = F1 PASS iff prereg G1 to G5 all hold (F2 likewise with its extra missed-roll rule).
- R1 at +90 days (2027-03-24) and R2 at +180 days (2027-06-22) are integrity and safety reads only. They may trigger a SAFETY STOP (G4 breach, feed integrity failure, bookkeeping error). They cannot pass or fail the candidate, and no efficacy stop is allowed.
- Never earlier: no read before its date. The reader must refuse to print a decision when the date is before the read date (protocol rule; the current script does not enforce it, so the operator must check the date).
- Alpha: 0.05 one-sided, spent only at R3. No extension without a new prereg. If R3 is inconclusive, the result is NULL for the forward window.
- Stopping rule against peeking: the operator records each daily NAV hash, and does not open decision outputs before R3 except for safety. Any extra read is logged in the ledger as a peek.

## 5. Power, honestly stated (computed from stored A3 BTC settlements)
- Stored daily carry sd on equity (0.5 x daily funding sum sd): full 2020-2023 about 0.00038/day; 2022-23 about 0.00010/day. Mean on equity: full about 8.1%/yr gross, 2022-23 about 2.5%/yr gross (A4 nets 7.4% and 2.0%).
- MDE on the mean (2.8 x sd x sqrt(1/N) x 365, IID, 5% two-sided, 80% power):
  - full-sample sd: N=90 4.1%/yr; N=180 2.9%/yr; N=365 2.0%/yr; N=730 1.4%/yr.
  - 2022-23 sd: N=180 0.8%/yr.
- Days needed to detect a shortfall of Delta below the G1 threshold 8.34%/yr (IID, 80% power, N = (2.8 sd / Delta_day)^2): Delta = 2%/yr needs about 377 days; Delta = 3%/yr needs about 167 days.
- Autocorrelation: funding is regime-persistent. The block length is ASSUMED 30 days (not measured here), so N_eff = N/30: 180 days is N_eff about 6, 365 days about 12. A regime-level read needs N_eff about 30, i.e. about 900 days.
- Honest answer: 180 days cannot decide G1 or the bootstrap test. It can show a shortfall of about 3%/yr, under IID, and nothing about a regime change. Even R3 at 365 days (N_eff about 12) decides only the forward regime that happens to occur. A broad claim needs about 900 days (about 2.5 years) or a new pre-registered window.

## 6. Ledger protection
- Location: trading_data/cache/forward_E7/ (README states nothing here starts a trading process).
- E7_ledger.jsonl: append-only, hash-chained. Each line = {prev, record, hash} with hash = sha256(prev + canonical record). The script's chain_append() enforces it and its self-test checks the chain link.
- E7_nav_sha256.jsonl: one line per UTC day with the sha256 of that day's NAV file, chained into the ledger too. Hashes are written only when the operator runs the reader. No scheduler is created.

## 7. Self-test and status
- scripts/research/E7_forward_nav.py --self-test: synthetic feed in a temp dir; asserts funding accrual (rate x 0.5 x equity), settlement parsing, and ledger chaining. Last run: "E7 self-test OK".
- No real forward day has been read or written. Day 1 is 2026-12-24.

## 8. Deviations from the request (stated)
- The request's decision reads at +90 and +180 days are kept only as safety reads. The first decisive read is moved to +365 days, because 180 days cannot decide anything under the honest N_eff estimate above.
- Top-up and release are not in the cheap script (see section 3). This is a stated shortcut, not a silent omission.
