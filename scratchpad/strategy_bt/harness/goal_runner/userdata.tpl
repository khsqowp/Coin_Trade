#!/bin/bash
set -Eeuo pipefail
shutdown -h +@SHUTDOWN_MIN@
B=s3://coin-sprint-302263081555-apne2/z12/goal_20261223
export AWS_DEFAULT_REGION=ap-northeast-2
W=/work; mkdir -p $W/input; cd $W
exec >boot.log 2>&1
finish() {
  code=$?
  trap - EXIT
  set +e
  aws s3 cp boot.log "$B/boot/@WORKER@.log"
  if [ "$code" -ne 0 ]; then printf '{"exit_code":%s}\n' "$code" | aws s3 cp - "$B/boot/@WORKER@.FAILED"; fi
  exit "$code"
}
trap finish EXIT
dnf -y install python3.12 python3.12-pip
aws s3 sync "$B/input/" input/
(cd input && sha256sum -c SHA256SUMS)
python3.12 -B -m venv "$W/venv"
"$W/venv/bin/python" -B -m pip install --only-binary=:all: --no-deps -r input/goal_requirements.txt
"$W/venv/bin/python" -B -m pip check
"$W/venv/bin/python" -B -c "import numpy,pandas,scipy,pyarrow"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
systemd-run --unit=goalrunner --setenv=PATH="$W/venv/bin:/usr/local/bin:/usr/bin:/bin" --setenv=AWS_DEFAULT_REGION=ap-northeast-2 \
  --setenv=OPENBLAS_NUM_THREADS=1 --setenv=OMP_NUM_THREADS=1 --setenv=MKL_NUM_THREADS=1 --setenv=JOB_TIMEOUT=@JOB_TIMEOUT@ \
  -p StandardOutput=file:$W/runner.log -p StandardError=file:$W/runner.log \
  bash "$W/input/runner.sh" "$B" @WORKER@ "$W" @RUN_DEADLINE@
printf 'boot-ok %s\n' "$(date -u +%FT%TZ)" | aws s3 cp - "$B/boot/@WORKER@.READY"
