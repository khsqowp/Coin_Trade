"""Assemble a Z12 job and emit its object inventory without calling AWS."""
import argparse
import ast
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tarfile

from ba5_common import MAX_INPUT, atomic, data, digest, encode, repo_root
from z12_standalone_run import declaration, read, snapshot_name
from z8_inputs import unpack
from z8_k3_worker import ARMS

BASE = Path("scratchpad/strategy_bt")
HARNESS = BASE / "harness"
FROZEN = BASE / "aws_sprint/i_crypto_lane_s.py"
FROZEN_SHA256 = "2280d0307cd5f0f5d5cf7147c832be375d7b0a68fc6eea33cd246baa592f685a"


def spec_from_z11(source, deadline, shards, counts=None):
    plan = json.loads(read(source / "measurement_plan.json", 1024**2))
    declared = json.loads(read(source / "z8_grid.json", 1024**2))
    entries = []
    for entry in declared["grids"]:
        market = entry["market"]
        snapshot = plan["snapshots"][market]
        if (snapshot["file"] != snapshot_name(market) or entry["group_size"] != 16
                or (counts and not 1 <= counts[market] <= entry["count"])):
            raise ValueError("incompatible Z11 declaration")
        entries.append(dict(market=market, count=counts[market] if counts else entry["count"],
                            axes=entry["axes"], scenarios=[list(arm) for arm in ARMS],
                            input_sha256=snapshot["sha256"], input_bytes=snapshot["bytes"]))
    return dict(deadline_seconds=deadline, shards=shards, grids=entries)


def git(*args):
    return subprocess.check_output(("git", "-c", "gc.auto=0", *args), cwd=repo_root())


