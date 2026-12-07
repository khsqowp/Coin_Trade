"""Y2 recombination queue: a newly registered module, indicator or data version enqueues
pairs with existing modules.

Regular lane: new x existing SCREENED/CONFIRMED modules (same market, different slot),
only when neither member is FAILED.
Reserved lane: any pair involving a FAILED module (new FAILED or existing FAILED), strictly
capped by rm3 Budget's failed share (default 20%).
Both lanes are ordered by prior promise (best excess of the existing module's evidence
cells), then by key. A pair is skipped when it is already queued or a non-STALE stored cell
in the same market already names both members (no duplicates vs store). FAILED modules
never enter the regular lane.
"""
from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rm3_budget import Budget  # noqa: E402
from y2_store import canonical  # noqa: E402

PROMOTABLE = ("SCREENED", "CONFIRMED")
DEFAULT_FAILED_RATIO = Fraction(1, 5)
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


def _stored_module_sets(cells, market):
    """Extract non-STALE module name sets for the target market; tolerates non-module cells."""
    stored = set()
    for cell in cells.values():
        if cell.get("market") != market or cell.get("status") == "STALE":
            continue
        mods = json.loads(cell["cell_json"]).get("modules")
        if mods:
            stored.add(frozenset(mods))
    return stored


def register_module(store, module, slots=10, failed_ratio=DEFAULT_FAILED_RATIO):
    """Append a module row, then enqueue its combinations. module: dict with module columns."""
    store.append("modules", [{"status": "UNTESTED", "evidence_json": "[]",
                              "regime_validity": "NOT_EVALUATED", "source": "registration",
                              **module}])
    return enqueue_new(store, module["key"], slots=slots, failed_ratio=failed_ratio)


def enqueue_new(store, new_key, slots=10, failed_ratio=DEFAULT_FAILED_RATIO):
    modules = {r["key"]: r for r in store.latest("modules").values()}
    cells = store.latest("cells")
    new = modules[new_key]
    budget = Budget(slots, failed_recombination_ratio=failed_ratio)
    queued = {q["key"] for q in store.latest("queue").values()}
    stored = _stored_module_sets(cells, new["market"])
    candidates = [(module_promise(m, cells), m) for m in modules.values()
                  if m["key"] != new_key and compatible(new, m)]
    if new["status"] == "FAILED":
        # A FAILED module never enters the regular lane; all pairs use the failed_reserve quota.
        regular = []
        reserved = (sorted([(p, m) for p, m in candidates
                            if m["status"] in (*PROMOTABLE, "FAILED")], key=_order)
                    if FAILED_LANE_ENABLED else [])
    else:
        regular = sorted([(p, m) for p, m in candidates if m["status"] in PROMOTABLE], key=_order)
        reserved = (sorted([(p, m) for p, m in candidates if m["status"] == "FAILED"], key=_order)
                    if FAILED_LANE_ENABLED else [])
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


def budget_audit(rows, modules, slots, failed_ratio=DEFAULT_FAILED_RATIO):
    """Audit enqueued rows against Budget caps and FAILED-lane isolation."""
    budget = Budget(slots, failed_recombination_ratio=failed_ratio)
    reg = [r for r in rows if r["lane"] == "regular"]
    res = [r for r in rows if r["lane"] == "failed_reserve"]
    failed_in_regular = []
    for row in reg:
        members = json.loads(row["members_json"])
        if any(modules.get(k, {}).get("status") == "FAILED" for k in members):
            failed_in_regular.append(row["key"])
    compliant = (len(reg) <= budget.regular_slots
                 and len(res) <= budget.failed_slots
                 and len(rows) <= budget.slots
                 and not failed_in_regular)
    return {
        "slots": budget.slots,
        "failed_ratio": float(budget.failed_recombination_ratio),
        "regular_cap": budget.regular_slots,
        "failed_cap": budget.failed_slots,
        "regular_enqueued": len(reg),
        "failed_enqueued": len(res),
        "total_enqueued": len(rows),
        "failed_in_regular": failed_in_regular,
        "compliant": compliant,
    }
