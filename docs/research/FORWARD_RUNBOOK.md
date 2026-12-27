# Forward scorers: manual runbook

Run by hand on the Linux server only. No cron, no scheduler, no automation. Public Binance REST, no key, no orders.
Every python run goes through safe_run. Frozen rules are not changed by any command here.

## Common prefix
```
cd /home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONIOENCODING=utf-8
H=scratchpad/strategy_bt/harness
PY="/home/noroot/bin/safe_run --mem 3G .venv/bin/python -X utf8"
```
A fetch that gets HTTP 403 or 429 stops immediately (no retry). Do not work around it.

## Scorers
| Scorer | Candidates | Selfcheck | Live steps (manual, in order) | Record |
|---|---|---|---|---|
| `forward_score.py` | F4, F9, F11 | `--selfcheck [--rules f4,f9,f11]` | `(no args)` records 2026-12-24..last complete day | `cache/forward/{F4,F9,F11}.json` |
| `forward_score_f10.py` | F10 | `--selfcheck` | `[--as-of YYYY-MM-DD]` (selfcheck runs first every time) | `cache/forward/F10.json` |
| `forward_score_rot.py` | F12, F13, F14 | `--selfcheck` (F12), `--selfcheck-f14` (F14), `--guard-test` (F13) | `--fetch` then `--score` | `cache/forward/{F12,F13,F14}.json` |
| `forward_score_core.py` | F15, F16 | `--selfcheck` | `--fetch` (same store as rot) then `--score` | `cache/forward/{F15,F16}.json` |
| `forward_score_taker.py` | F17 | `--selfcheck` | `--fetch` then `--score` | `cache/forward/F17.json` |

Record start: F4/F9/F11/F10/F12-F14 from 2026-12-24; F15/F16/F17 from 2026-12-25. Before those dates `--score` writes nothing new (F17 writes an empty record).

## Commands
Selfchecks (no fetch, TRAIN or study archives only):
```
$PY $H/forward_score.py --selfcheck --rules f4
$PY $H/forward_score.py --selfcheck --rules f9
$PY $H/forward_score.py --selfcheck --rules f11
$PY $H/forward_score_f10.py --selfcheck
$PY $H/forward_score_rot.py --selfcheck
$PY $H/forward_score_rot.py --selfcheck-f14
$PY $H/forward_score_rot.py --guard-test
$PY $H/forward_score_core.py --selfcheck
$PY $H/forward_score_taker.py --selfcheck
```
Live (only on the day you decide to record; these fetch public data and write records):
```
$PY $H/forward_score.py
$PY $H/forward_score_f10.py
$PY $H/forward_score_rot.py --fetch
$PY $H/forward_score_rot.py --score
$PY $H/forward_score_core.py --score          # after the rot --fetch above (shared store)
$PY $H/forward_score_taker.py --fetch
$PY $H/forward_score_taker.py --score
```
Status line per candidate (reads the rc files of a run log dir and the records):
```
$PY $H/forward_status.py <log dir>
```

## Exit codes
- selfcheck: 0 = all checks within tolerance, 1 = a check missed (the scorer prints which one).
- `--score`: 1 = refused, nothing written (incomplete fetch, missing data, stopped fetch); 2 = overlap mismatch, old record kept.
- `--fetch`: 2 = stopped on 403/429 (rot).
- F10: `REFUSED: ...` and exit 1 when the sleeve cannot be formed.

## Last selfcheck run (2026-12-27, server, selfcheck commands above)
| Scorer | Result | Note |
|---|---|---|
| F4 | PASS (3/3) | |
| F9 | PASS (7/7) | |
| F10 | PASS (5/5 rules within 2 pp) | |
| F11 | PASS (23/23) | |
| F12 | **FAIL** | F12 engine vs audit (30.4/18.6 fixed, 55.1/40.0 drift) misses by 11 to 15 pp. The V14_A check passes. Pre-existing: the safety edit only added the non-zero exit. Not fixed; rule frozen. |
| F13 | not run | `--guard-test` not run in this pass |
| F14 | PASS (within 2 pp) | |
| F15 / F16 | PASS (`all_match` true) | shared selfcheck |
| F17 | PASS (exit 0) | |

Do not record F12 until the F12 selfcheck mismatch is explained. `--score` for rot does not run `--selfcheck` automatically.

## Not covered here
- No live fetch or scoring was run in this pass. Records for December 2026 were not computed.
- `forward_run_all.sh` (draft) and `forward_replay_train.py` (draft) are not part of this runbook. The run-all script also runs the live steps.
