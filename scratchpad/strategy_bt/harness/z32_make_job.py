"""Measure a bounded prefix and stage an offline r19 package for a fresh CLI smoke."""
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
from shutil import disk_usage
from time import monotonic, process_time
import argparse
import json
import tarfile

from ba5_common import MAX_PART, atomic, data, digest, encode, repo_root
from z12_standalone_run import Deadline, admitted, part_paths, publish, read, receipt
from z21_design import SNAPSHOT, SNAPSHOT_SHA
from z22_make_job import add
from z23_make_job import binding, parent_asset, seed_tar
from z27_worker import TARGETS
from z32_audit import audit, declared_economics, key
from z32_evidence import folder, root
from z32_run import prepare
from z32_worker import ARMS, normalize

HERE = Path(__file__).resolve().parent
MIB = 1024 ** 2
SMOKE = 4
WORKERS = 16


def archive():
    parents = (root().parent / "z30_20261214/job_r17", folder("r14") / "job_r14")
    out, seen = BytesIO(), {}
    repo = repo_root()
    with tarfile.open(fileobj=out, mode="w") as dest:
        for parent in parents:
            with tarfile.open(fileobj=BytesIO(parent_asset(parent, "code.tar")), mode="r:") as source:
                for entry in source:
                    path = repo / entry.name
                    if (not entry.isfile() or not path.resolve().is_relative_to(repo)
                            or ".." in Path(entry.name).parts):
                        raise ValueError("unsafe inherited code path")
                    blob = source.extractfile(entry).read()
                    current = path.read_bytes()
                    if path == HERE / "z15_checkpoint.py":
                        blob = blob.replace(b"read(binding, 1024**2)", b"read(binding, 16 * 1024**2)")
                    if current != blob:
                        raise ValueError(f"inherited source differs for {entry.name}")
                    if entry.name not in seen:
                        add(dest, entry.name, blob)
                        seen[entry.name] = digest(blob)
                    elif seen[entry.name] != digest(blob):
                        raise ValueError("parent archives differ on a shared resource")
        for name in ("z32_run.py", "z32_worker.py", "z32_tree.py"):
            path = HERE / name
            add(dest, str(path.relative_to(repo)), path.read_bytes())
    return out.getvalue()


def spec(points, proposal, snapshot):
    return dict(run="r19", shards=256, deadline_seconds=28800, points=points,
                roster=proposal["roster"], target_sha256=proposal["target_sha256"],
                input_sha256=SNAPSHOT_SHA, input_bytes=len(snapshot))


def filter_points(proposal):
    roster = proposal["roster"]
    candidates, seen = {}, set()
    for raw in proposal["points"]:
        point = normalize(raw)
        coord = key(point, roster)
        if coord not in candidates:
            candidates[coord] = point
    for historic in declared_economics():
        if historic in candidates:
            seen.add(historic)
    return [p for coord, p in candidates.items() if coord not in seen], len(seen)


