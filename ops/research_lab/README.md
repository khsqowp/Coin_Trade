# research_lab: memory-capped research worker (server only)

For **steady small/medium jobs** that should run for hours to a day on the server when AWS credits are gone.
Huge grids still go to AWS while credits last. The server only has about 8 GB spare because collectors and live
trading run 24/7, so this container is hard-capped and is the first thing the OOM killer takes.

Limits (see `docker-compose.yml`): project `research_lab`, container `research_worker`, 6 GB RAM and no swap
(`mem_limit` = `memswap_limit`), 8 CPUs, 512 pids, `oom_score_adj` 500, read-only root fs, no capabilities, 512 MB tmpfs `/tmp`
(counts against the 6 GB). Mounts, all at the same absolute paths as on the host:
repo read-only, `scratchpad/strategy_bt` read-write (harness output), `/mnt/hdd2tb/trading_data` read-write
(the repo `trading_data` symlink points there), `/mnt/hdd2tb/tick_archive` read-only.
`TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data` is preset.

## Job format

A job is a directory (put it under `trading_data/research_jobs/<name>/`) holding `job.cmds`, one shard per line:

    <id><TAB><shell command>        # id = [A-Za-z0-9_.-]+, '#' lines ignored

Commands run with cwd = the job dir and must write outputs atomically (write tmp, then rename) so a killed shard
leaves nothing half-finished. `ba5_worker.py`-style shard workers fit directly.

## Launch

    ssh linuxserver   # or: ssh -i ~/.ssh/id_ed25519_linuxserver -o IdentitiesOnly=yes noroot@100.67.12.32
    cd /home/noroot/CODE/Coin_Trade
    JOB_DIR=/home/noroot/CODE/Coin_Trade/trading_data/research_jobs/<name> WORKERS=2 PER_WORKER_PEAK_MB=2048 \
      docker compose -p research_lab -f ops/research_lab/docker-compose.yml up -d

Rebuild after changing `requirements-lab.txt`: `docker compose -p research_lab -f ops/research_lab/docker-compose.yml build`
(do not build during a heavy run). Without `JOB_DIR` the container just idles.

## Checkpoint / resume (`run_job.sh <job_dir>`)

Idempotent. A shard with `done/<id>.ok` is skipped. State written in the job dir:
`run.pid`, `exit_code` (0 = all shards ok, 1 = some failed), `pids/<id>.pid`, `done/<id>.exit`, `done/<id>.ok`,
`attempts/<id>`, `logs/<id>.log`. A shard is tried at most `MAX_ATTEMPTS` (3) times. A graceful stop does not
use up an attempt. A job dir is locked (`.lock`) so two runners cannot share it.
After a reboot, a docker restart or an OOM kill, `restart: unless-stopped` brings the container back and the entrypoint
resumes where it left off. When the job is done (or only failed shards remain) the container idles with a heartbeat instead of
restarting in a loop. Check progress: `ls done/*.ok | wc -l`, `cat exit_code`, `docker logs research_worker`,
`docker ps` (health).

## Memory sizing rule

`WORKERS x PER_WORKER_PEAK_MB < 6144 - 512`. `run_job.sh` refuses to start otherwise (`WORKERS=3` at 2048 MB is refused).
Measure the per-worker peak (RSS incl. pyarrow buffers) on one shard first. Single-thread BLAS is preset
(`OMP_NUM_THREADS=1` etc.), so scale with WORKERS, not threads. If a worker still exceeds the cap the kernel kills only a
process inside the container; that shard fails and is retried, collectors are untouched.

## Stop

    docker compose -p research_lab -f ops/research_lab/docker-compose.yml stop     # keeps state, resumes on next up
    docker compose -p research_lab -f ops/research_lab/docker-compose.yml down     # removes the container only

`stop` sends SIGTERM, shards are killed as process groups, and checkpoints stay valid. Never run these against other
compose projects, and do not use `docker system prune`.

## Verified (2026-12-16)

Image `research_lab:1` (python 3.12.16 slim pinned by digest, numpy 2.5.5, pandas 3.1.1, pyarrow 26.0.1, scipy 1.18.1,
statsmodels 0.15.0). cgroup `memory.max` = 6442450944, `memory.swap.max` = 0. The 6 GB allocation itself was not exercised
to protect the host; the same flags at a 1 GB ceiling were killed at about 1 GB (`OOMKilled=true`, exit 137) while every other
container stayed up and host available memory stayed about 8.5 GB.
