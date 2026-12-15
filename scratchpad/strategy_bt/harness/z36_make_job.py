"""Stage an offline R7/r21 package and seal it after the fresh CLI smoke."""
from collections import Counter
import ast
from io import BytesIO
from pathlib import Path
from shutil import disk_usage
import json
import math
import tarfile

from ba5_common import MAX_PART, atomic, data, digest, encode, repo_root
from z12_standalone_run import Deadline, part_paths, read
from z22_make_job import add
from z23_make_job import parent_asset, seed_tar
from z30_make_job import undefined_names
from z36_merge import verified_rows
from z36_paths import root
from z36_run import prepare
from z36_select import select
from z8_k3_worker import ARMS
from z21_design import SNAPSHOT

HERE = Path(__file__).resolve().parent
SMOKE = 4
MIB = 1024**2


def archive():
    parent = root().parent / "z34_20261214/job_r20"
    buffer = BytesIO()
    repo = repo_root()
    runtime = ("z36_paths.py", "z36_run.py", "z36_worker.py")
    with tarfile.open(fileobj=BytesIO(parent_asset(parent, "code.tar"))) as src, \
            tarfile.open(fileobj=buffer, mode="w") as dst:
        names = set()
        for item in src:
            path = repo / item.name
            if not item.isfile() or not path.resolve().is_relative_to(repo) or item.name in names:
                raise ValueError("unsafe parent archive")
            blob = src.extractfile(item).read()
            if path.read_bytes() != blob:
                raise ValueError(f"parent source differs: {item.name}")
            add(dst, item.name, blob)
            names.add(item.name)
        for name in runtime:
            path = HERE / name
            add(dst, str(path.relative_to(repo)), path.read_bytes())
    return buffer.getvalue()


def staging():
    job = data(root() / "job_r21")
    if (job / "JOB_READY.txt").exists() or disk_usage(root()).free < 40 * 1024**3:
        raise ValueError("sealed package or disk reserve below 40 GiB")
    parent = root().parent / "z34_20261214/job_r20"
    snapshot = parent_asset(parent, SNAPSHOT)
    audit = dict(snapshot_sha256=digest(snapshot), days=304, symbols=61)
    candidates = select()
    if candidates["settings"] < SMOKE:
        raise ValueError("fewer candidates than two smoke parts")
    batch = dict(run="r21", shards=256, deadline_seconds=28800, points=candidates["points"],
                 input_sha256=digest(snapshot), input_bytes=len(snapshot))
    smoke = data("z12/r21")
    if (smoke / "results").exists():
        raise ValueError("fresh result directory required")
    for name in ("inputs", "checkout", "tmp", "cache"):
        data(smoke / name).mkdir(parents=True, exist_ok=True)
    job.mkdir(parents=True, exist_ok=True)
    code = archive()
    evidence = dict(audit=audit, candidates=candidates,
                    prereg_sha256=digest((HERE / "z36_prereg.md").read_bytes()))
    for name, blob in ((SNAPSHOT, snapshot), ("code.tar", code), ("batch.json", encode(batch)),
                       ("z36_design.json", encode(evidence))):
        atomic(job / name, blob)
    atomic(smoke / "inputs" / SNAPSHOT, snapshot)
    atomic(smoke / "inputs/batch.json", encode(dict(batch, points=batch["points"][:SMOKE])))
    with tarfile.open(fileobj=BytesIO(code), mode="r:") as bundle:
        bundle.extractall(smoke / "checkout", filter="data")
    run, = prepare(job, batch, Deadline(300))
    identifiers = {run.expected(i)["cell_id"] for i in range(0, run.grid.total, len(ARMS))}
    if len(identifiers) != candidates["settings"]:
        raise ValueError("candidate identities collide")
    print(json.dumps(dict(audit=audit, settings=candidates["settings"],
                          by_round=candidates["by_round"], cells=run.grid.total)), flush=True)


def verify_smoke(job, batch, full):
    smoke = data("z12/r21")
    spec = json.loads(read(smoke / "inputs/batch.json", MIB))
    if spec != dict(batch, points=batch["points"][:SMOKE]):
        raise ValueError("smoke declaration differs")
    limited, = prepare(smoke / "inputs", spec, Deadline(300))
    out = smoke / "results"
    manifest = json.loads(read(out / "manifest.json", MIB))
    expected = [full.expected(i)["cell_id"] for i in range(SMOKE * len(ARMS))]
    if (manifest["state"] != "complete" or manifest["evaluated_cells"] != len(expected)
            or manifest["failed_cells"] or manifest["declared_cell_ids"] != expected
            or manifest["ledger"]["cells_counted_in_denominator"] != len(expected)
            or len(manifest["parts"]) != 2):
        raise ValueError("fresh CLI smoke incomplete or IDs differ")
    measured = []
    for group in range(limited.grid.groups):
        part, side = part_paths(out, limited, group)
        raw, saved = read(part, MAX_PART), json.loads(read(side, 8192))
        if saved != manifest["parts"][part.name]:
            raise ValueError("smoke manifest receipt differs")
        verified_rows(limited, group, raw, saved)
        measured.append((group, raw, saved))
    return seed_tar(limited, full, batch, measured), manifest


