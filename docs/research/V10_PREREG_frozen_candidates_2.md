# V10 prereg: second batch of frozen 2020-2023 coin rules on 2023-11..2026-11 (2026-12-23, before any was run there)

Candidates: D1 donchian70 hysteresis (registry 76, 265), D2 dual thrust long-short (77), D3 NEWI-38 low-turnover (271), D4 drawdown-2d (321-324).
Same parity gate and criteria G1, G2, G4 as V9. G3: one-sided p from 1,000 circular shifts. Family: Holm at 0.05 across all nine rules of V9 and V10 together (the five V9 p-values are already known: 0.044, 0.097, 0.129, 0.184, 0.761), so a V10 rule needs p below 0.05/9 = 0.0056 to pass.
A rule whose frozen definition cannot be found or rebuilt is NOT_EVALUABLE. No parameter, universe or filter change.

## A1 (2026-12-23, before any D1 or D2 number on the new window was computed here)
- D1 and D2 are NOT out-of-sample. Their original studies already used the window: round 14 (D1) ran on 2019-09..2026-10, and the catalog 2-base dual thrust (D2) reported a 2024-26 blind period (strategy_catalog.md). The title line "before any was run there" is wrong for D1 and D2.
- D1 and D2 are therefore kill tests only, with realistic costs and funding: a failure means REJECT, a success means nothing more than "may be frozen for forward observation". Neither can PASS. The Holm bound stays 0.05/9.
- D2 definition is registry row 77 only: app/new_strategy_screening.py::dual_thrust with the catalog portfolio rules. Row 266 (BTC/ETH F-77 grid) is a different rule and is not D2.
- D3 and D4 are unaffected.
