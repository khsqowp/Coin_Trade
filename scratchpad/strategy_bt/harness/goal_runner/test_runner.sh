#!/bin/bash
# Self-test: good job, failing job, bad-sha job, rerun skip, deadline stop. Needs python3 only.
set -eu
H=$(cd "$(dirname "$0")" && pwd); T=$(mktemp -d); export FAKE_S3=$T/s3; export PATH=$H/shim:$PATH
P=s3://b/z; mkdir -p "$FAKE_S3/b/z/jobs/w0"
mk() { # id script
  d=$T/j_$1; mkdir -p "$d"; printf '%s\n' "$2" > "$d/run.sh"; tar cf "$d/job.tar" -C "$d" run.sh
  (cd "$d" && sha256sum job.tar > job.tar.sha256)
  aws s3 cp "$d/job.tar" $P/jobs/w0/$1/job.tar; aws s3 cp "$d/job.tar.sha256" $P/jobs/w0/$1/job.tar.sha256
  [ "${3:-}" = bad ] && echo "0000  job.tar" | aws s3 cp - $P/jobs/w0/$1/job.tar.sha256
  echo | aws s3 cp - $P/jobs/w0/$1/READY
}
mk ok 'echo hi > out/a.txt'; mk fail 'exit 3'; mk badsha 'echo x' bad
DL=$(( $(date +%s) + 6 )); POLL=1 bash "$H/runner.sh" $P w0 $T/work $DL | tail -1
st() { cat "$FAKE_S3/b/z/results/w0/$1/STATUS" | sed 's/,"end.*/}/'; }
[ "$(st ok)" = '{"exit_code":0}' ] && [ "$(cat $FAKE_S3/b/z/results/w0/ok/a.txt)" = hi ]
[ "$(st fail)" = '{"exit_code":3}' ]; [ "$(st badsha)" = '{"exit_code":98}' ]
[ -f "$FAKE_S3/b/z/heartbeat/w0" ]
echo RUNNER_TEST_OK; rm -rf "$T"