def archive(commit):
    """Resolve imports against Git blobs, preserving paths used by K3 code hashes."""
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("expected a full Git commit SHA")
    bases = [HARNESS, BASE / "aws_sprint", BASE / "orderblock_loop"]
    tracked = set(git("ls-tree", "-r", "--name-only", commit, "--", *map(str, bases))
                  .decode().splitlines())
    local_frozen = str(FROZEN) not in tracked
    available = tracked | {str(FROZEN)}
    queue = [HARNESS / "z12_standalone_run.py", HARNESS / "z12_cloud_io.py"]
    if str(HARNESS / "z15_checkpoint.py") in tracked:
        queue.append(HARNESS / "z15_checkpoint.py")
    included = {str(HARNESS / "z12_requirements.txt")}
    while queue:
        path = queue.pop()
        if str(path) in included:
            continue
        if str(path) not in available:
            raise ValueError(f"required archive source needs a commit: {path}")
        included.add(str(path))
        raw = (repo_root() / path).read_bytes() if path == FROZEN and local_frozen else git("show", f"{commit}:{path}")
        if path == FROZEN and digest(raw) != FROZEN_SHA256:
            raise ValueError("frozen K3 dependency SHA-256 differs")
        tree = ast.parse(raw, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [name.name for name in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            else:
                continue
            for name in names:
                for base in (path.parent, *bases):
                    stem = base.joinpath(*name.split("."))
                    match = next((p for p in (stem.with_suffix(".py"), stem / "__init__.py")
                                  if str(p) in available), None)
                    if match is not None:
                        queue.append(match)
                        break
    if not included <= available:
        raise ValueError("archive requirements file needs a commit")
    extra = (f"--prefix={FROZEN.parent}/", f"--add-file={FROZEN}", "--prefix=") if local_frozen else ()
    blob = git("archive", "--format=tar", *extra, commit, "--", *sorted(included & tracked))
    with tarfile.open(fileobj=BytesIO(blob), mode="r:") as bundle:
        member = bundle.extractfile(str(FROZEN))
        if member is None or digest(member.read()) != FROZEN_SHA256:
            raise ValueError("archived frozen dependency SHA-256 differs")
    return blob, sorted(included)


def write(path, blob):
    path = data(path)
    if path.exists():
        if read(path, len(blob)) != blob:
            raise ValueError(f"existing job artifact differs: {path.name}")
        return
    atomic(path, blob)


def make(source, output, run_id, spec, commit=None):
    source, output = data(source), data(output)
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,62}", run_id):
        raise ValueError("invalid Z12 run ID")
    prefix = f"z12/{run_id}"
    plan = list(declaration(spec))
    if not plan:
        raise ValueError("empty declaration")
    from shutil import disk_usage
    if disk_usage(data(".")).free < 40 * 1024**3:
        raise RuntimeError("requires at least 40 GiB free")
    files = {"batch.json": encode(spec)}
    results = ["manifest.json", "z12_binding.json", "run.log"]
    for entry, grid in plan:
        name = snapshot_name(grid.market)
        blob = read(source / name, min(entry["input_bytes"], MAX_INPUT))
        if len(blob) != entry["input_bytes"] or digest(blob) != entry["input_sha256"]:
            raise ValueError("Z12 job snapshot differs from its pin")
        unpack(blob, grid.market)
        files[name] = blob
        for group in range(grid.groups):
            name = f"z8_{grid.market}_{group:08d}"
            results.extend((name + ".parquet", name + ".receipt.json"))
    code_paths = []
    if commit:
        files["code.tar"], code_paths = archive(commit)
        files["job.sh"] = git("show", f"{commit}:{HARNESS}/z12_job.sh")
        files["z12_cloud_io.py"] = git("show", f"{commit}:{HARNESS}/z12_cloud_io.py")
    userdata = None
    if any(grid.plan is not None for _, grid in plan):
        if not commit or str(HARNESS / "z15_checkpoint.py") not in code_paths:
            raise ValueError("r3 requires a committed checkpoint uploader")
        template = git("show", f"{commit}:{HARNESS}/z12_userdata.sh.tpl").decode()
        sums = "\n".join(f"{digest(files[name])}  {name}" for name in
                         ("code.tar", "batch.json", *(snapshot_name(grid.market) for _, grid in plan)))
        userdata = template.replace("@RUN@", run_id).replace("@SUMS@", sums).encode()
        if len(userdata) > 16384:
            raise ValueError("r3 user-data exceeds EC2 limit")
        results.extend(("progress.json", "boot.log"))
    output.mkdir(parents=True, exist_ok=True)
    if userdata is not None:
        write(output / "userdata.sh", userdata)
    for name, blob in files.items():
        write(output / name, blob)
    inventory = dict(run_id=run_id, commit=commit, code_paths=code_paths,
                     input={name: dict(key=f"{prefix}/input/{name}", sha256=digest(blob),
                                       bytes=len(blob), file=str(output / name))
                            for name, blob in files.items()},
                     job_env_key=f"{prefix}/input/job.env",
                     marker_key=f"{prefix}/results/status.json",
                     put={name: f"{prefix}/results/{name}" for name in results})
    if userdata is not None:
        inventory["userdata"] = dict(file=str(output / "userdata.sh"), sha256=digest(userdata),
                                     bytes=len(userdata))
    write(output / "inventory.json", encode(inventory))
    return inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Z11 snapshot and planning directory")
    parser.add_argument("output", type=Path)
    parser.add_argument("run_id")
    parser.add_argument("--commit", required=True)
    parser.add_argument("--spec", type=Path, help="use a Z12 batch spec instead of adapting Z11")
    parser.add_argument("--deadline-seconds", type=int, default=3600)
    parser.add_argument("--shards", type=int, default=16)
    args = parser.parse_args()
    data(".")
    spec = (json.loads(read(args.spec, 1024**2)) if args.spec else
            spec_from_z11(data(args.source), args.deadline_seconds, args.shards))
    print(json.dumps(make(args.source, args.output, args.run_id, spec, args.commit), indent=2))


if __name__ == "__main__":
    main()
