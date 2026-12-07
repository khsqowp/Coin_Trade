"""Y2 incremental re-run planner: which stored cells go STALE after one component changes.

A cell depends on a module when its module_versions map names that module, on a data
snapshot when its data_hash equals the old digest, and on a kernel, benchmark, cost or
validation component when its versions block names that component. Only dependents are
flagged. Each stale cell gets a cache check: the identity it would have after the change
(caller-supplied v2 via rebuild(), plus the updated versions) is looked up by v2.1. If a
non-stale cell with that v2.1 exists the result is reused and nothing is re-run.
shortcut: rebuild() is supplied by the caller (the tree factory). Without it every stale
cell is listed for re-run with reason NO_CACHE_KEY, never silently reused.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rm3_registry import Component, Identity, Versions  # noqa: E402
from y2_store import TABLES  # noqa: E402

VERSION_ROLES = ("kernel", "benchmark", "cost", "validation")
ROLES = ("module", "data") + VERSION_ROLES


@dataclass(frozen=True)
class Change:
    role: str
    name: str
    old: str | None
    new: str

    def __post_init__(self):
        if self.role not in ROLES:
            raise ValueError(f"unknown change role {self.role}")
        if not self.name or not self.new:
            raise ValueError("change needs a component name and a new version")


def stale_by(row, change):
    if change.role == "module":
        used = json.loads(row["module_versions_json"])
        return change.name in used and used[change.name] != change.new
    if change.role == "data":
        return row["data_hash"] == change.old and row["data_hash"] != change.new
    used = json.loads(row["versions_json"])[change.role]
    return used["name"] == change.name and used["version"] != change.new


def updated_versions(row, changes):
    versions = json.loads(row["versions_json"])
    for change in changes:
        if change.role in VERSION_ROLES and versions[change.role]["name"] == change.name:
            versions[change.role]["version"] = change.new
    return Versions(**{role: Component(**item) for role, item in versions.items()})


def promise_key(row):
    """Higher prior excess first; cells without a prior result go last."""
    return (row["excess"] is None, -(row["excess"] or 0.0))


def plan(rows, changes, rebuild=None):
    """rows: latest cell rows. Returns stale, cache hits and the re-run list in priority order."""
    current = {r["key"]: r for r in rows}
    stale = {}
    for row in rows:
        if row["status"] == "STALE":
            continue
        reasons = [f"{c.role}:{c.name}" for c in changes if stale_by(row, c)]
        if reasons:
            stale[row["key"]] = reasons
    hits, rerun = [], []
    for key in stale:
        row = current[key]
        v2 = rebuild(row, changes) if rebuild else None
        if v2 is None:
            rerun.append({"key": key, "reason": "NO_CACHE_KEY"})
            continue
        new_key = Identity(v2, updated_versions(row, changes)).v21
        target = current.get(new_key)
        if target is not None and target["status"] != "STALE":
            hits.append({"key": key, "reused": new_key})
        else:
            rerun.append({"key": key, "reason": "NEW_IDENTITY", "new_key": new_key})
    rerun.sort(key=lambda item: (promise_key(current[item["key"]]), item["key"]))
    return {"stale": {k: stale[k] for k in sorted(stale)}, "hits": hits, "rerun": rerun}


def apply(store, changes, rebuild=None):
    """Mark dependents STALE with a new row each (history is kept). Returns the plan."""
    rows = list(store.latest("cells").values())
    result = plan(rows, changes, rebuild)
    names = [name for name, _ in TABLES["cells"]]
    by_key = {r["key"]: r for r in rows}
    updates = [{**{n: by_key[key][n] for n in names}, "status": "STALE",
                "stale_reason": ";".join(reasons)}
               for key, reasons in result["stale"].items()]
    result["written"] = store.append("cells", updates)
    return result
