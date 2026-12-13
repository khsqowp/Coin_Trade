"""Verify a completed offline package and replay its real measurement receipts."""
from collections import Counter
from math import isfinite
from pathlib import Path
import argparse
import json
import sqlite3

from ba5_common import data, digest, encode
from z12_standalone_run import read
from z29_merge import SCHEMA, prepare_job, seed, summary, upsert, verified_rows
from z29_worker import TARGETS, TARGET_CAP, root


def verify_inputs(job, index):
    caps = {"code.tar": 8*1024**2, "batch.json": 16*1024**2,
            "seed.tar": 24*1024**2, "z8_k3_coin.parquet": 512*1024**2, TARGETS: TARGET_CAP}
    if set(index["input"]) != set(caps):
        raise ValueError("input inventory differs")
    if any(not 0 < pin["bytes"] <= caps[name] for name, pin in index["input"].items()):
        raise ValueError("input size exceeds read cap")
    for name, pin in index["input"].items():
        raw = read(job / name, pin["bytes"])
        if (len(raw) != pin["bytes"] or digest(raw) != pin["sha256"]
                or read(job / "inputs" / name, pin["bytes"]) != raw):
            raise ValueError(f"{name} SHA, size or input copy differs")
    userdata = read(job / "userdata.sh", 16384)
    if digest(userdata) != index["userdata"]["sha256"] or len(userdata) != index["userdata"]["bytes"]:
        raise ValueError("userdata SHA or size differs")
    if (b"z29_targets.npz" not in userdata or b"shutdown -h +660" not in userdata or b"/z12/r16" not in userdata
            or b"z29_run.py" not in userdata or b"z15_checkpoint.py" not in userdata
            or b"export Z29_CLOUD_RUNTIME=1\n" not in userdata
            or f"NW={index['timing']['cloud_workers']}\n".encode() not in userdata):
        raise ValueError("userdata contract differs")


def verify_seed(job):
    index, batch, run, pin = prepare_job(job)
    files = seed(job, index)
    binding = files["z12_binding.json"]
    if binding != encode(pin) or len(binding) != index["binding_bytes"]:
        raise ValueError("checkpoint binding bytes differ")
    counts = Counter()
    cpu = 0.
    groups = sorted(name for name in files if name.endswith(".parquet"))
    if len(files) != 1 + 2*len(groups):
        raise ValueError("unexpected seed member")
    from z29_analysis import process
    with sqlite3.connect(":memory:") as db:
        db.executescript(SCHEMA)
        for name in groups:
            group = int(Path(name).stem.rsplit("_", 1)[-1])
            if run.part(group) != name:
                raise ValueError("invalid seed checkpoint name")
            raw = files[name]
            saved = json.loads(files[name.replace(".parquet", ".receipt.json")])
            rows = verified_rows(run, group, raw, saved)
            if saved["failed_ids"]:
                raise ValueError("seed has failed cells")
            cpu += saved["cpu_seconds"]
            for row in rows:
                args = ("r16", row, saved["sha256"], run.batch, name, saved["cpu_seconds"]/len(rows))
                counts[upsert(db, *args)] += 1
                counts[upsert(db, *args)] += 1
        ledger = summary(db)
        analysis = process(db)
    if (not isfinite(cpu) or abs(cpu-index["timing"]["cpu_seconds"]) > 1e-8
            or counts != {"inserted": index["timing"]["cells"], "replayed": index["timing"]["cells"]}
            or ledger["cells_counted_in_denominator"] != index["timing"]["cells"]):
        raise ValueError("seed TrialLedger accounting or replay differs")
    return dict(checkpoints=len(groups), seed_setting_states=analysis["setting_states"], counts=dict(counts), ledger=ledger,
                batch_bytes=len(encode(batch)), binding_bytes=len(binding),
                largest_receipt_bytes=max(len(files[n]) for n in files if n.endswith(".receipt.json")),
                largest_part_bytes=max(len(files[n]) for n in groups))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path, nargs="?", default=root() / "job_r16")
    job = data(parser.parse_args().job)
    index = json.loads(read(job / "inventory.json", 32*1024**2))
    verify_inputs(job, index)
    print(json.dumps(verify_seed(job), sort_keys=True))
