#!/bin/bash
# usage: make_userdata.sh WORKER  -> userdata on stdout. Runner stops taking jobs 2026-12-23 13:30 KST (04:30Z); OS shutdown 13:58 KST (04:58Z).
set -eu
D=$(cd "$(dirname "$0")" && pwd); now=$(date +%s)
stop=$(date -u -d '2026-12-23 04:58:00' +%s); dl=$(date -u -d '2026-12-23 04:30:00' +%s)
[ "$stop" -gt "$((now + 600))" ] || { echo "too late to launch" >&2; exit 1; }
sed -e "s/@WORKER@/$1/g" -e "s/@SHUTDOWN_MIN@/$(( (stop - now) / 60 ))/" -e "s/@RUN_DEADLINE@/$dl/" -e "s/@JOB_TIMEOUT@/${JOB_TIMEOUT:-14400}/" "$D/userdata.tpl"
