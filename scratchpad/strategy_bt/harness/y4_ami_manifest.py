"""Fail-closed AMI content check for BA5: approved source tree only, no market or TRAIN data.

Run against the AMI root (mounted snapshot or builder rootfs) before imaging:
  y4_ami_manifest.py --plan /abs/path/ba5_plan.json --root /mnt/ami-root
Market and TRAIN inputs never live in the AMI; each run uploads its own panel to S3.
"""
import argparse
import json
import os
import sys
from hashlib import sha256
from pathlib import Path

REPO_REL = "home/noroot/CODE/Coin_Trade"
DATA_TARGET = "/mnt/hdd2tb/trading_data"
TRUST_REL = ".git/ba5_approval_public.pem"
VENV_REL = ".venv"
DATA_SUFFIXES = frozenset({
    ".parquet", ".csv", ".tsv", ".feather", ".arrow", ".zst", ".gz", ".bz2", ".xz", ".zip",
    ".tar", ".jsonl", ".ndjson", ".pkl", ".pickle", ".npy", ".npz", ".h5", ".hdf5", ".db",
    ".sqlite", ".sqlite3", ".log"})


def _digest(path):
    return sha256(path.read_bytes()).hexdigest()


def _data_shaped(rel):
    return Path(rel).suffix.lower() in DATA_SUFFIXES


def verify(plan, root, *, trust_owner=0):
    """Return a report dict; ok is True only when no violation was found."""
    root = Path(root)
    sources = plan.get("sources")
    if not isinstance(sources, dict) or not sources:
        raise ValueError("plan has no approved source tree")
    violations, checked = [], 0
    repo = root / REPO_REL
    if not repo.is_dir():
        violations.append("approved repository tree missing")
    link = repo / "trading_data"
    if not link.is_symlink() or os.readlink(link) != DATA_TARGET:
        violations.append("trading_data must be a symlink to /mnt/hdd2tb/trading_data")
    for dirpath, _dirnames, filenames in os.walk(root / "mnt"):
        for name in filenames:
            violations.append(f"file under AMI /mnt: {Path(dirpath, name).relative_to(root)}")
    for name in sources:
        if not (repo / name).is_file() or (repo / name).is_symlink():
            violations.append(f"planned source missing: {name}")
    for dirpath, dirnames, filenames in os.walk(repo):
        here = Path(dirpath)
        for name in filenames + dirnames:
            full = here / name
            if full.is_symlink() and full != link:
                violations.append(f"unexpected symlink: {full.relative_to(repo)}")
        for name in filenames:
            full = here / name
            rel = full.relative_to(repo).as_posix()
            if full.is_symlink():
                continue
            if _data_shaped(rel):
                violations.append(f"data-shaped file in repository: {rel}")
            if rel.startswith(VENV_REL + "/"):
                checked += 1
                continue
            if rel in sources:
                checked += 1
                if _digest(full) != sources[rel]:
                    violations.append(f"source hash differs from plan: {rel}")
            elif rel == TRUST_REL:
                checked += 1
                info = full.stat()
                if trust_owner is not None and info.st_uid != trust_owner:
                    violations.append("trust key is not owned by the required user")
                if info.st_mode & 0o022:
                    violations.append("trust key is group or world writable")
            else:
                violations.append(f"unexpected file: {rel}")
    home = root / "home" / "noroot"
    if home.is_dir():
        for dirpath, _dirnames, filenames in os.walk(home):
            if Path(dirpath).is_relative_to(repo):
                continue
            for name in filenames:
                rel = Path(dirpath, name).relative_to(root).as_posix()
                if _data_shaped(rel):
                    violations.append(f"data-shaped file outside repository: {rel}")
    return dict(ok=not violations, checked=checked, approved_sources=len(sources),
                violations=violations[:200], violation_count=len(violations))


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, help="absolute path to the --plan-out receipt")
    parser.add_argument("--root", required=True, help="absolute path to the AMI root")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    receipt = json.loads(Path(args.plan).read_bytes())
    report = verify(receipt["plan"], args.root)
    print(json.dumps(report, indent=2, sort_keys=True))
    if not report["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
