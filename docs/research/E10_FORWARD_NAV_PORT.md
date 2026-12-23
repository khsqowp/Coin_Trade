# E10 forward NAV: A4 top-up/release port (no pass claim, no new trial)

Status: written 2026-12-23. Code: scripts/research/E10_forward_nav.py (copy of E7 reader plus the A4 sleeve engine). E7 files and all frozen prereg hashes are unchanged.

## 1. What was ported
- Sec 2 of PREREG_COIN_L1_A4_20261223.md: margin m_t, triggers (top below 0.60, release above 1.60), delta = (u P - A)/(S + P) with target margin 1.00, clamp delta <= u, spot-to-perp transfer, breach test with intraday high (0.055 x u x H).
- Sec 3: quarterly decisions, gate (trailing 180-day mean of daily funding sum > 1e-4), costs 6 bp (base) and 12 bp one-day-late (stress), funding rate x u x mark with the old/new units rule.
- Checked against E9 (scratchpad/strategy_bt/harness/E9_blind_replication.py): same rule and same arithmetic. Parity is by comparison with E9 sleeve() and gate_of() on identical inputs.

## 2. Parity (2020-01-01..2023-10-31 only, A3 cache)
| cell | E10 ann | E9 ann | stored | max rel diff NAV |
|---|---|---|---|---|
| C1 base | 7.4158% | 7.4158% | 7.42% | 0.0 |
| C3 base | 8.0806% | 8.0806% | 8.09% | 0.0 |
| C1 stress | 6.7966% | 6.7966% | 6.88% | 0.0 |
| C3 stress | 7.6630% | 7.6630% | 7.68% | 0.0 |

C3 base is 0.0094 pt from the stored 8.09%, inside the 0.01 pt tolerance but close to it (inherited from E9, not isolated). Self-test: "E10 self-test OK (synthetic only)". Parity JSON: scratchpad/strategy_bt/harness/E10_parity_result.json.

## 3. Spec differences vs the frozen F1/F2 text and E7 shortcut (documented, frozen files NOT changed)
1. E7 script holds notional at 0.5 x equity with no top-up or release. E10 simulates both, so E7 output is still not a result. E10 is the first reader that follows A4 sec 2-3.
2. Funding notional: E7 uses 0.5 x equity. A4 sec 3 says rate x u x mark (perp leg). These match only when S = P. E10 follows A4.
3. Start state: E7 accrues funding from day 1 as if already in position. A4 starts flat (cash) until the first quarterly gate-on decision. E10 starts flat; NAV stays 1.0 until then. Earliest decision is 2027-01-01.
4. Gate history gap (not resolved): the 2027-01-01 decision needs the trailing 180-day funding window (about 2026-07-05 to 2026-12-31). The F1 feed (tick archive, "nothing else is read") holds only forward days. Either the pre-freeze window is read (new read rule) or the gate is redefined. This changes F1 semantics, so it needs a main decision.
5. Breach check point: A4 says "account before any action that day". E9 and E10 check after the 00:00 settlement and roll, and again after all three settlements. Zero breaches either way in the stored history.
6. Stress pending trigger: E9 clears a pending trigger on a roll; the original keeps it (E9 report). E10 mirrors E9, so stress differs from the stored stress by 0.01 to 0.08 pt. Base is unaffected.
7. Not changed here: F1 G2 uses calendar quarters and A4 G2 uses sub-years. F1 G5 seed also differs from A4. Both are frozen text and stay as written.
8. Dry run: --dry-run-day 2026-12-24 reports "no data yet" when the day dir is absent (true today). It builds no daily bars from ticks and computes no NAV. Forward NAV needs a tick-to-daily-bar builder (aggTrade for perp O/H/C, spot file for spot, funding for marks and rates), self-tested before any read.

## 4. Proposed amendment for main (not applied)
- Choose the gate-history source (item 4): (a) read a documented pre-freeze window, or (b) redefine the forward gate. Either is a new prereg, not an edit to F1.
- Fix the breach check point and whether a pending trigger survives a roll (items 5 and 6), then freeze as an A4 addendum or F1 amendment.
- Mark E7_forward_nav.py as shortcut, not for results, and use E10 only after the bar builder is self-tested.

## 5. Not done
No forward day read or written. No AWS. No scheduler. No cells added to the denominator. No pass claim.
