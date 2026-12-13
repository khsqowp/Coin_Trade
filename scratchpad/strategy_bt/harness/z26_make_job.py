"""Build the R13 handoff from pinned data and the previously measured prefix."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile

from ba5_common import MAX_PART, atomic, data, digest, encode, repo_root
from z12_standalone_run import Deadline, part_paths, read
from z22_make_job import add
from z23_make_job import binding, seed_tar
from z24_sources import LANES, root as predecessor
from z26_audit import audit
from z26_data import MIB, PINS, root
from z26_measure import CELLS, MAX_DECLARATION, selection, source_files, spec
from z26_merge import verified_rows
from z26_run import prepare
from z26_verify import verify_inputs, verify_seed

HERE = Path(__file__).resolve().parent
CAPS = {**{name: cap for name, (_, cap) in PINS.items()},
        "code.tar": 16 * MIB, "batch.json": MAX_DECLARATION, "seed.tar": 24 * MIB}
CLOUD_FILES = ("z26_data.py", "z26_exec.py", "z26_run.py", "z26_worker.py")


def source_read(path):
    path = path.resolve(strict=True)
    if not path.is_relative_to(repo_root()) or "trading_data" in path.parts:
        raise ValueError("source read outside Coin_Trade code")
    with path.open("rb") as stream:
        raw = stream.read(MIB + 1)
    if len(raw) > MIB:
        raise ValueError(f"oversized source file: {path.name}")
    return raw


def archive():
    parent = predecessor() / "job_r11"
    old = read(parent / "code.tar", CAPS["code.tar"])
    index = json.loads(read(parent / "inventory.json", 32 * MIB))
    if digest(old) != index["input"]["code.tar"]["sha256"]:
        raise ValueError("r11 code archive SHA mismatch")
    out = BytesIO()
    members, checkpoint = set(), False
    with (tarfile.open(fileobj=BytesIO(old), mode="r:") as original,
          tarfile.open(fileobj=out, mode="w") as bundle):
        for member in original:
            path = Path(member.name)
            if (not member.isfile() or member.name in members or path.is_absolute()
                    or ".." in path.parts or not 0 <= member.size <= MIB):
                raise ValueError("invalid inherited archive member")
            raw = original.extractfile(member).read(member.size + 1)
            if raw != source_read(repo_root() / path):
                raise ValueError(f"working source differs from archived source: {path}")
            if path.name == "z15_checkpoint.py":
                checkpoint = b"read(binding, 16 * 1024**2)" in raw
            add(bundle, member.name, raw)
            members.add(member.name)
        for name in CLOUD_FILES:
            path = HERE / name
            relative = str(path.relative_to(repo_root()))
            if relative in members:
                raise ValueError("duplicate R13 archive member")
            add(bundle, relative, source_read(path))
    if not checkpoint:
        raise ValueError("16 MiB Z15 checkpoint reader missing")
    return out.getvalue()


def measure_receipts(dst, run):
    measured = []
    cpu, wall = 0., 0.
    for group in range(run.grid.groups):
        part, side = part_paths(dst, run, group)
        raw, saved = read(part, MAX_PART), json.loads(read(side, 8192))
        rows = verified_rows(run, group, raw, saved)
        if any(row["status"] != "ok" for row in rows):
            raise ValueError("failed cell present in measured prefix")
        measured.append((group, raw, saved))
        cpu += saved["cpu_seconds"]
        wall += saved["wall_seconds"]
    if run.grid.total != CELLS or cpu <= 0:
        raise ValueError("wrong timing prefix or invalid CPU timing")
    rate = 16 * .85 * 3600 * run.grid.total / cpu
    return measured, dict(cells=run.grid.total, cpu_seconds=cpu, wall_seconds=wall,
                          cpu_seconds_per_cell=cpu/run.grid.total, cells_per_hour=rate, workers=1)


def package(job, files, run, batch, timing, overlap, selection_summary):
    if set(files) != set(CAPS):
        raise ValueError("packaging requires all pinned assets")
    binding_size = len(encode(binding(run, batch)))
    if not 0 < binding_size <= 16 * MIB:
        raise ValueError("R13 binding exceeds checkpoint read bound")
    # 2 KiB per cell including declared ID, receipt membership and margin.
    if run.grid.total * 2048 > 256 * MIB:
        # Tighter bound: 160 bytes per cell plus a full 8 KiB receipt per group.
        if run.grid.total * 160 + run.grid.groups * 8192 + MIB > 256 * MIB:
            raise ValueError("declaration exceeds manifest read bound")
    inputs = data(job / "inputs")
    inputs.mkdir(parents=True, exist_ok=True)
    inventory = {}
    for name, blob in files.items():
        if not 0 < len(blob) <= CAPS[name]:
            raise ValueError(f"{name} exceeds audited read bound")
        for folder in (inputs, job):
            atomic(folder / name, blob)
        inventory[name] = dict(key=f"z12/r13/input/{name}", file=str(inputs / name),
                               sha256=digest(blob), bytes=len(blob), read_cap=CAPS[name])
    sums = "\n".join(f"{pin['sha256']}  {name}" for name, pin in inventory.items())
    sizes = "\n".join(f'[ "$(stat -c %s inputs/{name})" -eq {pin["bytes"]} ]'
                      for name, pin in inventory.items())
    template = source_read(HERE / "z26_userdata.sh.tpl").decode()
    userdata = template.replace("@RUN@", "r13").replace("@SUMS@", sums).replace("@SIZES@", sizes).encode()
    if not 0 < len(userdata) < 16384 or b"@SUMS@" in userdata:
        raise ValueError("invalid EC2 userdata length or substitution")
    subprocess.run(["bash", "-n"], input=userdata, check=True)
    atomic(job / "userdata.sh", userdata)
    index = dict(run_id="r13", prefix="z12/r13", instance_type="c7i.4xlarge", input=inventory,
                 shards=256, deadline_seconds=28800, shutdown_minutes=660,
                 marker_key="z12/r13/results/status.json", cells=run.grid.total,
                 settings=len(run.grid.plan.points), groups=run.grid.groups,
                 userdata=dict(file=str(job / "userdata.sh"), sha256=digest(userdata), bytes=len(userdata)),
                 timing=timing, selection=selection_summary, overlap_audit=overlap,
                 binding_bytes=binding_size, g_pass=0)
    raw = encode(index)
    atomic(job / "inventory.json", raw)
    verify_inputs(job, index)
    result = verify_seed(job)
    proof = encode(result)
    atomic(job / "z26_seed_audit.json", proof)
    ready = (f"r13 {index['cells']} cells {index['settings']} settings {timing['hours']:.4f} hours; "
             f"256 shards; {timing['cells']} seeded cells\n{sums}\n"
             f"{digest(userdata)}  userdata.sh\n{digest(raw)}  inventory.json\n"
             f"{digest(proof)}  z26_seed_audit.json\n").encode()
    if read(data("ky_store/MANIFEST.sha256"), 256).decode().strip() != overlap["ledger_sha256"]:
        raise ValueError("shared ledger changed after r13 overlap audit")
    atomic(job / "JOB_READY.txt", ready)
    print(ready.decode(), flush=True)


def main():
    job, measured_folder = data(root() / "job_r13"), data(root() / "measure")
    if (job / "JOB_READY.txt").exists():
        raise ValueError("r13 job already sealed")
    points, bases = selection()
    files = source_files()
    small = spec(points[:CELLS // 7], files)
    if encode(small) != read(measured_folder / "batch.json", MAX_DECLARATION):
        raise ValueError("measurement prefix differs from preregistered coordinates")
    (before,) = prepare(measured_folder, small, Deadline(600))
    measured, timing = measure_receipts(measured_folder, before)
    count = min(len(points), 100_000, round(5.5 * timing["cells_per_hour"] / 7))
    timing["hours"] = count * 7 / timing["cells_per_hour"]
    if not 5 <= timing["hours"] <= 6:
        raise ValueError(f"preregistered runtime target is unavailable: {timing}")
    batch = spec(points[:count], files)
    (run,) = prepare(measured_folder, batch, Deadline(600))
    print("r13 design", run.grid.total, timing, flush=True)
    overlap = audit(run)
    selection_report = dict(cross_keep_bases=bases, candidate_settings=len(points),
                            prereg_sha256=digest(source_read(HERE / "z26_prereg.md")),
                            evidence_sha256={name: digest(read(predecessor() / f"z24_{name}_evidence.json",
                                                              32 * MIB)) for name in LANES})
    files.update({"code.tar": archive(), "batch.json": encode(batch),
                  "seed.tar": seed_tar(before, run, batch, measured)})
    package(job, files, run, batch, timing, overlap, selection_report)


if __name__ == "__main__":
    main()
