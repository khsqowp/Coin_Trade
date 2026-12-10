"""Build offline Z22 EC2 packages from a pinned code archive and TRAIN snapshot."""
from io import BytesIO
import json
from math import isfinite
from pathlib import Path
from shutil import disk_usage
import tarfile

import pyarrow as pa
import pyarrow.parquet as pq

from ba5_common import MAX_PART, atomic, data, digest, encode, repo_root
from z12_standalone_run import Deadline, part_paths, read, receipt
from z22_design import BUDGET_CPU, RUNS, SNAPSHOT, SNAPSHOT_SHA, settings
from z22_measure import GROUPS, root, source, spec
from z22_run import declaration, prepare

HERE = Path(__file__).resolve().parent
LEGACY_ARCHIVE = "30c7b1714015512c34b0c3d03faae8f7556e5c5275a08e97f9206793a8e04a2f"
RUNTIME = ("z22_breadth.py", "z22_design.py",
           "z22_worker.py", "z22_run.py")


def add(bundle, name, blob):
    member = tarfile.TarInfo(name)
    member.size = len(blob)
    member.mode = 0o644
    bundle.addfile(member, BytesIO(blob))


def archive():
    old = read(root().parent / "z21_20261210/job_r7b/code.tar", 8 * 1024**2)
    if digest(old) != LEGACY_ARCHIVE:
        raise ValueError("unexpected r7b archive hash")
    buffer = BytesIO()
    with (tarfile.open(fileobj=BytesIO(old), mode="r:") as src,
          tarfile.open(fileobj=buffer, mode="w") as dst):
        for member in src:
            if member.isfile():
                blob = src.extractfile(member).read()
                current = (repo_root() / member.name).read_bytes()
                if current != blob:
                    raise ValueError(f"local/archive source differs: {member.name}")
                add(dst, member.name, blob)
            elif member.isdir():
                dst.addfile(member)
            else:
                raise ValueError("unexpected r7b archive member")
        for name in RUNTIME:
            add(dst, str((HERE / name).relative_to(repo_root())), (HERE / name).read_bytes())
    return buffer.getvalue()


def choose(name, rate):
    if not isfinite(rate) or rate <= 0:
        raise ValueError("invalid timing rate")
    seconds_per_cell = rate / (16 * .85)
    target = min(270_000, max(230_000, round(BUDGET_CPU / rate)))
    target = min(target, int(4.2 * 3600 / seconds_per_cell))
    count = cells = 0
    for base, _ in settings(name):
        added = 5 if base == 5 else 7
        if cells + added > target:
            break
        count += 1
        cells += added
    return count, cells


def seed_tar(name, batch):
    deadline = Deadline(300)
    before, = prepare(source(), spec(name), deadline)
    after, = prepare(source(), batch, deadline)
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as bundle:
        binding = dict(batches=[after.batch], spec={key: value for key, value in batch.items()
                       if key not in ("deadline_seconds", "shards")})
        add(bundle, "z12_binding.json", encode(binding))
        for group in range(GROUPS):
            part, side = part_paths(root() / f"sample_{name}", before, group)
            raw = read(part, MAX_PART)
            rows = before.decode(raw, group)
            saved = json.loads(read(side, 8192))
            cpu, wall = saved["cpu_seconds"], saved["wall_seconds"]
            if saved != receipt(before, group, raw, cpu, wall) or saved["failed_ids"]:
                raise ValueError("invalid measurement checkpoint")
            out = BytesIO()
            pq.write_table(pa.Table.from_pylist(rows, schema=after.schema), out, compression="zstd")
            blob = out.getvalue()
            rebound = receipt(after, group, blob, cpu, wall)
            if rebound["cell_ids"] != saved["cell_ids"]:
                raise ValueError("seeding would change evaluated IDs")
            add(bundle, side.name, encode(rebound))
            add(bundle, part.name, blob)
    return buffer.getvalue()


def make(name, measured, code, snapshot):
    if measured["failures"] or measured["cells"] != GROUPS * 14:
        raise ValueError("measurement is incomplete")
    rate = measured["rate"] * 1.30
    count, cells = choose(name, rate)
    if cells < GROUPS * 14:
        raise ValueError("evaluation budget cannot cover representatives")
    batch = spec(name, count)
    grid = declaration(batch)[0][1]
    if grid.total != cells:
        raise ValueError("plan count mismatch")
    blobs = {"code.tar": code, "batch.json": encode(batch), SNAPSHOT: snapshot,
             "seed.tar": seed_tar(name, batch)}
    prefix = "z12/" + name
    target = data(root() / f"job_{name}")
    inputs = data(target / "inputs")
    inputs.mkdir(parents=True, exist_ok=True)
    sums = "\n".join(f"{digest(blob)}  {key}" for key, blob in blobs.items())
    template = (HERE / "z22_userdata.sh.tpl").read_text()
    userdata = template.replace("@RUN@", name).replace("@SUMS@", sums).encode()
    if len(userdata) > 16384:
        raise ValueError("EC2 user-data size limit exceeded")
    inventory = {}
    for key, blob in blobs.items():
        path = data(inputs / key)
        atomic(path, blob)
        atomic(target / key, blob)
        inventory[key] = dict(key=f"{prefix}/input/{key}", file=str(path),
                              sha256=digest(blob), bytes=len(blob))
    atomic(target / "userdata.sh", userdata)
    timing = dict(rate=rate, measured=measured, hours=cells * rate / (16 * .85 * 3600))
    index = dict(run_id=name, input=inventory, prefix=prefix,
                 marker_key=f"{prefix}/results/status.json",
                 userdata=dict(file=str(target / "userdata.sh"), sha256=digest(userdata),
                               bytes=len(userdata)),
                 cells=cells, settings=count, groups=grid.groups, shards=256, timing=timing)
    atomic(target / "inventory.json", encode(index))
    for key, blob in blobs.items():
        if digest(read(target / key, len(blob))) != digest(blob):
            raise ValueError("written input checksum mismatch")
    return index, sums


def main():
    if disk_usage(data(".")).free < 40 * 1024**3:
        raise RuntimeError("requires 40 GiB free")
    snapshot = read(source() / SNAPSHOT, 32 * 1024**2)
    if digest(snapshot) != SNAPSHOT_SHA:
        raise ValueError("TRAIN snapshot SHA differs")
    measurements = json.loads(read(root() / "measurement.json", 8192))
    code = archive()
    jobs = [make(name, measurements[name], code, snapshot) for name in RUNS]
    from z22_id_audit import audit
    print(audit(), flush=True)
    for index, sums in jobs:
        name = index["run_id"]
        target = root() / f"job_{name}"
        ready = (f"{name} {index['cells']} cells {index['settings']} settings "
                 f"{index['timing']['hours']:.4f} hours; 256 shards; 280 seeded cells\n"
                 f"{sums}\n{index['userdata']['sha256']}  userdata.sh\n"
                 f"{digest(encode(index))}  inventory.json\n")
        atomic(target / "JOB_READY.txt", ready.encode())
        print(ready, flush=True)


if __name__ == "__main__":
    main()
