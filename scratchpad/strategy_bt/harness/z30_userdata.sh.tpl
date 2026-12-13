#!/bin/bash
# Z30 IAM-role boot script.
set -Eeuo pipefail
shutdown -h +660
repo=/home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=$repo/trading_data
export Z12_JOB_ROOT=$TRADING_DATA_DIR/z12/@RUN@
export AWS_DEFAULT_REGION=ap-northeast-2
B=s3://coin-sprint-302263081555-apne2/z12/@RUN@
uploader=
mkdir -p "$repo" /mnt/hdd2tb/trading_data
if [ ! -L "$TRADING_DATA_DIR" ]; then
  ln -s /mnt/hdd2tb/trading_data "$TRADING_DATA_DIR"
fi
mkdir -p "$Z12_JOB_ROOT"/{tmp,inputs,results,cache,upload}
cd "$Z12_JOB_ROOT"
exec >boot.log 2>&1
export TMPDIR=$Z12_JOB_ROOT/tmp XDG_CACHE_HOME=$Z12_JOB_ROOT/cache PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 ARROW_NUM_THREADS=1
harness=$repo/scratchpad/strategy_bt/harness
sync_closed() (
  flock -x 9 || exit 1
  "$repo/.venv/bin/python" -B "$harness/z15_checkpoint.py" "$Z12_JOB_ROOT/results" "$Z12_JOB_ROOT/upload" || exit 1
  [ -f upload/z12_binding.json ] || exit 0
  # Receipt and binding objects must reach S3 before any corresponding Parquet.
  aws s3 sync upload/ "$B/results/" --exclude '*' --include 'z12_binding.json' --include '*.receipt.json' || exit 1
  aws s3 sync upload/ "$B/results/" --exclude '*' --include 'z8_*.parquet' || exit 1
  aws s3 cp upload/progress.json "$B/results/progress.json"
) 9>upload.lock
finish() {
  code=$?
  trap - EXIT
  set +e
  if [ -n "$uploader" ]; then kill "$uploader" 2>/dev/null; fi
  if [ -x "$repo/.venv/bin/python" ] && [ -f "$harness/z15_checkpoint.py" ]; then
    sync_closed || code=1
    if [ -f results/manifest.json ]; then
      aws s3 cp results/manifest.json "$B/results/manifest.json" || code=1
    fi
  fi
  if [ -f run.log ]; then aws s3 cp run.log "$B/results/run.log" || code=1; fi
  aws s3 cp boot.log "$B/results/boot.log" || code=1
  printf '{"exit_code":%s}\n' "$code" | aws s3 cp - "$B/results/status.json"
  shutdown -h now
  exit "$code"
}
trap finish EXIT
dnf -y install python3.12 python3.12-pip
aws s3 cp "$B/input/" inputs/ --recursive --exclude '*' --include code.tar --include batch.json --include seed.tar --include 'z8_k3_*.parquet' --include z30_liquidity.npz
cat > sums.txt <<EOT
@SUMS@
EOT
(cd inputs && sha256sum -c ../sums.txt)
tar xf inputs/code.tar -C "$repo"
python3.12 -B -m venv "$repo/.venv"
"$repo/.venv/bin/python" -B -m pip install --only-binary=:all: --no-deps --requirement "$harness/z12_requirements.txt"
"$repo/.venv/bin/python" -B -m pip check
aws s3 sync "$B/results/" results/ --exclude '*' --include 'z12_binding.json' --include 'z8_*.parquet' --include 'z8_*.receipt.json'
tar xf inputs/seed.tar -C results --skip-old-files
(
  while sleep 300; do
    sync_closed || echo 'checkpoint upload failed'
  done
) &
uploader=$!
# Respect the planned worker count bounded by online CPUs.
ONLN=$(getconf _NPROCESSORS_ONLN)
NW=@WORKERS@
if [ "$NW" -gt "$ONLN" ]; then NW=$ONLN; fi
export Z30_CLOUD_RUNTIME=1

"$repo/.venv/bin/python" -B "$harness/z30_run.py" \
  "$Z12_JOB_ROOT/inputs" "$Z12_JOB_ROOT/inputs/batch.json" "$Z12_JOB_ROOT/results" --workers "$NW" >run.log 2>&1
