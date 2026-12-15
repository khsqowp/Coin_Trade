"""Offline r55 packaging. No AWS client or credentials."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile

from ba5_common import atomic, data, digest, encode, repo_root
from z22_make_job import add
from z30_make_job import undefined_names
from z44_z55_run import JOB, K, PIN, snapshot

HERE = Path(__file__).resolve().parent


def archive():
    files = [HERE/name for name in ("z44_z55_run.py", "z44_z55_worker.py", "ba5_common.py",
             "rm0_contract.py", "z55_prereg.md", "z12_requirements.txt")]
    files.append(HERE.parent/"orderblock_loop/research_paths.py")
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for path in files:
            add(tar, str(path.relative_to(repo_root())), path.read_bytes())
    return buf.getvalue()


def userdata(sums):
    tpl = (HERE/"z36_userdata.sh.tpl").read_text()
    header = tpl.split("sync_closed()")[0].replace("Z36", "Z55")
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
    run = tpl[tpl.index("# Respect"):].replace("Z36_CLOUD_RUNTIME", "Z55_CLOUD_RUNTIME")
    run = run.replace("z36_run.py", "z44_z55_run.py").replace('"$repo/.venv/bin/python"', 'timeout 19800 "$repo/.venv/bin/python"')
    return (header+finish+setup+run).replace("+660", "+360").replace("@RUN@", "r55").replace("@SUMS@", sums).replace("@WORKERS@", "16")


def build(job, inputs):
    spec = dict(pin=PIN, k=K, archive=digest(archive()))
    for phase in "CBA":
        spec[phase] = digest(data(inputs/f"{phase}.npz").read_bytes())
        snapshot(inputs, phase, spec)
    atomic(inputs/"batch.json", encode(spec))
    atomic(inputs/"code.tar", archive())
    index = {}
    for name in ("C.npz", "B.npz", "A.npz", "batch.json", "code.tar"):
        path = data(inputs/name)
        blob = path.read_bytes()
        index[name] = dict(key=f"z12/r55/input/{name}", file=str(path), sha256=digest(blob), bytes=len(blob))
    sums = "\n".join(f"{item['sha256']}  {name}" for name, item in index.items())
    script = userdata(sums).encode()
    if len(script) >= 16384 or b"Z55_CLOUD_RUNTIME=1" not in script:
        raise ValueError("cloud environment")
    atomic(job/"userdata.sh", script)
    atomic(job/"SHA256SUMS", (sums+"\n").encode())
    inventory = dict(run_id="r55", prefix="z12/r55", input=index, cells=111, settings=K,
                     deadline_seconds=19800, shutdown_minutes=360, marker_key="z12/r55/results/status.json",
                     g_pass=0, userdata=dict(sha256=digest(script), bytes=len(script), file=str(job/"userdata.sh")))
    atomic(job/"inventory.json", encode(inventory))


def seal(job, inputs):
    issues = [x for f in HERE.glob("z44_z55_*.py") for x in undefined_names(f)]
    if issues:
        raise ValueError(issues)
    manifest = json.loads(data(job/"snapshot_smoke/manifest.json").read_bytes())
    if (not manifest["smoke"] or manifest["paths"] != 2 or manifest["pin"] != PIN
            or manifest["ledger"]["cells_counted_in_denominator"] != 111 or manifest["spec"] != json.loads(data(inputs/"batch.json").read_bytes())):
        raise ValueError("smoke")
    inventory = json.loads(data(job/"inventory.json").read_bytes())
    if digest(data(job/"userdata.sh").read_bytes()) != inventory["userdata"]["sha256"]:
        raise ValueError("userdata changed")
    for name, item in inventory["input"].items():
        if digest(data(inputs/name).read_bytes()) != item["sha256"]:
            raise ValueError(name)
    if archive() != data(inputs/"code.tar").read_bytes():
        raise ValueError("archive changed")
    atomic(job/"JOB_READY.txt", encode(dict(ready=True, status="READY", run="r55", k=K, smoke=manifest, ast=issues,
           code_tar_sha256=inventory["input"]["code.tar"]["sha256"],
           inventory_sha256=digest(encode(inventory)), aws_called=False, g_pass=0))+b"\n")


if __name__ == "__main__":
    root = data(JOB)
    {"build": build, "seal": seal}[sys.argv[1]](root, data(root/"inputs"))
