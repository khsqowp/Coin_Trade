# E2 US vol-target / drawdown-scaled exposure: NONE (2026-12-23)

Verdict: NONE. The pre-set oracle gate failed on synthetic data. The DEV real-data read was not performed. No strategy result, G pass 0, PROVISIONAL.
Prereg: docs/research/E2_PREREG_USVT_20261223.md (sha256 b8522322d006b7a830101979cd8ea7d0e13a1088d22576f6a860dcffcf3b9735). Module: scratchpad/strategy_bt/harness/E2_usvt.py (sha256 a2e8c91c59a8d1a61ab4f0e96bb7aeb359464932a91f5c2d89095239004a8e91).

## Oracle gate (section 7, synthetic clustered GARCH, N = 200, seed 20261224)
| cell | recovery vs true-sigma oracle | gate >= 0.80 |
|---|---|---|
| V(20, 0.15) | 0.951 | pass |
| V(20, 0.20) | 0.931 | pass |
| V(63, 0.15) | 0.795 | FAIL |
| V(63, 0.20) | 0.808 | pass |
| D cells | no mechanism oracle (fixture check only) | not applicable |

- O3 null false-pass (iid, N = 200): 0.02 (gate <= 0.10): pass.
- O1 selftest: pass.
- Result: oracle recovery failed for V(63, 0.15). Under section 7, verdict E2_NONE. No real data read. No threshold was changed after seeing this.
- The queued job e2_usvt01 (QUEUE.txt) runs the same deterministic code. Expected outcome on the instance: exit 2 at the oracle, no real read. This is a confirmation to be checked against the job's out/E2_oracle.json.

## MDE (synthetic; section 5)
- Clustered null: MDE_80 of the DD reduction is 15 to 26 pp across the 8 cells. I.i.d. null: 1.5 to 19 pp.
- Return gap (CAGR, clustered null): MDE_80 2.4 to 4.5 pp.
- So under clustering, the DD property is not cheaper to detect than the return gap. The premise in the lane brief holds only under i.i.d. returns.
- Mechanical DD reduction under the clustered null (no edge): 4.5 to 12.3 pp mean, below the X values (16 to 27 pp).

## Why this is not a retry
- Passing the oracle would need a different recovery threshold or a different oracle. Both are changes to the frozen criteria, so they are not done here.
- Any new attempt is a new lane with a new prereg. It must use fresh data (a forward window or a newly approved window). The DEV window 2002-07-30..2018-10-26 is consumed by older US families.
- The closed holdout (after 2018-10-26) and CONFIRM-class data (2026-12 onward) were not read.

## Counts
- Strategy cells evaluated on real data: 0 of 8.
- Synthetic paths (MDE 600, oracle 400+): not strategy trials.
- Cumulative US denominator (registry 376 rows, about 373 to 376 US cells): unchanged by this lane because no real result was recorded. Disclosed.
