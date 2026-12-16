#!/usr/bin/env bash
# run_job.sh <job_dir> : checkpoint/resume runner. Idempotent, safe to kill and restart.
#   <job_dir>/job.cmds   one shard per line:  <id><TAB><shell command>   (# comments ok, id = [A-Za-z0-9_.-]+)
#   commands run with cwd=<job_dir>; they must write their outputs atomically (tmp + rename).
# Written state:  run.pid  exit_code  pids/<id>.pid  done/<id>.exit  done/<id>.ok  attempts/<id>  logs/<id>.log
# Env: WORKERS (2)  PER_WORKER_PEAK_MB (2048)  MEM_CAP_MB (6144)  MAX_ATTEMPTS (3)
# no set -u: empty associative arrays are unbound under it in bash 5.2
job=${1:?usage: run_job.sh <job_dir>}
cd "$job" || { echo "no such job dir: $job" >&2; exit 2; }
[ -f job.cmds ] || { echo "missing $job/job.cmds" >&2; exit 2; }
W=${WORKERS:-2}; PEAK=${PER_WORKER_PEAK_MB:-2048}; CAP=${MEM_CAP_MB:-6144}; MAXA=${MAX_ATTEMPTS:-3}
# sizing rule: workers x per-worker peak must stay under the cap with ~512MB headroom
if [ $((W * PEAK)) -ge $((CAP - 512)) ]; then
  echo "refusing: WORKERS($W) x PER_WORKER_PEAK_MB($PEAK) = $((W * PEAK)) >= cap $CAP - 512" >&2; exit 2
fi
mkdir -p pids done attempts logs
exec 9>.lock; flock -n 9 || { echo "another runner holds $job/.lock" >&2; exit 3; }
echo $$ > run.pid; rm -f exit_code
set -m                                   # each shard in its own process group so we can kill it whole
declare -A running                       # pid -> id
stop() { trap '' TERM INT
  for p in "${!running[@]}"; do kill -TERM -- "-$p" 2>/dev/null; echo $(( $(cat attempts/${running[$p]}) - 1 )) > attempts/${running[$p]}; done
  wait; exit 143; }
trap stop TERM INT
reap() { for p in "${!running[@]}"; do kill -0 "$p" 2>/dev/null || { wait "$p"; unset "running[$p]"; }; done; }
fail=0
while IFS=$'\t' read -r id cmd; do
  case "$id" in ''|\#*) continue ;; esac
  [[ "$id" =~ ^[A-Za-z0-9_.-]+$ ]] || { echo "bad shard id: $id" >&2; fail=1; continue; }
  [ -f "done/$id.ok" ] && continue                                   # finished shard: skip
  n=$(cat "attempts/$id" 2>/dev/null || echo 0)
  [ "$n" -ge "$MAXA" ] && { echo "shard $id exhausted $MAXA attempts, skipping" >&2; fail=1; continue; }
  while [ ${#running[@]} -ge "$W" ]; do wait -n 2>/dev/null; reap; done
  echo $((n + 1)) > "attempts/$id"; rm -f "done/$id.exit"
  ( bash -c "$cmd" > "logs/$id.log" 2>&1; rc=$?; echo $rc > "done/$id.exit"; [ $rc -eq 0 ] && touch "done/$id.ok" ) &
  running[$!]=$id; echo $! > "pids/$id.pid"
done < job.cmds
while [ ${#running[@]} -gt 0 ]; do wait -n 2>/dev/null; reap; done
# a shard counts only if its .ok exists
while IFS=$'\t' read -r id cmd; do
  case "$id" in ''|\#*) continue ;; esac
  [ -f "done/$id.ok" ] || fail=1
done < job.cmds
echo $fail > exit_code; exit $fail
