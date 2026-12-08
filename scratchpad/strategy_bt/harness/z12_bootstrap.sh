#!/usr/bin/env bash
# Inject Z12_* values after the shebang and before this loader body.
set -Eeuo pipefail
set +x
umask 077

finish() {
    local code=$? state=failed
    trap - EXIT
    trap '' HUP INT TERM
    set +e
    [[ $code == 0 ]] && state=complete
    if [[ ${Z12_MARKER_PUT:-} == https://* ]]; then
        printf '{"state":"%s","exit_code":%d}\n' "$state" "$code" |
            curl --silent --fail --proto '=https' --max-time 20 --upload-file - \
                -- "$Z12_MARKER_PUT" >/dev/null 2>&1
    fi
    shutdown -h now
    exit "$code"
}
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

MAXMIN=${MAXMIN:-150}
[[ $MAXMIN =~ ^[1-9][0-9]{0,2}$ && $MAXMIN -le 150 ]]
shutdown -h "+$MAXMIN"

repo=/home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=$repo/trading_data
[[ ! -e $repo && ! -L $repo && ! -e /mnt/hdd2tb/trading_data && ! -L /mnt/hdd2tb/trading_data ]]
mkdir -p "$repo" /mnt/hdd2tb/trading_data
ln -s /mnt/hdd2tb/trading_data "$TRADING_DATA_DIR"
export Z12_JOB_ROOT=$TRADING_DATA_DIR/z12
mkdir -p "$Z12_JOB_ROOT"/{tmp,inputs,results,cache}
export TMPDIR=$Z12_JOB_ROOT/tmp XDG_CACHE_HOME=$Z12_JOB_ROOT/cache
export PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
cd "$Z12_JOB_ROOT"
# DNF manages the instance OS. Its configurable cache and log stay in the job root.
dnf -y --setopt="cachedir=$XDG_CACHE_HOME/dnf" --setopt="logdir=$Z12_JOB_ROOT" \
    install python3.11 python3.11-pip python3.12 python3.12-pip

fetch() {
    [[ $1 == https://* && $2 =~ ^[a-f0-9]{64}$ ]]
    curl --silent --fail --proto '=https' --retry 2 --max-time 120 --max-filesize 16777216 \
        --output "$3" -- "$1"
    printf '%s  %s\n' "$2" "$3" | sha256sum --check --status
}
fetch "${Z12_JOB_URL:?}" "${Z12_JOB_SHA256:?}" job.sh
fetch "${Z12_ENV_URL:?}" "${Z12_ENV_SHA256:?}" job.env
fetch "${Z12_IO_URL:?}" "${Z12_IO_SHA256:?}" z12_cloud_io.py
bash job.sh
