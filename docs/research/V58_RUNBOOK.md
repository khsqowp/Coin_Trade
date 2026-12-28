# V58 one-shot TEST runbook (not run)

Independent review 2026-12-28: APPROVE at ec14f9a. Run only after the user explicitly approves; the approval file `docs/research/V58_TEST_APPROVAL.txt` must record that approval. One shot.

```bash
cd /home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONIOENCODING=utf-8
RUN="/home/noroot/bin/safe_run --mem 3G .venv/bin/python -X utf8"
H=scratchpad/strategy_bt/harness

$RUN $H/V58_taker_test.py --dq-only          # 1. data quality only, no returns

# 2. backfill jobs from the receipt (BTCUSDT funding is always added: the runner needs one successful job)
JOBS=$($RUN - <<'PY'
import glob,json
r=json.load(open(sorted(glob.glob('trading_data/cache/v58_dq/2023-11-06_2026-05-31__*.json'))[-1]))
j={('BTCUSDT','funding')}
for v in r['data_quality']['by_lag'].values():
    a=v['attribution']
    j|={(s,'klines') for s in a['missing_open_by_symbol']}
    j|={(s,'funding') for s in a['no_funding_by_symbol']}
for s,k in sorted(j): print(f'--job {s}:{k}:2023-09-01:2026-05-31')
PY
)
$RUN $H/V58_backfill.py $JOBS

$RUN $H/V58_taker_test.py --dq-only          # 3. must show "passed": true; repeat 2-3 if new symbols appear
$RUN $H/V58_taker_test.py                    # 4. the one run
```

Stop rules: backfill exit 2 (403/429) wait and rerun; exit 1 check the manifest; if step 3 still fails and the exchange serves nothing more, stop (changing tolerances needs a new prereg).
Known limit: price holes in names never held do not show in the receipt.
After step 4: log with `scripts/research/registry.py` (prereg section 10).
