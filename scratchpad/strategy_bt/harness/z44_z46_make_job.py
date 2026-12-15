"""Offline r46 packaging. No AWS client or credentials."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile

from ba5_common import atomic, data, digest, encode, repo_root
from z22_make_job import add
from z30_make_job import undefined_names
from z44_z46_run import JOB, K, PIN, snapshot

HERE = Path(__file__).resolve().parent


def archive():
    files = [HERE/name for name in ("z44_z46_run.py", "z44_z46_worker.py", "ba5_common.py",
             "rm0_contract.py", "z46_prereg.md", "z12_requirements.txt")]
    files.append(HERE.parent/"orderblock_loop/research_paths.py")
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for path in files:
            add(tar, str(path.relative_to(repo_root())), path.read_bytes())
    return buf.getvalue()


def userdata(sums):
    tpl = (HERE/"z36_userdata.sh.tpl").read_text()
    header = tpl.split("sync_closed()")[0].replace("Z36", "Z46")
    setup = tpl[tpl.index("dnf -y"):tpl.index('aws s3 sync "$B/results/"')]
    setup = setup.replace("--include seed.tar --include 'z8_k3_*.parquet'", "--include '*.npz'")
    finish = """
finish() {
  code=$?
  trap - EXIT
  set +e
  aws s3 sync results/ "$B/results/" || code=1
  if [ -f run.log ]; then aws s3 cp run.log "$B/results/run.log" || code=1; fi
  printf '{"exit_code":%s}' "$code" | aws s3 cp - "$B/results/status.json"
  shutdown -h now
  exit "$code"
}
trap finish EXIT
"""
    run = tpl[tpl.index("# Respect"):].replace("Z36_CLOUD_RUNTIME", "Z46_CLOUD_RUNTIME")
    run = run.replace("z36_run.py", "z44_z46_run.py").replace('"$repo/.venv/bin/python"', 'timeout 28800 "$repo/.venv/bin/python"')
    return (header+finish+setup+run).replace("@RUN@", "r46").replace("@SUMS@", sums).replace("@WORKERS@", "16")


def build(job, inputs):
    spec = dict(pin=PIN, k=K)
    for phase, hours in (("train", 26280), ("early", 7296)):
        spec[phase] = digest(data(inputs/f"{phase}.npz").read_bytes())
        bars, spot, years = snapshot(inputs, phase, spec)
        if bars.shape != (hours, 4, 9) or len(spot) != hours or len(years) != hours:
            raise ValueError((phase, bars.shape))
    atomic(inputs/"batch.json", encode(spec))
    atomic(inputs/"code.tar", archive())
    index = {}
    for name in ("train.npz", "early.npz", "batch.json", "code.tar"):
        path = data(inputs/name)
        blob = path.read_bytes()
        index[name] = dict(key=f"z12/r46/input/{name}", file=str(path), sha256=digest(blob), bytes=len(blob))
    sums = "\n".join(f"{item['sha256']}  {name}" for name, item in index.items())
    script = userdata(sums).encode()
    if len(script) >= 16384 or b"Z46_CLOUD_RUNTIME=1" not in script:
        raise ValueError("cloud environment")
    atomic(job/"userdata.sh", script)
    atomic(job/"SHA256SUMS", (sums+"\n").encode())
    inventory = dict(run_id="r46", prefix="z12/r46", input=index, cells=38406, settings=K,
                     deadline_seconds=28800, shutdown_minutes=660, marker_key="z12/r46/results/status.json",
                     g_pass=0, userdata=dict(sha256=digest(script), bytes=len(script), file=str(job/"userdata.sh")))
    atomic(job/"inventory.json", encode(inventory))


def seal(job, inputs):
    issues = [x for f in HERE.glob("z44_z46_*.py") for x in undefined_names(f)]
    if issues:
        raise ValueError(issues)
    manifest = json.loads(data(job/"snapshot_smoke/manifest.json").read_bytes())
    if (not manifest["smoke"] or not manifest["snapshot_smoke"] or manifest["pin"] != PIN
            or manifest["ledger"]["cells_counted_in_denominator"] != 106):
        raise ValueError("smoke")
    inventory = json.loads(data(job/"inventory.json").read_bytes())
    for name, item in inventory["input"].items():
        if digest(data(inputs/name).read_bytes()) != item["sha256"]:
            raise ValueError(name)
    if archive() != data(inputs/"code.tar").read_bytes():
        raise ValueError("archive changed")
    atomic(job/"JOB_READY.txt", encode(dict(ready=True, status="READY", run="r46", k=K, smoke=manifest, ast=issues,
           code_tar_sha256=inventory["input"]["code.tar"]["sha256"],
           inventory_sha256=digest(encode(inventory)), aws_called=False, g_pass=0))+b"\n")


def block(job, inputs, reason):
    """Mark the rebuilt package as not runnable. Never claims readiness."""
    inventory = json.loads(data(job/"inventory.json").read_bytes())
    code = inventory["input"]["code.tar"]["sha256"]
    if archive() != data(inputs/"code.tar").read_bytes() or digest(archive()) != code:
        raise ValueError("archive changed")
    atomic(job/"JOB_READY.txt", encode(dict(ready=False, run="r46", status="BLOCKED", reason=reason,
           code_tar_sha256=code, inventory_sha256=digest(encode(inventory)), pin=PIN,
           aws_called=False, g_pass=0))+b"\n")


if __name__ == "__main__":
    root = data(JOB)
    if sys.argv[1] == "block":
        block(root, data(root/"inputs"), sys.argv[2])
    else:
        {"build": build, "seal": seal}[sys.argv[1]](root, data(root/"inputs"))
