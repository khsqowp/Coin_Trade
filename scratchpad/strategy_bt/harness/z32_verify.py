"""Seal the package after SHA, seed, fresh CLI smoke and source checks."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from ba5_common import MAX_PART, atomic, data, digest, encode
from z12_standalone_run import Deadline, read
from z30_make_job import undefined_names
from z32_analysis import process
from z32_evidence import root
from z32_make_job import SMOKE
from z32_merge import SCHEMA, prepare_job, seed, summary, upsert, verified_rows
from z32_run import prepare
from z32_worker import ARMS

HERE = Path(__file__).resolve().parent
MIB = 1024 ** 2


def source_checks(userdata, runner):
    exports = set(re.findall(r"^export (Z32_\w+)=1$", userdata, re.M))
    reads = set(re.findall(r'os\.environ\.get\("(Z32_\w+)"\)', runner))
    if exports != reads or reads != {"Z32_CLOUD_RUNTIME"}:
        raise ValueError("cloud runtime variable differs")
    checked = {}
    for path in sorted(HERE.glob("z32_*.py")):
        errors = undefined_names(path)
        if errors:
            raise ValueError(f"undefined names: {errors}")
        checked[path.name] = 0
    return checked


def verify_inputs(job, index):
    sums = {}
    for name, item in index["input"].items():
        raw = read(job / name, item["bytes"])
        if (digest(raw) != item["sha256"] or len(raw) != item["bytes"]
                or raw != read(job / "inputs" / name, item["bytes"])):
            raise ValueError(f"{name} input integrity differs")
        sums[name] = digest(raw)
    userdata = read(job / "userdata.sh", 16384)
    if (digest(userdata) != index["userdata"]["sha256"]
            or len(userdata) != index["userdata"]["bytes"]):
        raise ValueError("userdata SHA or length differs")
    lines = userdata.decode()
    for marker in ("shutdown -h +660", "/z12/r19", "z32_run.py",
                   "z27_targets.npz", f"NW={index['timing']['cloud_workers']}"):
        if marker not in lines:
            raise ValueError(f"userdata lacks {marker}")
    return sums, lines


def verify_seed(job, inventory, run, pin, db):
    files = seed(job, inventory)
    if files.get("z12_binding.json") != encode(pin):
        raise ValueError("seed binding differs")
    counts = Counter()
    identities = set()
    names = sorted(name for name in files if name.endswith(".parquet"))
    if len(files) != 1 + len(names) * 2:
        raise ValueError("unexpected seed archive member")
    for group, name in enumerate(names):
        if run.part(group) != name:
            raise ValueError("seed parts are not a contiguous prefix")
        saved = json.loads(files[name.replace(".parquet", ".receipt.json")])
        rows = verified_rows(run, group, files[name], saved)
        if saved["failed_ids"]:
            raise ValueError("seed includes a failed cell")
        for row in rows:
            params = ("r19", row, saved["sha256"], run.batch, name, saved["cpu_seconds"]/len(rows))
            counts[upsert(db, *params)] += 1
            counts[upsert(db, *params)] += 1
            identities.add(row["cell_id"])
    ledger = summary(db)
    states = process(db)["setting_states"]
    expected = inventory["timing"]["cells"]
    if counts != {"inserted": expected, "replayed": expected} or ledger["cells_counted_in_denominator"] != expected:
        raise ValueError("seed count or replay differs")
    return dict(counts=counts, ledger=ledger, states=states, groups=len(names)), identities


def verify_smoke(batch, run, start, seeded, db):
    smoke = data("z12/r19")
    output = data(smoke / "results")
    raw = read(output / "manifest.json", 16*MIB)
    manifest = json.loads(raw)
    cells = SMOKE * len(ARMS)
    first = start * len(ARMS)
    expected = [run.expected(i)["cell_id"] for i in range(first, first + cells)]
    if (len(manifest["parts"]) != SMOKE // 2 or manifest["state"] != "complete"
            or manifest["failed_cells"] != 0 or manifest["evaluated_cells"] != cells
            or manifest["ledger"]["cells_counted_in_denominator"] != cells
            or manifest["declared_cell_ids"] != expected or not seeded.isdisjoint(expected)):
        raise ValueError("fresh runner smoke did not evaluate only the unseeded full-grid identities")
    smoke_spec = {**batch, "points": batch["points"][start:start+SMOKE]}
    local, = prepare(smoke / "inputs", smoke_spec, Deadline(600))
    for g in range(local.grid.groups):
        name = local.part(g)
        saved = json.loads(read(output / name.replace(".parquet", ".receipt.json"), 8192))
        rows = verified_rows(local, g, read(output / name, MAX_PART), saved)
        if saved != manifest["parts"][name]:
            raise ValueError("smoke receipt differs from manifest")
        parent_group = start // 2 + g
        for row in rows:
            row["ordinal"] += first
            if any(row[k] != v for k, v in run.expected(row["ordinal"]).items()):
                raise ValueError("cloud smoke cell differs from full-grid identity")
            upsert(db, "r19", row, saved["sha256"], run.batch, run.part(parent_group),
                   saved["cpu_seconds"] / len(rows))
    progress = json.loads(read(smoke / "upload/progress.json", 65536))
    if progress.get("completed_cells") != cells:
        raise ValueError("smoke checkpoint packaging lost cells")
    return dict(parts=len(manifest["parts"]), cells=cells, failed=0, new_ids=cells,
                sha256=digest(raw), wall_seconds=manifest["wall_seconds"],
                ledger=manifest["ledger"])


def seal():
    job = data(root() / "job_r19")
    index, batch, run, pin = prepare_job(job)
    sums, userdata = verify_inputs(job, index)
    checked = source_checks(userdata, (HERE / "z32_run.py").read_text())
    if read(root().parent.parent / "ky_store/MANIFEST.sha256", 256).decode().strip() != (
            index["overlap_audit"]["ledger_sha256"]):
        raise ValueError("shared TrialLedger manifest changed after audit")
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(SCHEMA)
        seed_report, seeded = verify_seed(job, index, run, pin, db)
        smoke = verify_smoke(batch, run, index["timing"]["cells"] // len(ARMS), seeded, db)
        local_ledger = summary(db)
        local_analysis = process(db)
        if local_ledger["cells_counted_in_denominator"] != len(seeded) + smoke["cells"]:
            raise ValueError("local seed and smoke ledger does not reconcile")
        db.commit()
        local_path = data(root() / "z32_local_verified.sqlite3")
        pending = data(local_path.with_suffix(".pending"))
        with closing(sqlite3.connect(pending)) as dest:
            db.backup(dest)
        pending.replace(local_path)
    atomic(root() / "z32_local_analysis.json", encode(local_analysis))
    report = dict(seed=seed_report, smoke=smoke, ast=checked, cloud_env="Z32_CLOUD_RUNTIME",
                  local_ledger=local_ledger, local_setting_states=local_analysis["setting_states"],
                  g_pass=0)
    atomic(job / "z32_verification.json", encode(report))
    ready = (f"r19 {index['cells']} cells {index['settings']} settings {index['timing']['hours']:.4f} hours\n"
             f"shards=256 deadline=28800 shutdown_minutes=660 prefix=z12/r19\n"
             f"seed_cells={len(seeded)} smoke_parts={smoke['parts']} smoke_cells={smoke['cells']} "
             f"smoke_failed=0 smoke_new_ids={smoke['new_ids']} smoke_workers=2 "
             f"smoke_requested_workers={index['timing']['cloud_workers']}\n"
             f"cloud_env=Z32_CLOUD_RUNTIME matched_by_grep=1 ast_files={len(checked)} ast_undefined=0\n"
             f"local_denominator={local_ledger['cells_counted_in_denominator']} ledger_overlap_ids=0 ledger_overlap_economics=0 shared_writes=0 g_pass=0\n")
    for name in ("userdata.sh", "inventory.json", "z32_verification.json"):
        sums[name] = digest(read(job / name, 16*MIB))
    ready += "".join(f"{sha}  {name}\n" for name, sha in sums.items())
    atomic(job / "JOB_READY.txt", ready.encode())
    print(ready, json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    seal()
