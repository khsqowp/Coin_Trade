"""Build the T2 AWS job directory. Offline: no AWS client, no credentials, no instance launch.

Usage: t2_make_job.py JOB_DIR --panel DEV_PANEL_NPZ --source-tar TICK_BARS_INPUT_TAR [--nshards 24] [--minutes 240]
The instance receives only the DEV-filtered panel (t2_panel_dev_1m.npz) and never the CONFIRM rows.
"""
import argparse
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import t2_core as C  # noqa: E402
import t2_grid as G  # noqa: E402

CODE_FILES = ("t2_core.py", "t2_grid.py", "t2_worker.py", "t2_prereg.md", "t2_prereg.sha256", "t2_test.py",
              "t2_requirements.txt")
S3_PREFIX = "z12/t2_20261216"
BUCKET = "s3://coin-sprint-302263081555-apne2"
REPO = "/home/noroot/CODE/Coin_Trade"
HARNESS = f"{REPO}/scratchpad/strategy_bt/harness"


def sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def code_tar() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name in CODE_FILES:
            data = (HERE / name).read_bytes()
            # relative to the instance repo root, so `tar xf code.tar -C $repo` lands in the harness folder
            info = tarfile.TarInfo(f"scratchpad/strategy_bt/harness/{name}")
            info.size = len(data)
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def userdata(shard: int, nshards: int, minutes: int, sums: str) -> str:
    return f"""#!/bin/bash
# T2 DEV shard {shard} of {nshards}. Boot script. Loader refuses CONFIRM rows; this panel is DEV-only.
set -Eeuo pipefail
shutdown -h +{minutes}
repo={REPO}
export TRADING_DATA_DIR=$repo/trading_data
export AWS_DEFAULT_REGION=ap-northeast-2
B={BUCKET}/{S3_PREFIX}
RUN=$TRADING_DATA_DIR/t2_run
mkdir -p "$repo" "$RUN/inputs" "$RUN/results"
cd "$RUN"
exec >boot.log 2>&1
finish() {{
  code=$?
  trap - EXIT
  set +e
  aws s3 cp boot.log "$B/shard{shard:03d}/boot.log"
  if [ -f run.log ]; then aws s3 cp run.log "$B/shard{shard:03d}/run.log"; fi
  aws s3 sync results/ "$B/shard{shard:03d}/results/"
  printf '{{"exit_code":%s}}\\n' "$code" | aws s3 cp - "$B/shard{shard:03d}/status.json"
  shutdown -h now
  exit "$code"
}}
trap finish EXIT
dnf -y install python3.12 python3.12-pip
aws s3 cp "$B/input/" inputs/ --recursive --exclude '*' --include code.tar --include t2_panel_dev_1m.npz --include SHA256SUMS
cat > inputs/SHA256SUMS.expected <<'EOT'
{sums}
EOT
(cd inputs && sha256sum -c SHA256SUMS.expected)
tar xf inputs/code.tar -C "$repo"
python3.12 -B -m venv "$repo/.venv"
"$repo/.venv/bin/python" -B -m pip install --only-binary=:all: --no-deps -r "{HARNESS}/t2_requirements.txt"
"$repo/.venv/bin/python" -B -m pip check
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
"$repo/.venv/bin/python" -B "{HARNESS}/t2_test.py" >tests.log 2>&1
aws s3 cp tests.log "$B/shard{shard:03d}/tests.log"
timeout {minutes * 60 - 1200} "$repo/.venv/bin/python" -B "{HARNESS}/t2_worker.py" inputs/t2_panel_dev_1m.npz results \\
  --shard {shard} --nshards {nshards} --workers "$(getconf _NPROCESSORS_ONLN)" >run.log 2>&1
"""


def build(job: Path, panel: Path, source_tar: Path, nshards: int, minutes: int):
    job.mkdir(parents=True, exist_ok=True)
    groups = G.groups()
    cells = G.cell_count()
    if cells != 399200:
        raise ValueError(f"cell count changed: {cells}")
    panel_blob = panel.read_bytes()
    code_blob = code_tar()
    inputs = {"code.tar": code_blob, "t2_panel_dev_1m.npz": panel_blob}
    sums = "\n".join(f"{sha(b)}  {n}" for n, b in inputs.items())
    (job / "inputs").mkdir(exist_ok=True)
    for name, blob in inputs.items():
        (job / "inputs" / name).write_bytes(blob)
    (job / "inputs" / "SHA256SUMS").write_text(sums + "\n")
    scripts = {}
    for k in range(nshards):
        text = userdata(k, nshards, minutes, sums)
        if len(text.encode()) >= 16384:
            raise ValueError("userdata too large")
        (job / f"userdata_shard{k:03d}.sh").write_text(text)
        scripts[k] = sha(text.encode())
    batch = dict(run_id="t2_20261216", dev_window=["2026-10-28", "2026-11-30"], confirm="LOCKED",
                 groups=len(groups), cells=cells, nshards=nshards, shard_scheme="group_index % nshards",
                 prereg_sha256=(HERE / "t2_prereg.sha256").read_text().strip(),
                 source_tar=dict(name=source_tar.name, sha256=sha(source_tar.read_bytes())),
                 panel=dict(name="t2_panel_dev_1m.npz", sha256=sha(panel_blob), bytes=len(panel_blob)),
                 s3_prefix=f"{BUCKET}/{S3_PREFIX}", userdata_sha256=scripts)
    (job / "batch.json").write_text(json.dumps(batch, indent=1, sort_keys=True))
    (job / "SHA256SUMS").write_text(sums + "\n")
    ready = dict(job=str(job), userdata_sha256=scripts, input_tar=source_tar.name,
                 input_tar_sha256=batch["source_tar"]["sha256"], panel_sha256=batch["panel"]["sha256"],
                 code_tar_sha256=sha(code_blob), expected_cells=cells, groups=len(groups), nshards=nshards,
                 s3_prefix_proposal=f"{BUCKET}/{S3_PREFIX}", aws_called=False, dev_only=True, confirm="LOCKED")
    (job / "JOB_READY.txt").write_text(json.dumps(ready, indent=1, sort_keys=True) + "\n")
    return ready


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--panel", required=True)
    ap.add_argument("--source-tar", required=True)
    ap.add_argument("--nshards", type=int, default=24)
    ap.add_argument("--minutes", type=int, default=240)
    a = ap.parse_args()
    print(json.dumps(build(Path(a.job), Path(a.panel), Path(a.source_tar), a.nshards, a.minutes), indent=1))
