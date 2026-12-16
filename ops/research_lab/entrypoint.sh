#!/usr/bin/env bash
# Container PID 1 child (under tini). Resumes JOB_DIR from checkpoints; once finished or failed it idles
# so `restart: unless-stopped` never turns a failed job into a restart loop. Heartbeat feeds the healthcheck.
set -u
here=$(dirname "$(readlink -f "$0")")
touch /tmp/heartbeat
runner=
if [ -n "${JOB_DIR:-}" ]; then
  "$here/run_job.sh" "$JOB_DIR" &
  runner=$!
  trap 'kill -TERM "$runner" 2>/dev/null; wait "$runner"; exit 0' TERM INT
else
  echo "entrypoint: JOB_DIR empty, idling"
  trap 'exit 0' TERM INT
fi
while [ -z "$runner" ] || kill -0 "$runner" 2>/dev/null; do touch /tmp/heartbeat; sleep 15 & wait $!; done
wait "$runner"; echo "entrypoint: run_job.sh exited $?, idling (stop the container or change JOB_DIR to continue)"
while :; do touch /tmp/heartbeat; sleep 15 & wait $!; done
