# V26 result: trend, funding carry and catalog leaders on the point-in-time TRAIN universe

Verdict: no survivor in any family (24 + 24 + 21 = 69 configurations). Prereg `V26_PREREG_train_pit_reexamination.md` (058f126). Data strictly before 2023-11-06. Runners `V26_A.py`, `V26_B.py`, `V26_C.py`; outputs `trading_data/cache/v26_train/{A,B,C}/results.json`.

| Family | Select half (2020-03..2021-12) | Check half (2022-01..2023-11-05) | Survivors |
|---|---|---|---|
| A trend (12 long/flat, 12 long/short) | all 12 long/flat beat BTC at 10bp; 10 of 12 long/short positive | none of 24 beat its benchmark at 10bp | 0 |
| B funding carry (market neutral) | 24 of 24 positive | positive 16 of 24 at 10bp, 6 of 24 at 20bp (one-day fill); 13 and 4 with the delay | 0 |
| C catalog leaders (volume surge, Donchian70, Dual Thrust) | several beat BTC | all 21 lose money or about break even; all 7 Donchian variants lose less than BTC | 0 |

- Closest: `don_h30` beats BTC hold in all four cells (check CAGR about -1% against BTC -15%), but its only grid neighbour fails, so it is not a survivor.
- A: `A_L14_LS_V30` and `A_L14_LS_V90` have uncorrected bootstrap p about 0.02; Bonferroni p = 1.0 over 89 trials.
- Deviations: the fourth catalog leader is not run (its module loads later data); Donchian uses equal sizing; Dual Thrust long leg only; funding 1x at both costs; no Bonferroni statistic for B and C; 215 missing funding days in some volume-surge cells were treated as zero.
- The V25 trial count used by A lists family C of V25 as 0 trials, which may understate the multiplicity correction.
