"""Measure bounded TRAIN cells and build the r15 offline handoff."""
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
from shutil import disk_usage
import tarfile
from time import monotonic, process_time

from ba5_common import MAX_PART, atomic, data, digest, encode, repo_root
from z12_standalone_run import Deadline, check_existing, part_paths, read, receipt
from z21_design import SNAPSHOT
from z22_make_job import add
from z23_make_job import binding, parent_asset, seed_tar, spec
from z28_audit import audit
from z28_design import prefix, root
from z28_run import prepare
from z28_verify import verify_inputs, verify_seed

HERE = Path(__file__).resolve().parent
MIB = 1024**2
SHARDS = 256
APPROX_CELLS_PER_HOUR = 85_000


def archive(parent):
    old = parent_asset(parent, "code.tar")
    out = BytesIO()
    checkpoint = None
    with (tarfile.open(fileobj=BytesIO(old), mode="r:") as inherited,
          tarfile.open(fileobj=out, mode="w") as bundle):
        seen = set()
        for entry in inherited:
            path = repo_root() / entry.name
            if (not entry.isfile() or entry.name in seen or not path.is_relative_to(repo_root())
                    or ".." in Path(entry.name).parts):
                raise ValueError("invalid inherited code archive")
            blob = inherited.extractfile(entry).read()
            if not path.resolve().is_relative_to(repo_root()):
                raise ValueError("inherited source escaped repository")
            current = path.read_bytes()
            if path == HERE / "z15_checkpoint.py":
                patched = blob.replace(b"read(binding, 1024**2)", b"read(binding, 16 * 1024**2)")
                if current != patched:
                    raise ValueError("unexpected checkpoint source drift")
                blob = current
                checkpoint = blob
            elif current != blob:
                raise ValueError(f"source differs from archive: {entry.name}")
            add(bundle, entry.name, blob)
            seen.add(entry.name)
        for name in ("z28_design.py", "z28_factor.py", "z28_worker.py", "z28_run.py"):
            path = HERE / name
            add(bundle, str(path.relative_to(repo_root())), path.read_bytes())
    if not checkpoint or b"read(binding, 16 * 1024**2)" not in checkpoint:
        raise ValueError("missing 16 MiB checkpoint binding reader")
    return out.getvalue()


def measurement(run):
    measured = []
    output = data(root() / "z28_measure")
    output.mkdir(exist_ok=True)
    metrics = Counter()
    for group in range(run.grid.groups):
        part, side = part_paths(output, run, group)
        if part.exists():
            check_existing(output, run, group)
            blob, saved = read(part, MAX_PART), json.loads(read(side, 8192))
        else:
            cpu, wall = process_time(), monotonic()
            blob = run.evaluate_group(group)
            saved = receipt(run, group, blob, process_time()-cpu, monotonic()-wall)
            atomic(side, encode(saved))
            atomic(part, blob)
        if saved["failed_ids"]:
            failures = [(r["ordinal"], r["error"]) for r in run.decode(blob, group) if r["error"]]
            raise ValueError(f"r15 measurement has failures: {failures}")
        measured.append((group, blob, saved))
        metrics["cells"] += saved["cells"]
        metrics["cpu_seconds"] += saved["cpu_seconds"]
        metrics["wall_seconds"] += saved["wall_seconds"]
        print("sample", group, saved["cells"], round(saved["cpu_seconds"], 3), flush=True)
    return measured, dict(metrics)