def verify_imports(code):
    entries = {}
    with tarfile.open(fileobj=BytesIO(code), mode="r:") as bundle:
        for member in bundle:
            if member.isfile() and member.name.endswith(".py"):
                entries[Path(member.name).stem] = bundle.extractfile(member).read()
    verified = {}
    for name in ("z36_run", "z36_worker", "z36_paths"):
        local = set()
        for node in ast.walk(ast.parse(entries[name])):
            if isinstance(node, ast.ImportFrom) and node.module and (HERE / f"{node.module}.py").is_file():
                local.add(node.module)
        if local - entries.keys():
            raise ValueError(f"archive import missing for {name}: {local - entries.keys()}")
        verified[name] = sorted(local)
    return verified


def seal():
    job = root() / "job_r21"
    if (job / "JOB_READY.txt").exists():
        raise ValueError("already sealed")
    raw = read(job / "batch.json", 16*MIB)
    batch = json.loads(raw)
    full, = prepare(job, batch, Deadline(300))
    code = read(job / "code.tar", 16*MIB)
    imports = verify_imports(code)
    design = json.loads(read(job / "z36_design.json", 16*MIB))
    if code != archive() or design["prereg_sha256"] != digest((HERE / "z36_prereg.md").read_bytes()):
        raise ValueError("runtime source or preregistration changed after staging")
    archive_bytes, manifest = verify_smoke(job, batch, full)
    atomic(job / "seed.tar", archive_bytes)
    inputs = data(job / "inputs")
    inputs.mkdir(exist_ok=True)
    index = {}
    for name in (SNAPSHOT, "batch.json", "code.tar", "seed.tar"):
        blob = read(job / name, 16*MIB)
        atomic(inputs / name, blob)
        index[name] = dict(key=f"z12/r21/input/{name}", file=str(inputs / name),
                           sha256=digest(blob), bytes=len(blob))
    sums = "\n".join(f"{item['sha256']}  {name}" for name, item in index.items())
    template = (HERE / "z36_userdata.sh.tpl").read_text()
    user = template.replace("@RUN@", "r21").replace("@SUMS@", sums).replace("@WORKERS@", "16")
    if len(user.encode()) >= 16384:
        raise ValueError("userdata exceeds EC2 bound")
    atomic(job / "userdata.sh", user.encode())
    atomic(job / "SHA256SUMS", (sums + "\n").encode())
    ast = {path.name: undefined_names(path) for path in sorted(HERE.glob("z36_*.py"))}
    if any(ast.values()):
        raise ValueError(f"undefined names: {ast}")
    shards = [g for shard in range(256) for g in full.grid.groups_for(shard, 256)]
    if Counter(shards) != Counter(range(full.grid.groups)):
        raise ValueError("shard coverage differs")
    parts = manifest["parts"]
    cpu_per_cell = sum(p["cpu_seconds"] for p in parts.values()) / manifest["evaluated_cells"]
    hours = full.grid.total * cpu_per_cell / (16 * .85 * 3600)
    if not math.isfinite(hours) or hours >= 8:
        raise ValueError("evaluation compute estimate exceeds 8-hour deadline")
    inventory = dict(run_id="r21", prefix="z12/r21", input=index, cells=full.grid.total,
                     settings=len(batch["points"]), groups=full.grid.groups, shards=256,
                     deadline_seconds=28800, shutdown_minutes=660, marker_key="z12/r21/results/status.json",
                     timing=dict(cells=manifest["evaluated_cells"], cpu_seconds_per_cell=cpu_per_cell,
                                 cloud_workers=16, hours=hours), g_pass=0,
                     userdata=dict(sha256=digest(user.encode()), bytes=len(user.encode()),
                                   file=str(job / "userdata.sh")))
    atomic(job / "inventory.json", encode(inventory))
    atomic(job / "z36_verification.json", encode(dict(ast=ast, imports=imports, smoke=manifest,
           inventory_sha256=digest(encode(inventory)))))
    print(json.dumps(inventory), flush=True)


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["stage"]:
        staging()
    elif sys.argv[1:] == ["seal"]:
        seal()
    else:
        raise SystemExit("use stage or seal")
