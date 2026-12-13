"""Measure bounded TRAIN cells and build the r11 offline handoff."""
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
from z24_audit import audit
from z24_design import select
from z24_run import prepare
from z24_sources import predecessor, root
from z24_verify import verify_inputs, verify_seed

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
        for name in ("z24_tree.py", "z24_worker.py", "z24_run.py"):
            path = HERE / name
            add(bundle, str(path.relative_to(repo_root())), path.read_bytes())
    if not checkpoint or b"read(binding, 16 * 1024**2)" not in checkpoint:
        raise ValueError("missing 16 MiB checkpoint binding reader")
    return out.getvalue()


def measurement(run):
    measured = []
    output = data(root() / "z24_measure")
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
            raise ValueError(f"r11 measurement has failures: {failures}")
        measured.append((group, blob, saved))
        metrics["cells"] += saved["cells"]
        metrics["cpu_seconds"] += saved["cpu_seconds"]
        metrics["wall_seconds"] += saved["wall_seconds"]
        print("sample", group, saved["cells"], round(saved["cpu_seconds"], 3), flush=True)
    return measured, dict(metrics)


def package(job, batch, run, files, timing, stats, audit_report):
    prefix = "z12/r11"
    binding_size = len(encode(binding(run, batch)))
    if binding_size > 16*MIB or len(files["batch.json"]) > 16*MIB or len(files["seed.tar"]) > 24*MIB:
        raise ValueError("checkpoint, declaration, or seed exceeds audited read cap")
    sums = "\n".join(f"{digest(blob)}  {name}" for name, blob in files.items())
    template_raw = (HERE / "z24_userdata.sh.tpl").read_bytes()
    if len(template_raw) > 65536:
        raise ValueError("userdata template exceeds audited cap")
    template = template_raw.decode()
    userdata = template.replace("@RUN@", "r11").replace("@SUMS@", sums).encode()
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
    index = dict(run_id="r11", prefix=prefix, input=inventory, shards=SHARDS,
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
    atomic(job / "z24_seed_audit.json", encode(verified))
    print("seed audit", verified, flush=True)
    ready = (f"r11 {index['cells']} cells {index['settings']} settings {timing['hours']:.4f} hours; "
             f"{SHARDS} shards; {timing['cells']} seeded cells\n{sums}\n"
             f"{digest(userdata)}  userdata.sh\n{digest(raw)}  inventory.json\n{digest(encode(verified))}  z24_seed_audit.json\n")
    atomic(job / "JOB_READY.txt", ready.encode())
    print(ready, flush=True)


def main():
    job = data(root() / "job_r11")
    if (job / "JOB_READY.txt").exists():
        raise ValueError("r11 package already sealed")
    if disk_usage(root()).free < 40 * 1024**3:
        raise ValueError("requires 40 GiB disk headroom")
    points, available = select(73_000)
    print("candidate stages", available, "eligible cap", len(points), flush=True)
    if len(points) * 7 < 430_000:
        raise ValueError("preregistered candidate pool below 430000 cells")
    parent = predecessor("r10") / "job_r10"
    snapshot = parent_asset(parent, SNAPSHOT)
    proposed = spec("r11", points, len(snapshot))
    draft, = prepare(parent, proposed, Deadline(3600))
    result = audit(draft)
    result["audited_cells"] = draft.grid.total
    del draft
    small = spec("r11", points[:14], len(snapshot))
    before, = prepare(parent, small, Deadline(1800))
    measured, timing = measurement(before)
    cpu = timing["cpu_seconds"] / timing["cells"]
    rate = min(APPROX_CELLS_PER_HOUR, 16 * .85 * 3600 / cpu)
    desired = max(430_000 + 6, int(5.5*rate))
    count = min(len(points), 510_000//7, desired//7)
    hours = count*7/rate
    if not (430_000 <= count*7 <= 510_000 and 5.0 <= hours <= 6.0):
        raise ValueError(f"preregistered runtime target does not fit: {count*7} cells / {hours:.4f}h")
    timing.update(cpu_seconds_per_cell=cpu, planned_rate=rate, hours=hours, workers=1)
    batch = spec("r11", points[:count], len(snapshot))
    run, = prepare(parent, batch, Deadline(3600))
    stats = dict(eligible_proposals_by_stage=available, selected_by_stage=Counter(p[0] for p in points[:count]))
    stats["prereg_sha256"] = digest((HERE / "z24_prereg.md").read_bytes())
    stats["evidence_sha256"] = {rid: digest(read(root() / f"z24_{rid}_evidence.json", 32*MIB))
                                for rid in ("r6", "r7a", "r7b", "r8", "r9", "r10")}
    ledger_pin = read(root().parent.parent / "ky_store/MANIFEST.sha256", 256).decode().strip()
    if ledger_pin != result["ledger_sha256"]:
        raise ValueError("shared TrialLedger changed after overlap audit")
    files = {"code.tar": archive(parent), "batch.json": encode(batch), SNAPSHOT: snapshot,
             "seed.tar": seed_tar(before, run, batch, measured)}
    package(job, batch, run, files, timing, stats, result)


if __name__ == "__main__":
    main()
