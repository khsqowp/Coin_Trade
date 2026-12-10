"""Publish the r6 handoff marker after offline artifact and parity checks."""
import json
from pathlib import Path

from ba5_common import atomic, data, digest, encode
from z17_audit import read
from z20_design import root
from z20_test import hash_file


def main():
    directory = root()
    job = data(directory / "job_r6")
    design = json.loads(read(directory / "z20_design.json", 65536))
    verification = json.loads(read(directory / "z20_ready_check.json", 65536))
    if (verification["cells"] != design["cells"]
            or verification["settings"] != design["settings"]
            or verification["hashes"]["batch.json"] != design["sha256"]
            or not 480000 <= design["cells"] <= 520000
            or verification["units"] != 4 or not 0 < 2*verification["parity"] + verification["resume_replayed_cells"] <= 300
            or verification["failed"]):
        raise ValueError("r6 readiness evidence disagrees")
    for name, pin in verification["hashes"].items():
        if hash_file(job / name) != pin:
            raise ValueError(f"r6 artifact changed after verification: {name}")
    marker = dict(verification, per_area=design["per_area"], deadline_seconds=28800, shards=256,
                  estimated_rate_cells_per_hour=63000,
                  prereg_sha256=digest(Path(__file__).with_name("z20_prereg.md").read_bytes()),
                  s3_prefix="z12/r6", g_pass=0, scope="TRAIN_ONLY_NOT_G")
    atomic(job / "JOB_READY.txt", encode(marker) + b"\n")
    print(marker, flush=True)


if __name__ == "__main__":
    main()
