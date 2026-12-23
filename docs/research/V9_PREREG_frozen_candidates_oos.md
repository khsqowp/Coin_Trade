# V9 prereg: frozen 2020-2023 coin candidates on 2023-11..2026-11 (2026-12-23, before any of the four was run there)

Family of five tests: C1 I37-05, C2 I06-05, C3 C12-08, C4 C28-06, and V8 funding-2d (already run, p 0.044, counted in the family).

Rules and symbol lists exactly as frozen in the training harness (hx_coin and the NEWI-37 and NEWI-06 runners). No parameter, universe or filter change.

Parity gate, per candidate, before its new window is computed: rebuilt on the newly downloaded daily data over its training span, net return within 25 percent of the reported value (relative) and, where a saved daily series exists, correlation at least 0.97. A candidate that cannot pass parity is NOT_EVALUABLE; the gate is not loosened.

New window: 2023-11-01..2026-11-30, warmed up from earlier data, trading from 2023-11-01, costs 6 bp per side as in training, funding from records.

Criteria: G1 net above zero at 6 bp; G2 above zero at 12 bp and with one extra bar of delay; G3 one-sided p from 1,000 circular shifts of the signal; G4 positive in at least two of the three 12-month periods. Where a rule rebalances every n days, all n start offsets are run and the average decides (no start day is chosen).

Family decision: Holm at 0.05 across the five G3 p-values. A candidate needs G1, G2, G4 and Holm to be a FORWARD_CANDIDATE; otherwise REJECT. BTC hold and BTC plus half the sleeve are reported only.

These prices were loaded before for other hypotheses, so a pass is a candidate, never confirmation.