def package(job, batch, run, files, timing, stats, audit_report):
    prefix = "z12/r15"
    binding_size = len(encode(binding(run, batch)))
    if binding_size > 16*MIB or len(files["batch.json"]) > 16*MIB or len(files["seed.tar"]) > 24*MIB:
        raise ValueError("checkpoint, declaration, or seed exceeds audited read cap")
    sums = "\n".join(f"{digest(blob)}  {name}" for name, blob in files.items())
    template_raw = (HERE / "z28_userdata.sh.tpl").read_bytes()
    if len(template_raw) > 65536:
        raise ValueError("userdata template exceeds audited cap")
    template = template_raw.decode()
    userdata = template.replace("@RUN@", "r15").replace("@SUMS@", sums).encode()
    if len(userdata) >= 16384:
        raise ValueError("userdata exceeds EC2 payload limit")
    inputs = data(job / "inputs")
    inputs.mkdir(parents=True, exist_ok=True)
    inventory = {}
    for name, blob in files.items():
        for target in (inputs / name, job / name):
            atomic(target, blob)
            if digest(read(target, len(blob))) != digest(blob):
                raise ValueError(f"{name} package copy differs")
        inventory[name] = dict(key=f"{prefix}/input/{name}", file=str(inputs / name),
                               sha256=digest(blob), bytes=len(blob))
    atomic(job / "userdata.sh", userdata)
    index = dict(run_id="r15", prefix=prefix, input=inventory, shards=SHARDS,
                 deadline_seconds=28800, shutdown_minutes=660, marker_key=f"{prefix}/results/status.json",
                 cells=run.grid.total, settings=len(run.grid.plan.points), groups=run.grid.groups,
                 userdata=dict(file=str(job / "userdata.sh"), sha256=digest(userdata), bytes=len(userdata)),
                 timing=timing, selection=stats, overlap_audit=audit_report, binding_bytes=binding_size,
                 g_pass=0)
    raw = encode(index)
    atomic(job / "inventory.json", raw)
    for path, blob in ((job / "userdata.sh", userdata), (job / "inventory.json", raw)):
        if read(path, len(blob)) != blob:
            raise ValueError(f"{path.name} final audit failed")
    verify_inputs(job, index)
    verified = verify_seed(job)
    atomic(job / "z28_seed_audit.json", encode(verified))
    print("seed audit", verified, flush=True)
    smoke = data("z12/r15")
    if smoke.exists():
        raise ValueError("fresh cloud smoke directory is required")
    for folder in ("inputs", "tmp", "cache", "checkout"):
        data(smoke / folder).mkdir(parents=True)
    smoke_batch = {**batch, "points": batch["points"][14:18]}
    atomic(smoke / "inputs/batch.json", encode(smoke_batch))
    atomic(smoke / "inputs" / SNAPSHOT, files[SNAPSHOT])
    print("package staged; finalize after runner smoke and tests", flush=True)


def main():
    job = data(root() / "job_r15")
    if (job / "JOB_READY.txt").exists():
        raise ValueError("r15 package already sealed")
    if disk_usage(root()).free < 40 * 1024**3:
        raise ValueError("requires 40 GiB disk headroom")
    parent = root().parent / "z24_20261214/job_r11"
    snapshot = parent_asset(parent, SNAPSHOT)
    job.mkdir(parents=True, exist_ok=True)
    small = spec("r15", prefix(14), len(snapshot))
    before, = prepare(parent, small, Deadline(1800))
    measured, timing = measurement(before)
    cpu = timing["cpu_seconds"] / timing["cells"]
    rate = min(APPROX_CELLS_PER_HOUR, 16 * .85 * 3600 / cpu)
    count = min(73_000, int(5.5 * rate) // 7)
    hours = count * 7 / rate
    if not 5 <= hours <= 6:
        raise ValueError("r15 runtime target does not fit measured rate")
    timing.update(cpu_seconds_per_cell=cpu, planned_rate=rate, hours=hours,
                  workers=1, cloud_workers=16)
    batch = spec("r15", prefix(count), len(snapshot))
    run, = prepare(parent, batch, Deadline(3600))
    audit_report = audit(run)
    stats = dict(by_factor=Counter(p[4] for p in batch["points"]),
                 prereg_sha256=digest((HERE / "z28_prereg.md").read_bytes()))
    ledger_pin = read(root().parent.parent / "ky_store/MANIFEST.sha256", 256).decode().strip()
    if ledger_pin != audit_report["ledger_sha256"]:
        raise ValueError("shared TrialLedger changed after overlap audit")
    files = {"code.tar": archive(parent), "batch.json": encode(batch), SNAPSHOT: snapshot,
             "seed.tar": seed_tar(before, run, batch, measured)}
    package(job, batch, run, files, timing, stats, audit_report)


if __name__ == "__main__":
    main()