def arrange(points):
    bins = defaultdict(list)
    for point in points:
        if len(bins[point[0]]) < 8:
            bins[point[0]].append(point)
    if not bins or any(len(sample) < 2 for sample in bins.values()):
        raise ValueError("candidate pool too small for measurement")
    prefix = [p for group in bins.values() for p in group[:len(group)//2*2]]
    if len(prefix) * len(ARMS) > 300:
        raise ValueError("measurement exceeds local cell limit")
    used = set(prefix)
    return prefix, [*prefix, *(p for p in points if p not in used)]


def measure(run, spec):
    output = data(root() / "z32_measure")
    output.mkdir(exist_ok=True)
    pin = encode(binding(run, spec))
    bind = output / "z12_binding.json"
    if bind.exists() and read(bind, 16*MIB) != pin:
        raise ValueError("measurement directory bound to other cells")
    atomic(bind, pin)
    started = monotonic()
    ledger, records = admitted([run])
    parts, cpu, counts = [], Counter(), Counter()
    for group in range(run.grid.groups):
        kind = run.grid.plan.points[group * 2][0]
        if run.grid.plan.points[group * 2 + 1][0] != kind:
            raise ValueError("mixed timing part")
        part, side = part_paths(output, run, group)
        if part.exists():
            blob, saved = read(part, MAX_PART), json.loads(read(side, 8192))
            if receipt(run, group, blob, saved["cpu_seconds"], saved["wall_seconds"]) != saved:
                raise ValueError("measurement receipt mismatch")
        else:
            start_cpu, start_wall = process_time(), monotonic()
            blob = run.evaluate_group(group)
            saved = receipt(run, group, blob, process_time()-start_cpu, monotonic()-start_wall)
            atomic(side, encode(saved))
            atomic(part, blob)
        if saved["failed_ids"]:
            publish(output, [run], ledger, records, "failed", started)
            print([(r["ordinal"], r["error"]) for r in run.decode(blob, group) if r["error"]], flush=True)
            raise ValueError("measurement returned failed cells")
        counts[kind] += saved["cells"]
        cpu[kind] += saved["cpu_seconds"]
        parts.append((group, blob, saved))
        print("measurement", kind, group, saved["cells"], round(saved["cpu_seconds"], 3), flush=True)
    publish(output, [run], ledger, records, "complete", started)
    return parts, dict(cells=counts.total(), cpu_seconds=cpu.total(), measured_by_kind=counts,
                       cpu_seconds_per_cell={kind: cpu[kind]/n for kind, n in counts.items()})


def runtime(points, timing, recovered):
    rates = {kind: min(WORKERS * .85 * 3600 / cpu, recovered[run])
             for kind, cpu in timing["cpu_seconds_per_cell"].items()
             for run in ("r11" if kind == "tree" else "r14",)}
    hours = 0.
    for i, point in enumerate(points, 1):
        hours += len(ARMS) / rates[point[0]]
        if hours >= 5.5:
            break
    if not 5 <= hours <= 6:
        raise ValueError(f"eligible pool provides only {hours:.4f} estimated hours")
    return points[:i], dict(timing, cloud_workers=WORKERS, hours=hours, rates=rates)


def package(job, batch, full, files, timing, stats, audit_report):
    pin = encode(binding(full, batch))
    if len(pin) > 16*MIB or len(files["seed.tar"]) > 24*MIB:
        raise ValueError("batch binding or seed exceeds checkpoint cap")
    inputs = data(job / "inputs")
    inputs.mkdir(parents=True, exist_ok=True)
    index = {}
    for name, blob in files.items():
        index[name] = dict(key=f"z12/r19/input/{name}", file=str(inputs / name),
                           sha256=digest(blob), bytes=len(blob))
        for target in (job / name, inputs / name):
            atomic(target, blob)
    sums = "\n".join(f"{item['sha256']}  {name}" for name, item in index.items())
    template = (HERE / "z32_userdata.sh.tpl").read_text()
    userdata = template.replace("@RUN@", "r19").replace("@SUMS@", sums).replace("@WORKERS@", str(WORKERS)).encode()
    if len(userdata) >= 16384:
        raise ValueError("userdata exceeds 16 KiB")
    atomic(job / "userdata.sh", userdata)
    inventory = dict(run_id="r19", prefix="z12/r19", input=index, cells=full.grid.total,
                     settings=len(batch["points"]), groups=full.grid.groups, shards=256,
                     deadline_seconds=28800, shutdown_minutes=660, marker_key="z12/r19/results/status.json",
                     g_pass=0, binding_bytes=len(pin), timing=timing, selection=stats, overlap_audit=audit_report,
                     userdata=dict(sha256=digest(userdata), bytes=len(userdata), file=str(job / "userdata.sh")))
    atomic(job / "inventory.json", encode(inventory))
    smoke = data("z12/r19")
    if (smoke / "results").exists():
        raise ValueError("cloud smoke requires a new results directory")
    for dirname in ("inputs", "checkout", "tmp", "cache"):
        data(smoke / dirname).mkdir(parents=True, exist_ok=True)
    start = timing["cells"] // len(ARMS)
    smoke_batch = {**batch, "points": batch["points"][start:start+SMOKE]}
    if len(smoke_batch["points"]) != SMOKE:
        raise ValueError("no unseeded smoke settings")
    for name, blob in ((SNAPSHOT, files[SNAPSHOT]), (TARGETS, files[TARGETS]),
                       ("batch.json", encode(smoke_batch))):
        atomic(smoke / "inputs" / name, blob)
    with tarfile.open(fileobj=BytesIO(files["code.tar"]), mode="r:") as bundle:
        bundle.extractall(smoke / "checkout", filter="data")
    print("staged", job, full.grid.total, timing["hours"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure-only", action="store_true")
    args = parser.parse_args()
    job = data(root() / "job_r19")
    if (job / "JOB_READY.txt").exists() or disk_usage(root()).free < 40 * 1024**3:
        raise ValueError("sealed package or disk reserve below 40 GiB")
    proposal = json.loads(read(root() / "z32_proposals.json", 32*MIB))
    parent = folder("r14") / "job_r14"
    snapshot = parent_asset(parent, SNAPSHOT)
    targets = parent_asset(parent, TARGETS)
    points, overlaps = filter_points(proposal)
    prefix, points = arrange(points)
    sample_spec = spec(prefix, proposal, snapshot)
    sample, = prepare(parent, sample_spec, Deadline(1800))
    parts, timing = measure(sample, sample_spec)
    points, timing = runtime(points, timing, proposal["stats"]["recovered_rates"])
    print("target", len(points) * len(ARMS), timing, flush=True)
    if args.measure_only:
        return
    batch = spec(points, proposal, snapshot)
    full, = prepare(parent, batch, Deadline(3600))
    result = audit(full)
    stats = dict(proposal["stats"], selected=dict(Counter(p[0] for p in points)),
                 excluded_prior_coordinates=overlaps, prereg_sha256=digest((HERE / "z32_prereg.md").read_bytes()))
    files = {"code.tar": archive(), "batch.json": encode(batch), SNAPSHOT: snapshot,
             TARGETS: targets, "seed.tar": seed_tar(sample, full, batch, parts)}
    package(job, batch, full, files, timing, stats, result)


if __name__ == "__main__":
    main()
