#!/bin/bash
# Static pre-flight for a packed goal job. usage: preflight.sh WORKER JOBID
# Writes trading_data/cache/goal_20261223/preflight/<w>_<jobid>.txt ; first line PASS or FAIL.
set -u
W=$1; J=$2
G=/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223
D=$G/ready/$W/$J; O=$G/preflight/${W}_${J}.txt
mkdir -p "$G/preflight"
FAILS=(); WARNS=()
fail() { FAILS+=("$*"); }
warn() { WARNS+=("$*"); }
[ -f "$D/job.tar" ] || fail "job.tar missing"
if [ -f "$D/job.tar" ] && [ -f "$D/job.tar.sha256" ]; then
  ( cd "$D" && sha256sum -c job.tar.sha256 >/dev/null 2>&1 ) || fail "sha256 mismatch"
else
  fail "job.tar.sha256 missing"
fi
[ -f "$D/job.tar" ] || { printf 'FAIL %s\n' "${FAILS[*]}" > "$O"; cat "$O"; exit 1; }
T=$(mktemp -d "$G/preflight/tmp.XXXX"); trap 'rm -rf "$T"' EXIT
tar -tf "$D/job.tar" > "$T/list.txt"
tar -xf "$D/job.tar" -C "$T" 2>/dev/null || fail "tar extract failed"
# forbidden inputs / locked data, by name in archive listing and contents
grep -Eiq 'tick_bars_ext_input|confirm|locked' "$T/list.txt" && fail "archive lists forbidden name (ext/CONFIRM/locked)"
grep -Eil 'tick_bars_ext_input|CONFIRM|locked' -r "$T" --exclude-dir=.. 2>/dev/null | grep -v "$T/list.txt" | head -1 | grep -q . && fail "job content references ext/CONFIRM/locked path"
[ -f "$T/run.sh" ] || fail "run.sh missing at archive root"
if [ -f "$T/run.sh" ]; then
  bash -n "$T/run.sh" 2>"$T/syn.err" || fail "bash -n run.sh: $(head -1 "$T/syn.err")"
  grep -Eq '(^|[^A-Za-z_])(curl|wget|git clone|ssh|scp|rsync|aws |pip install|apt|dnf|npm )' "$T/run.sh" && fail "run.sh uses network/installer command"
  grep -Eq '\b(https?://|socket\.)' "$T/run.sh" && fail "run.sh references URL or socket"
  grep -Eq '(^|[^A-Za-z0-9_])/(home|Users|mnt|private|srv|opt|work)/' "$T/run.sh" && {
    grep -Eo '/(home|Users|mnt|private|srv|opt|work)/[^ "'\'';)]*' "$T/run.sh" | grep -Eqv '^/work/input' && fail "run.sh has absolute path not present on instance (only /work/input allowed)"
  }
  grep -Eq 'out/' "$T/run.sh" || warn "run.sh never mentions out/ (results must go to ./out/)"
  grep -Eqi 'EST_MIN[= ]*[0-9]+' "$T/run.sh" || warn "no EST_MIN estimate in run.sh"
  grep -Eqi 'SMOKE' "$T/run.sh" && warn "smoke flag present; not executed by this static check"
fi
# python imports must be stdlib or numpy/pandas/scipy/pyarrow
ALLOWED=$(python3 -I -c 'import sys;print(" ".join(sorted(sys.stdlib_module_names)))')
for m in $(grep -rhoE '^\s*(import|from)\s+[A-Za-z_][A-Za-z0-9_]*' "$T" --include='*.py' 2>/dev/null | awk '{print $2}' | sort -u); do
  case " $ALLOWED numpy pandas scipy pyarrow " in *" $m "*) ;; *) fail "non-allowed python import: $m";; esac
done
# worker sizing: OMP_NUM_THREADS=1 makes `nproc` print 1 on instances (32 real CPUs)
grep -REn '\bnproc\b' "$T" --include='*.sh' --include='*.py' 2>/dev/null | grep -v 'nproc --all' > "$T/nproc.txt"
grep -E 'Pool\(|max_workers|n_jobs|xargs -P|make -j|-j *\$|OMP_NUM_THREADS=\$\(nproc|cpu_count|=\$\(nproc' "$T/nproc.txt" | head -1 | grep -q . && fail "nproc sizes worker pool (returns 1 under OMP_NUM_THREADS=1); use os.cpu_count() or nproc --all"
[ -s "$T/nproc.txt" ] && warn "bare nproc used (returns 1 on instances); confirm it is informational only"
# estimated runtime sanity
EST=$(grep -Eoi 'EST_MIN[= ]*[0-9]+' "$T/run.sh" 2>/dev/null | grep -Eo '[0-9]+' | head -1)
if [ -n "${EST:-}" ]; then [ "$EST" -gt 1440 ] && warn "EST_MIN=$EST exceeds 24h"; fi
if [ ${#FAILS[@]} -eq 0 ]; then V=PASS; else V=FAIL; fi
{ if [ $V = PASS ]; then echo "PASS"; else echo "FAIL: ${FAILS[*]}"; fi
  echo "worker=$W job=$J checked=$(date '+%F %T %Z')"
  echo "files: $(wc -l < "$T/list.txt") entries"
  for w in "${WARNS[@]:-}"; do [ -n "$w" ] && echo "WARN: $w"; done
  echo "NOTE: static check only; no smoke run; runtime not estimated beyond EST_MIN"
} > "$O"
cat "$O"
[ $V = PASS ]
