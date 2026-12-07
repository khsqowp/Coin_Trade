"""Y2 recombination queue: a newly registered module, indicator or data version enqueues
pairs with existing modules.

Regular lane: new x existing SCREENED/CONFIRMED modules (same market, different slot).
Reserved lane: new x existing FAILED modules, capped by rm3 Budget's failed share (20%).
Both lanes are ordered by prior promise (best excess of the existing module's evidence
cells), then by key. A pair is skipped when it is already queued or a stored cell already
names both members (no duplicates vs store). FAILED modules never enter the regular lane.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rm3_budget import Budget  # noqa: E402
from y2_store import canonical  # noqa: E402

PROMOTABLE = ("SCREENED", "CONFIRMED")
FAILED_LANE_ENABLED = True  # set False only in the mutation test


def compatible(new, other):
    return (new["market"] == other["market"] and new["name"] != other["name"]
            and new["slot"] != other["slot"])


def module_promise(module, cells):
    best = [cells[k]["excess"] for k in json.loads(module["evidence_json"])
            if k in cells and cells[k]["status"] != "STALE" and cells[k]["excess"] is not None]
    return max(best) if best else None


def pair_key(a, b):
    return sha256(canonical({"members": sorted([a, b])}).encode()).hexdigest()


def _order(item):
    promise, key = item
    return (promise is None, -(promise or 0.0), key["key"])


def register_module(store, module):
    """Append a module row, then enqueue its combinations. module: dict with module columns."""
    store.append("modules", [{"status": "UNTESTED", "evidence_json": "[]",
                              "regime_validity": "NOT_EVALUATED", "source": "registration",
                              **module}])
    return enqueue_new(store, module["key"])


def enqueue_new(store, new_key, slots=10):
    modules = {r["key"]: r for r in store.latest("modules").values()}
    cells = store.latest("cells")
    new = modules[new_key]
    budget = Budget(slots)
    queued = {q["key"] for q in store.latest("queue").values()}
    stored = {frozenset(json.loads(c["cell_json"])["modules"]) for c in cells.values()}
    candidates = [(module_promise(m, cells), m) for m in modules.values()
                  if m["key"] != new_key and compatible(new, m)]
    regular = sorted([(p, m) for p, m in candidates if m["status"] in PROMOTABLE], key=_order)
    reserved = []
    if FAILED_LANE_ENABLED:
        reserved = sorted([(p, m) for p, m in candidates if m["status"] == "FAILED"],
                          key=_order)
    rows = []
    for lane, items, cap in (("regular", regular, budget.regular_slots),
                             ("failed_reserve", reserved, budget.failed_slots)):
        taken = 0
        for promise, other in items:
            if taken >= cap:
                break
            key = pair_key(new_key, other["key"])
            names = frozenset({new["name"], other["name"]})
            if key in queued or any(names <= s for s in stored):
                continue
            queued.add(key)
            taken += 1
            rows.append({"key": key, "lane": lane,
                         "members_json": canonical(sorted([new_key, other["key"]])),
                         "addition_json": canonical(new_key), "priority": promise,
                         "state": "QUEUED", "source": "y2_recompose_queue"})
    store.append("queue", rows)
    return rows
