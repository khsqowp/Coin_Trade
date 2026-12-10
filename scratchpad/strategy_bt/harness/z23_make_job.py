"""Measure and build one offline Z23 job with SHA-bound checkpoint reuse."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from shutil import disk_usage
import tarfile
from time import monotonic, process_time

import pyarrow as pa
import pyarrow.parquet as pq

from ba5_common import MAX_PART, atomic, data, digest, encode, repo_root
from z12_standalone_run import Deadline, check_existing, part_paths, read, receipt
from z21_design import ARMS, SNAPSHOT, SNAPSHOT_SHA
from z22_make_job import add
from z23_audit import audit, coordinates
from z23_design import MAX_CELLS, selection
from z23_run import prepare
from z23_select import prior, root

HERE = Path(__file__).resolve().parent


def parent_asset(job, name):
    inventory = json.loads(read(job / "inventory.json", 32 * 1024**2))
    pin = inventory["input"][name]
    blob = read(job / name, pin["bytes"])
    if len(blob) != pin["bytes"] or digest(blob) != pin["sha256"]:
        raise ValueError(f"predecessor asset pin differs for {name}")
    return blob


def archive():
    folder, _, _ = prior("r8")
    old = parent_asset(folder, "code.tar")
    buffer = BytesIO()
    with (tarfile.open(fileobj=BytesIO(old), mode="r:") as src,
          tarfile.open(fileobj=buffer, mode="w") as dst):
        seen = set()
        for member in src:
            if member.isdir():
                continue
            if not member.isfile() or member.name in seen:
                raise ValueError("invalid predecessor archive member")
            blob = src.extractfile(member).read()
            path = repo_root() / member.name
            if not path.is_relative_to(repo_root()) or ".." in Path(member.name).parts:
                raise ValueError("invalid predecessor archive path")
            if path.read_bytes() != blob:
                raise ValueError(f"archive and working tree differ: {member.name}")
            add(dst, member.name, blob)
            seen.add(member.name)
        for name in ("z20_plan.py", "z23_tree.py", "z23_worker.py", "z23_run.py"):
            path = HERE / name
            member = str(path.relative_to(repo_root()))
            if member not in seen:
                add(dst, member, path.read_bytes())
    return buffer.getvalue()


def spec(name, points, size):
    return dict(run=name, points=points, deadline_seconds=28800, shards=256,
                input_sha256=SNAPSHOT_SHA, input_bytes=size)


def measurement(run):
    output = data(root() / ("z23_measure_" + run.grid.plan.name))
    output.mkdir(exist_ok=True)
    measured = []
    for group in range(min(7, run.grid.groups)):
        part, side = part_paths(output, run, group)
        if part.exists():
            check_existing(output, run, group)
            raw, saved = read(part, MAX_PART), json.loads(read(side, 8192))
        else:
            cpu, wall = process_time(), monotonic()
            raw = run.evaluate_group(group)
            saved = receipt(run, group, raw, process_time()-cpu, monotonic()-wall)
            atomic(side, encode(saved))
            atomic(part, raw)
        if saved["failed_ids"]:
            rows = run.decode(raw, group)
            failures = [(r["ordinal"], r["error"]) for r in rows if r["status"] != "ok"]
            raise ValueError(f"local checkpoint contains failures: {failures}")
        measured.append((group, raw, saved))
    cells = sum(item[2]["cells"] for item in measured)
    cpu = sum(item[2]["cpu_seconds"] for item in measured)
    return measured, dict(cells=cells, cpu_seconds=cpu, cpu_seconds_per_cell=cpu/cells)


def binding(run, batch):
    return dict(batches=[run.batch], spec={k: v for k, v in batch.items()
                if k not in ("deadline_seconds", "shards")})


def seed_tar(before, after, batch, measured):
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as bundle:
        add(bundle, "z12_binding.json", encode(binding(after, batch)))
        for group, blob, saved in measured:
            rows = before.decode(blob, group)
            stream = BytesIO()
            pq.write_table(pa.Table.from_pylist(rows, schema=after.schema), stream, compression="zstd")
            raw = stream.getvalue()
            new = receipt(after, group, raw, saved["cpu_seconds"], saved["wall_seconds"])
            if new["cell_ids"] != saved["cell_ids"]:
                raise ValueError("measurement seed IDs changed")
            name = after.part(group)
            add(bundle, name, raw)
            add(bundle, name.removesuffix(".parquet") + ".receipt.json", encode(new))
    return buffer.getvalue()


def package(target, name, batch, run, files, timing, stats, audit_report):
    prefix = f"z12/{name}"
    sums = "\n".join(f"{digest(blob)}  {key}" for key, blob in files.items())
    template = (HERE / "z23_userdata.sh.tpl").read_text()
    userdata = template.replace("@RUN@", name).replace("@SUMS@", sums).encode()
    if len(userdata) >= 16384:
        raise ValueError("userdata exceeds EC2 limit")
    target.mkdir(parents=True, exist_ok=True)
    inputs = data(target / "inputs")
    inputs.mkdir(exist_ok=True)
    inventory = {}
    for key, blob in files.items():
        path = data(inputs / key)
        atomic(path, blob)
        atomic(target / key, blob)
        inventory[key] = dict(key=f"{prefix}/input/{key}", file=str(path),
                              sha256=digest(blob), bytes=len(blob))
    atomic(target / "userdata.sh", userdata)
    index = dict(run_id=name, input=inventory, prefix=prefix, shards=batch["shards"],
                 deadline_seconds=batch["deadline_seconds"], shutdown_minutes=660,
                 marker_key=f"{prefix}/results/status.json", cells=run.grid.total,
                 settings=len(run.grid.plan.points), groups=run.grid.groups,
                 userdata=dict(file=str(target / "userdata.sh"), sha256=digest(userdata), bytes=len(userdata)),
                 timing=timing, selection=stats, overlap_audit=audit_report, g_pass=0)
    atomic(target / "inventory.json", encode(index))
    for key, blob in {**files, "userdata.sh": userdata, "inventory.json": encode(index)}.items():
        if digest(read(target / key, len(blob))) != digest(blob):
            raise ValueError(f"written {key} checksum differs")
    ready = (f"{name} {index['cells']} cells {index['settings']} settings "
             f"{timing['hours']:.4f} hours; 256 shards; {timing['cells']} seeded cells\n{sums}\n"
             f"{digest(userdata)}  userdata.sh\n{digest(encode(index))}  inventory.json\n")
    atomic(target / "JOB_READY.txt", ready.encode())
    print(ready, flush=True)


def cell_cap(rate):
    # Allow a complete scenario block at the lower target, within four hours.
    minimum_with_rounding = 300_000 + len(ARMS) - 1
    return min(MAX_CELLS, int(4 * rate), max(int(3.75 * rate), minimum_with_rounding))


def main(name):
    if disk_usage(data(".")).free < 40 * 1024**3:
        raise RuntimeError("requires 40 GiB disk headroom")
    points, stats = selection(name)
    print(name, stats, "candidate_settings", len(points), flush=True)
    if not points:
        raise ValueError("no preregistered eligible refinements")
    folder, _, _ = prior("r6" if name == "r9" else "r8")
    snapshot = parent_asset(folder, SNAPSHOT)
    batch = spec(name, points, len(snapshot))
    draft, = prepare(folder, batch, Deadline(1800))
    previous = None
    if name == "r10":
        job = data(root() / "job_r9")
        if (job / "JOB_READY.txt").is_file():
            first, = prepare(job, json.loads(read(job / "batch.json", 16 * 1024**2)), Deadline(1800))
            previous = set()
            for ordinal in range(first.grid.total):
                row = first.expected(ordinal)
                previous.update((row["cell_id"], row["v2"]))
    overlaps, audit_report = audit(draft, previous=previous)
    if overlaps:
        points = [p for index, p in enumerate(draft.grid.plan.points)
                  if coordinates(draft.grid.cell(draft.grid.ends[index-1] if index else 0), "")[0]
                  not in overlaps]
        stats["excluded_audit_overlap_settings"] = len(overlaps)
        batch = spec(name, points, len(snapshot))
        draft, = prepare(folder, batch, Deadline(1800))
    measured, timing = measurement(draft)
    rate = min(85000, 16*.85*3600 / timing["cpu_seconds_per_cell"])
    limit = cell_cap(rate)
    draft_size = len(draft.grid.plan.points)
    count = sum(end <= limit for end in draft.grid.ends)
    if not count or draft.grid.ends[count-1] < timing["cells"]:
        raise ValueError("calibrated budget is smaller than the measurement prefix")
    batch = spec(name, draft.grid.plan.points[:count], len(snapshot))
    run, = prepare(folder, batch, Deadline(1800))
    timing.update(planned_rate=rate, hours=run.grid.total/rate)
    stats.update(audited_settings=draft_size, target_cell_cap=limit)
    files = {"code.tar": archive(), "batch.json": encode(batch), SNAPSHOT: snapshot,
             "seed.tar": seed_tar(draft, run, batch, measured)}
    package(data(root() / f"job_{name}"), name, batch, run, files, timing, stats, audit_report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", choices=("r9", "r10"))
    main(parser.parse_args().run)
