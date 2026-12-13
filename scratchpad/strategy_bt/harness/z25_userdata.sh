#!/bin/bash
# IAM-role bootstrap derived from Z23 r9. Only the controller deploys this script.
set -Eeuo pipefail
shutdown -h +660
repo=/home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=$repo/trading_data
export Z25_JOB_ROOT=$TRADING_DATA_DIR/z12/r12
export AWS_DEFAULT_REGION=ap-northeast-2
bucket=s3://coin-sprint-302263081555-apne2/z12/r12
uploader=
mkdir -p "$repo" /mnt/hdd2tb/trading_data
if [ ! -L "$TRADING_DATA_DIR" ]; then
  ln -s /mnt/hdd2tb/trading_data "$TRADING_DATA_DIR"
fi
[ "$(readlink "$TRADING_DATA_DIR")" = /mnt/hdd2tb/trading_data ]
mkdir -p "$Z25_JOB_ROOT"/{tmp,inputs,results,cache}
cd "$Z25_JOB_ROOT"
exec >boot.log 2>&1
export TMPDIR=$Z25_JOB_ROOT/tmp XDG_CACHE_HOME=$Z25_JOB_ROOT/cache PYTHONDONTWRITEBYTECODE=1
export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 ARROW_NUM_THREADS=1
harness=$repo/scratchpad/strategy_bt/harness
sync_closed() (
  flock -x 9
  # The runner only publishes fully written immutable receipts using rename.
  aws s3 sync results/ "$bucket/results/" --size-only --exclude '*' --include 'z25_*.receipt.json'
) 9>upload.lock
finish() {
  code=$?
  trap - EXIT
  set +e
  if [ -n "$uploader" ]; then
    kill "$uploader" 2>/dev/null
    wait "$uploader" 2>/dev/null
  fi
  if [ -f run.log ]; then
    sync_closed || code=1
    aws s3 cp run.log "$bucket/results/run.log" || code=1
  fi
  aws s3 cp boot.log "$bucket/results/boot.log" || code=1
  if [ "$code" -eq 0 ] && [ -f results/manifest.json ] && [ -f results/status.json ]; then
    aws s3 cp results/manifest.json "$bucket/results/manifest.json" || code=1
    if [ "$code" -eq 0 ]; then
      aws s3 cp results/status.json "$bucket/results/status.json" || code=1
    fi
  fi
  if [ "$code" -ne 0 ]; then
    printf '{"state":"failed","exit_code":%s,"g_pass":0}\n' "$code" |
      aws s3 cp - "$bucket/results/status.json"
  fi
  shutdown -h now
  exit "$code"
}
trap finish EXIT
dnf -y install python3.12 python3.12-pip
cat > sums.txt <<'EOT'
@Z25_SHA256SUMS@
EOT
for name in code.tar batch.json z25_inputs.json; do
  aws s3 cp "$bucket/input/$name" "inputs/$name"
done
(cd inputs && sha256sum -c ../sums.txt)
tar xf inputs/code.tar -C "$repo"
python3.12 -B -m venv "$repo/.venv"
"$repo/.venv/bin/python" -B -m pip install --only-binary=:all: --no-deps --requirement "$harness/z25_requirements.txt"
"$repo/.venv/bin/python" -B -m pip check
aws s3 sync "$bucket/results/" results/ --exclude '*' --include 'z25_*.receipt.json'
(
  while sleep 300; do
    sync_closed || echo 'checkpoint upload failed'
  done
) &
uploader=$!
NW=$(getconf _NPROCESSORS_ONLN)
if [ "$NW" -gt 16 ]; then NW=16; fi
timeout --signal=TERM --kill-after=20s 28800 \
  "$repo/.venv/bin/python" -B "$harness/z25_run.py" \
  "$Z25_JOB_ROOT/inputs" "$Z25_JOB_ROOT/results" --workers "$NW" >run.log 2>&1
