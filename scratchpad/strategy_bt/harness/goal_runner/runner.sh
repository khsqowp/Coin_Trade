#!/bin/bash
# Polls $P/jobs/$WK/<id>/READY, runs job.tar's run.sh, syncs ./out to $P/results/$WK/<id>/.
# usage: runner.sh S3_PREFIX WORKER WORKDIR DEADLINE_EPOCH   (env JOB_TIMEOUT secs, default 7200)
set -u
P=$1; WK=$2; W=$3; DL=$4
mkdir -p "$W"
run_job() {
  local k=$1 d="$W/$1" rc=""
  mkdir -p "$d/out"
  if ! { aws s3 cp "$P/jobs/$WK/$k/job.tar" "$d/job.tar" >/dev/null && aws s3 cp "$P/jobs/$WK/$k/job.tar.sha256" "$d/job.tar.sha256" >/dev/null; }; then rc=97; fi
  if [ -z "$rc" ]; then (cd "$d" && sha256sum -c job.tar.sha256 >out/sha.log 2>&1) || rc=98; fi
  if [ -z "$rc" ]; then
    tar xf "$d/job.tar" -C "$d" && (cd "$d" && P=$P WK=$WK INPUT=$W/input timeout "${JOB_TIMEOUT:-7200}" bash run.sh >out/run.log 2>&1); rc=$?
  fi
  aws s3 sync "$d/out" "$P/results/$WK/$k/" >/dev/null
  printf '{"exit_code":%s,"end":%s}\n' "$rc" "$(date +%s)" | aws s3 cp - "$P/results/$WK/$k/STATUS" >/dev/null
}
while [ "$(date +%s)" -lt "$DL" ]; do
  date +%s | aws s3 cp - "$P/heartbeat/$WK" >/dev/null 2>&1
  for k in $(aws s3 ls "$P/jobs/$WK/" 2>/dev/null | awk '/PRE/{print $2}' | tr -d /); do
    aws s3 ls "$P/jobs/$WK/$k/READY" >/dev/null 2>&1 || continue
    aws s3 ls "$P/results/$WK/$k/STATUS" >/dev/null 2>&1 && continue
    run_job "$k"
  done
  sleep "${POLL:-20}"
done
echo deadline-reached
