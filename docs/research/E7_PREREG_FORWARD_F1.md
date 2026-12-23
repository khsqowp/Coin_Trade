# E7_PREREG_FORWARD_F1 (written 2026-12-23, FROZEN before the first forward day)

Name: F1 = A4-style delta-neutral BTC funding carry, taker execution (6 bp per leg), no collateral yield.
Clock: forward counting starts 2026-12-24 00:00 UTC (first UTC day after 2026-12-23). Day 1 = 2026-12-24.
Parameters: identical to PREREG_COIN_L1_A4_20261223.md (sha256 109532cd1af1143342de4cf4a9fd2151235db3d528f35dd0387d4996bd065773), sections 2 (margin rule: top-up if m<0.60, release if m>1.60, target 1.00, breach test 0.055), 3 (quarterly decisions on 1 Jan/Apr/Jul/Oct UTC, gate = trailing 180-day mean daily funding sum > 1e-4), 3 costs (6 bp per leg), 3 funding rule (00/08/16 UTC settlements, rate x units x mark, short receives when rate > 0).
Feed: read-only from /mnt/hdd2tb/tick_archive/YYYY/MM/DD/HH/crypto_{perp,funding}.jsonl (see E7_FORWARD_PROTOCOL.md). No other input.
Capital: E_0 = 1.0 (normalised); equity includes the perp account (no idle reserve).
Decision gates (ALL must hold for PASS, evaluated only at the decision read, see protocol section 4):
- G1 annualized net return on E >= 8.34%/yr (= A4 T(2)).
- G2 positive net return in each calendar quarter of the forward window (no quarter may be negative).
- G3 max drawdown of E >= -10%.
- G4 zero liquidation breaches (breach test as in A4 section 2).
- G5 stationary bootstrap (block 20, B = 1,000,000, seed = sha256 of this file first 8 hex digits), one-sided p for mean daily net > 0 at <= 0.05.
Any G4 breach = FAIL immediately, no waiting for a read.
