"""Verify the assembled r5 launch artifacts and their input provenance offline."""
from hashlib import file_digest
from io import BytesIO
import json
from pathlib import Path
import tarfile

from ba5_common import data, digest
from z17_audit import root, source
from z17_make_job import HARNESS
from z17_run import read


def file_hash(path):
    with data(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def main():
    job = data(root() / "job_r5")
    inventory = json.loads(read(job / "inventory.json", 24 * 1024**2))
    assert inventory["run_id"] == "r5"
    script = read(job / "userdata.sh", 16384).decode()
    assert digest(script.encode()) == inventory["userdata"]["sha256"]
    sums = script.split("cat > sums.txt <<EOT\n", 1)[1].split("\nEOT\n", 1)[0].splitlines()
    expected_sums = {}
    for name, record in sorted(inventory["input"].items()):
        path = data(Path(record["file"]))
        assert path == job / name and path.stat().st_size == record["bytes"]
        assert file_hash(path) == record["sha256"]
        if name.endswith(".parquet"):
            assert file_hash(source("r3")[1] / name) == record["sha256"]
        if name.endswith(".parquet") or name in {"code.tar", "batch.json"}:
            expected_sums[name] = record["sha256"]
        print(name, record["bytes"], record["sha256"])
    assert {name: sha for sha, name in (line.split() for line in sums)} == expected_sums
    batch = json.loads(read(job / "batch.json", 1024**2))
    checkpoint_binding = json.dumps({"spec": {"grids": batch["grids"]},
                                     "batches": ["0" * 64 for _ in batch["grids"]]},
                                    separators=(",", ":")).encode()
    assert len(checkpoint_binding) <= 1024**2
    for token in ('shutdown -h +420', 'sleep 300', 'Z12_JOB_ROOT=$TRADING_DATA_DIR/z12/r5',
                  'B=s3://coin-sprint-302263081555-apne2/z12/r5', 'harness/z17_run.py',
                  'z15_checkpoint.py" "$Z12_JOB_ROOT/results" "$Z12_JOB_ROOT/upload"'):
        assert token in script
    blob = read(job / "code.tar", 24 * 1024**2)
    with tarfile.open(fileobj=BytesIO(blob)) as tar:
        names = tar.getnames()
        for name in ("z17_run.py", "z17_worker.py", "z17_tree.py", "z17_plan.py", "z15_checkpoint.py"):
            assert str(HARNESS / name) in names
    print("userdata.sh", (job / "userdata.sh").stat().st_size, file_hash(job / "userdata.sh"))
    print("inventory.json", (job / "inventory.json").stat().st_size, file_hash(job / "inventory.json"))


if __name__ == "__main__":
    main()
