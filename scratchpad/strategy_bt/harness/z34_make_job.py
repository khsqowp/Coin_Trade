"""Stage an offline R6/r20 package and seal it after the fresh CLI smoke."""
from collections import Counter
from io import BytesIO
from pathlib import Path
from shutil import disk_usage
import json
import math
import tarfile

from ba5_common import MAX_PART, atomic, data, digest, encode, repo_root
from z12_standalone_run import Deadline, admitted, part_paths, read
from z22_make_job import add
from z23_make_job import parent_asset, seed_tar
from z30_make_job import undefined_names
from z34_merge import verified_rows
from z34_panel import build
from z34_paths import root
from z34_run import prepare
from z34_select import select
from z8_k3_worker import ARMS
from z21_design import SNAPSHOT

HERE = Path(__file__).resolve().parent
SMOKE = 4
MIB = 1024**2


def archive():
    parent = root().parent / "z32_20261214/job_r19"
    buffer = BytesIO()
    repo = repo_root()
    runtime = ("z34_paths.py", "z34_inputs.py", "z34_run.py", "z34_worker.py")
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
    job = data(root() / "job_r20")
    if (job / "JOB_READY.txt").exists() or disk_usage(root()).free < 40 * 1024**3:
        raise ValueError("sealed package or disk reserve below 40 GiB")
    snapshot, audit = build()
    candidates = select()
    if candidates["settings"] < SMOKE:
        raise ValueError("fewer candidates than two smoke parts")
    # Put one of each available topology in the smoke prefix.
    points = candidates["points"]
    toplist = list(dict.fromkeys(tuple(layer[0] for layer in p[-1]) for p in points))
    indices = [next(i for i, p in enumerate(points)
                    if tuple(layer[0] for layer in p[-1]) == topology) for topology in toplist]
    indices += [i for i in range(len(points)) if i not in indices]
    candidates["points"] = [points[i] for i in indices]
    candidates["origins"] = [candidates["origins"][i] for i in indices]
    batch = dict(run="r20", shards=256, deadline_seconds=28800, points=candidates["points"],
                 input_sha256=digest(snapshot), input_bytes=len(snapshot))
    smoke = data("z12/r20")
    if (smoke / "results").exists():
        raise ValueError("fresh result directory required")
    for name in ("inputs", "checkout", "tmp", "cache"):
        data(smoke / name).mkdir(parents=True, exist_ok=True)
    job.mkdir(parents=True, exist_ok=True)
    code = archive()
    evidence = dict(audit=audit, candidates=candidates,
                    prereg_sha256=digest((HERE / "z34_prereg.md").read_bytes()))
    for name, blob in ((SNAPSHOT, snapshot), ("code.tar", code), ("batch.json", encode(batch)),
                       ("z34_design.json", encode(evidence))):
        atomic(job / name, blob)
    atomic(smoke / "inputs" / SNAPSHOT, snapshot)
    atomic(smoke / "inputs/batch.json", encode(dict(batch, points=batch["points"][:SMOKE])))
    with tarfile.open(fileobj=BytesIO(code), mode="r:") as bundle:
        bundle.extractall(smoke / "checkout", filter="data")
    run, = prepare(job, batch, Deadline(300))
    _, records = admitted([run])
    if len(records) != candidates["cells"]:
        raise ValueError("candidate denominator differs")
    print(json.dumps(dict(audit=audit, settings=candidates["settings"],
                          by_round=candidates["by_round"], cells=len(records))), flush=True)


def verify_smoke(job, batch, full):
    smoke = data("z12/r20")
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


def seal():
    job = root() / "job_r20"
    if (job / "JOB_READY.txt").exists():
        raise ValueError("already sealed")
    raw = read(job / "batch.json", MIB)
    batch = json.loads(raw)
    full, = prepare(job, batch, Deadline(300))
    archive_bytes, manifest = verify_smoke(job, batch, full)
    atomic(job / "seed.tar", archive_bytes)
    inputs = data(job / "inputs")
    inputs.mkdir(exist_ok=True)
    index = {}
    for name in (SNAPSHOT, "batch.json", "code.tar", "seed.tar"):
        blob = read(job / name, 16*MIB)
        atomic(inputs / name, blob)
        index[name] = dict(key=f"z12/r20/input/{name}", file=str(inputs / name),
                           sha256=digest(blob), bytes=len(blob))
    sums = "\n".join(f"{item['sha256']}  {name}" for name, item in index.items())
    template = (HERE / "z34_userdata.sh.tpl").read_text()
    user = template.replace("@RUN@", "r20").replace("@SUMS@", sums).replace("@WORKERS@", "16")
    if len(user.encode()) >= 16384:
        raise ValueError("userdata exceeds EC2 bound")
    atomic(job / "userdata.sh", user.encode())
    ast = {path.name: undefined_names(path) for path in sorted(HERE.glob("z34_*.py"))}
    if any(ast.values()):
        raise ValueError(f"undefined names: {ast}")
    shards = [g for shard in range(256) for g in full.grid.groups_for(shard, 256)]
    if Counter(shards) != Counter(range(full.grid.groups)):
        raise ValueError("shard coverage differs")
    parts = manifest["parts"]
    cpu_per_cell = sum(p["cpu_seconds"] for p in parts.values()) / manifest["evaluated_cells"]
    hours = full.grid.total * cpu_per_cell / (16 * .85 * 3600)
    if not math.isfinite(hours) or hours >= 5:
        raise ValueError("evaluation compute estimate exceeds planned budget")
    inventory = dict(run_id="r20", prefix="z12/r20", input=index, cells=full.grid.total,
                     settings=len(batch["points"]), groups=full.grid.groups, shards=256,
                     deadline_seconds=28800, shutdown_minutes=660, marker_key="z12/r20/results/status.json",
                     timing=dict(cells=manifest["evaluated_cells"], cpu_seconds_per_cell=cpu_per_cell,
                                 cloud_workers=16, hours=hours), g_pass=0,
                     userdata=dict(sha256=digest(user.encode()), bytes=len(user.encode()),
                                   file=str(job / "userdata.sh")))
    atomic(job / "inventory.json", encode(inventory))
    atomic(job / "z34_verification.json", encode(dict(ast=ast, smoke=manifest,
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
