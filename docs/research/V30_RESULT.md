# V30 RESULT: PIT TRAIN retest of frozen NEWI-38 (#271), NEWI-06 (#277), NEWI-06 + ATR stop (#288)

Scope: TRAIN_ONLY_NOT_G. Data before 2023-11-06 only. No TEST, no hold-out, no registry write, no AWS.
Prereg: docs/research/V30_PREREG_newi06_38_pit.md (sha256 prefix 49e886a480ea4445). Runner: scratchpad/strategy_bt/harness/V30_newi06_38.py (sha256 prefix 86712ec98b3cdb2f). Output: trading_data/cache/v30_train/results.json (sha256 prefix 9316d18615abcad8).

## Verdict

All three frozen centre cells FAIL the pre-registered pass rule on the PIT top-45 USDT-M universe. #271 fails all 6 checks; #277 and #288 each fail 5 of 6 (both pass the 2022 BTC-relative check).

| Rule (centre cell) | H1 2020-03..2021-12: net, PF, trades, MDD | H2 2022-01..2023-11-05: net, PF, trades, MDD |
|---|---|---|
| #271 NEWI-38 (5d, ATR x3.0) | +222%, 3.90, 23, 0.69 | -55%, 0.33, 40, 0.81 |
| #277 NEWI-06 (1.25, 0.85) | +182%, 1.69, 58, 0.57 | -45%, 0.60, 91, 0.77 |
| #288 NEWI-06 + ATR x3 (1.25, 0.85) | +335%, 1.84, 69, 0.55 | -55%, 0.50, 92, 0.69 |

Benchmarks: BTC hold H1 +452%, H2 -24%. BTC 2022 -64%. Strategy 2022: #271 -75% (fails), #277 -64% (passes, marginally), #288 -58% (passes).

Base scenario (10bp one way, next-open fill). Trade counts are completed legs.

## Checks, centre cells

- (a) net > BTC hold in both halves: fails for all three (H1 is far below BTC hold, H2 is negative against BTC -24%).
- (b) 2022 strategy return > BTC 2022: passes for #277 and #288, fails for #271.
- (c) PF >= 1.3 and trades >= 20 per half, pooled trades >= 60 and EV >= 15bp: fails for all (H2 PF is below 1.3 in every rule).
- (d) MDD <= 0.40 per half: fails for all (H1 0.55 to 0.69, H2 0.69 to 0.81).
- (e) 20bp, one-day delay and 20bp+delay net > 0 in both halves: fails for all (H2 is negative in every cost scenario).
- (f) neighbour flatness >= 0.70 in both halves: fails for all; the H2 centre net is negative, so flatness is null.

Neighbourhood: all 15 cells are positive in H1 and all 15 are negative in H2 (base scenario).

## Method notes

- Universe: PIT top-45 USDT-M by 30-day median quote volume from `trading_data/cache/v26_train/C/panel.pkl` (max date asserted 2023-11-05). Delisted coins included via flat pad rows, treated as non-real. Held positions are closed at the pad open (last close).
- Quote volume re-read from the UM 1d zips (rows at or after the cutoff dropped at parse). Funding is signed, daily sum of settlements. Long-only, 1x.
- 15 cell-settings were run (3 rules x 5 cells), 4 scenarios each, 2 halves. Per the prereg, the denominator is not updated here; the coordinator decides the registry write.

## Caveats

- This is a retest on a different universe (PIT top-45 USDT-M) than the original fixed lists. It is not a like-for-like replication: the original #277 grid had median PF 2.03 on the fixed list, versus 1.69 for the centre cell in H1 here.
- Before the reported run, the runner was fixed twice. (1) An accounting bug: a gap day inside a coin's history was treated as a delisting and produced NaN cash. Fix: forced exit only after the coin's last real bar, and gap days valued at the last close. (2) A serialisation bug for numpy booleans. No parameter, grid, cost, benchmark or pass rule changed; the prereg was not edited. The earlier aborted runs printed partial H1 numbers, which were discarded.
- Daily funding approximation and single-day fills, as stated in the prereg.

## Registry implication (for the coordinator)

If recorded, rows #271, #277 and #288 would move from VALIDATION_REQUIRED to a failed PIT retest. None should be promoted. The fixed-list findings do not survive the PIT universe in TRAIN.
