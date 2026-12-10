"""Verify every planned identity against the archived r1–r5 declarations."""
import json

from ba5_common import atomic, digest, encode
from z12_standalone_run import Deadline, read
from z21_measure import root
from z21_run import prepare

HISTORY = {
    "r1": "cf0c444fa28143e857a50e01013c9aa03d509a5abd59f7c8b13519d483168668",
    "r2": "01904f0990910cc7e5837a1d96390c2d54262998626dc974f1888cf5e39a8c44",
    "r3": "d44ab96f43318d4fc281c566c930951aec40f37506a3d1d8cfb5eddd588f6023",
    "r4": "6db1da6e2c89ee90680c9a68674384186c3c360775e38d5723ec24ce8d814fb2",
}


def audit(indices):
    from z19_merge import MANIFEST_SHA

    seen = set()
    for job in indices:
        folder = root() / ("job_" + job["run_id"])
        batch = json.loads(read(folder / "batch.json", 65536))
        run, = prepare(folder, batch, Deadline(600))
        for ordinal in range(run.grid.total):
            cid = run.expected(ordinal)["cell_id"]
            if cid in seen:
                raise ValueError("duplicate r7 cell ID")
            seen.add(cid)
    counts = {}
    for name, pin in {**HISTORY, "r5": MANIFEST_SHA}.items():
        archive = "aws_r4_final" if name == "r4" else "aws_" + name
        folder = root().parent / "z12_20261208" / archive / "res"
        blob = read(folder / "manifest.json", 256 * 1024**2)
        if digest(blob) != pin:
            raise ValueError(f"archived {name} declaration SHA differs")
        catalog = json.loads(blob)["declared_cell_ids"]
        if not seen.isdisjoint(catalog):
            raise ValueError(f"existing {name} cell IDs overlap")
        counts[name] = len(catalog)
    report = dict(r7_unique=len(seen), historical_ids=counts, overlap=0,
                  r6="Z20 bare K2 namespace; distinct from all Z21 sizing-wrapper identities")
    atomic(root() / "identity_audit.json", encode(report))
    return report
