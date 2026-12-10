"""Verify packaged SHA bindings and the local measurement prefix without replay."""
import argparse
from io import BytesIO
from dataclasses import replace
import json
import tarfile

from ba5_common import atomic, digest, encode
from z12_standalone_run import Deadline, read, receipt
from rm0_contract import TrialLedger, TrialState
from z23_make_job import binding
from z23_run import prepare
from z23_select import root


def verify(name):
    job = root() / f"job_{name}"
    lines = read(job / "JOB_READY.txt", 8192).decode().splitlines()
    pins = dict(reversed(line.split("  ")) for line in lines[1:])
    raw = read(job / "inventory.json", 65536)
    inventory = json.loads(raw)
    blobs = {}
    for filename, item in inventory["input"].items():
        blob = read(job / filename, item["bytes"])
        if (len(blob) != item["bytes"] or digest(blob) != item["sha256"]
                or read(item["file"], item["bytes"]) != blob
                or item["key"] != f"z12/{name}/input/{filename}"):
            raise ValueError("input inventory does not match package")
        blobs[filename] = blob
    blobs["userdata.sh"] = read(job / "userdata.sh", 16384)
    blobs["inventory.json"] = raw
    if pins != {filename: digest(blob) for filename, blob in blobs.items()}:
        raise ValueError("JOB_READY SHA-256 list differs")
    shell = blobs["userdata.sh"].decode()
    if ("shutdown -h +660" not in shell or f"/z12/{name}" not in shell
            or "z23_run.py" not in shell or "@RUN@" in shell or "@SUMS@" in shell):
        raise ValueError("boot script does not bind the phase-two job")
    batch = json.loads(blobs["batch.json"])
    run, = prepare(job, batch, Deadline(1800))
    if (run.grid.total != inventory["cells"] or len(run.grid.plan.points) != inventory["settings"]
            or inventory["groups"] != run.grid.groups or batch["shards"] != 256
            or batch["deadline_seconds"] != 28800):
        raise ValueError("inventory does not describe batch")
    with tarfile.open(fileobj=BytesIO(blobs["seed.tar"]), mode="r:") as tar:
        saved_binding = json.load(tar.extractfile("z12_binding.json"))
        if saved_binding != binding(run, batch):
            raise ValueError("seed declaration binding differs")
        seeded = 0
        ledger = TrialLedger()
        ids = []
        for group in range(min(run.grid.groups, 7)):
            part = run.part(group)
            saved = json.load(tar.extractfile(part.replace(".parquet", ".receipt.json")))
            raw = tar.extractfile(part).read()
            if (saved["failed_ids"] or saved != receipt(
                    run, group, raw, saved["cpu_seconds"], saved["wall_seconds"])):
                raise ValueError("seed checkpoint differs")
            seeded += saved["cells"]
            for cell_id in saved["cell_ids"]:
                record = ledger.admit(cell_id)
                ledger.update(replace(record, state=TrialState.SCREENED,
                                      cpu_seconds=saved["cpu_seconds"] / saved["cells"]))
                ids.append(cell_id)
        if seeded != inventory["timing"]["cells"]:
            raise ValueError("seeded count differs")
    summary = ledger.summary()
    if summary["cells_counted_in_denominator"] != seeded:
        raise ValueError("duplicate local measurement admission")
    atomic(root() / f"z23_local_ledger_{name}.json", encode(dict(
        summary=summary, admitted=ids, job_inventory_sha256=digest(blobs["inventory.json"]))))
    print(name, f"{len(pins)}/{len(pins)} SHA-256; {seeded} seeded cells; "
          f"{run.grid.total} declared cells; binding and plan verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", choices=("r9", "r10"))
    for name in parser.parse_args().runs:
        verify(name)
