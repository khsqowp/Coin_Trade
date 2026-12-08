#!/bin/bash
# Template for the EC2 user-data used by the IAM-role (no presigned URL) path. Render: replace @RUN@ and @SUMS@.
set -Eeuo pipefail
exec >/var/log/z12-boot.log 2>&1
set -x
B=s3://coin-sprint-302263081555-apne2/z12/@RUN@
export AWS_DEFAULT_REGION=ap-northeast-2
shutdown -h +150
repo=/home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=$repo/trading_data
export Z12_JOB_ROOT=$TRADING_DATA_DIR/z12
finish() {
  code=$?; trap - EXIT; set +e
  aws s3 cp /var/log/z12-boot.log $B/results/boot.log
  if [ -f $Z12_JOB_ROOT/results/run.log ]; then aws s3 cp $Z12_JOB_ROOT/results/run.log $B/results/run.log; fi
  echo "{\"exit_code\": $code}" | aws s3 cp - $B/results/status.json
  shutdown -h now
}
trap finish EXIT
mkdir -p $repo /mnt/hdd2tb/trading_data
ln -s /mnt/hdd2tb/trading_data $repo/trading_data
mkdir -p $Z12_JOB_ROOT/tmp $Z12_JOB_ROOT/inputs $Z12_JOB_ROOT/results $Z12_JOB_ROOT/cache
export TMPDIR=$Z12_JOB_ROOT/tmp XDG_CACHE_HOME=$Z12_JOB_ROOT/cache PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 ARROW_NUM_THREADS=1
cd $Z12_JOB_ROOT
dnf -y install python3.12 python3.12-pip
aws s3 cp $B/inputs/ inputs/ --recursive
cat > sums.txt <<EOT
@SUMS@
EOT
(cd inputs && sha256sum -c ../sums.txt)
tar xf inputs/code.tar -C $repo
harness=$repo/scratchpad/strategy_bt/harness
python3.12 -B -m venv $repo/.venv
$repo/.venv/bin/python -B -m pip install --only-binary=:all: --no-deps --requirement $harness/z12_requirements.txt
$repo/.venv/bin/python -B -m pip check
# nproc honours OMP_NUM_THREADS=1, so count CPUs with getconf.
NW=$(getconf _NPROCESSORS_ONLN)
code=0
$repo/.venv/bin/python -B $harness/z12_standalone_run.py $Z12_JOB_ROOT/inputs $Z12_JOB_ROOT/inputs/batch.json $Z12_JOB_ROOT/results --workers $NW > $Z12_JOB_ROOT/run.log 2>&1 || code=$?
cp $Z12_JOB_ROOT/run.log $Z12_JOB_ROOT/results/run.log || true
aws s3 cp $Z12_JOB_ROOT/results/ $B/results/ --recursive
exit $code
