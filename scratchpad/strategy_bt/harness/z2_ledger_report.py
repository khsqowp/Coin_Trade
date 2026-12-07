"""Z2 denominator ledger status report across markets, scopes, statuses, and modules."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))

import z2_backfill_y3 as zb  # noqa: E402
from y2_store import KnowledgeStore  # noqa: E402


def summarize_store(store_root: Path | None = None) -> dict:
    store = KnowledgeStore(store_root)
    cells = list(store.latest("cells").values())
    exps = list(store.latest("experiments").values())
    mods = list(store.latest("modules").values())
    ledger = zb.build_trial_ledger(store)

    denom_cells = [c for c in cells if c.get("denominator")]
    by_market = Counter(c["market"] for c in denom_cells)
    by_market_status = Counter((c["market"], c["status"]) for c in denom_cells)
    by_market_val = Counter((c["market"], c["validation_status"]) for c in denom_cells)
    by_scope_status = Counter((c["scope"], c["status"]) for c in denom_cells)
    by_scope_val = Counter((c["scope"], c["validation_status"]) for c in denom_cells)
    by_failure_code = Counter(c["failure_code"] or "NONE" for c in denom_cells)
    by_reason = Counter()
    for c in denom_cells:
        m = json.loads(c.get("metrics_json") or "{}")
        for r in m.get("failure_reasons", []):
            by_reason[r] += 1

    mod_summaries = []
    for m in sorted(mods, key=lambda x: x["key"]):
        rv = m.get("regime_validity")
        parsed = None
        try:
            parsed = json.loads(rv) if rv and rv.startswith("{") else None
        except json.JSONDecodeError:
            parsed = None
        mod_summaries.append({
            "key": m["key"],
            "market": m["market"],
            "name": m["name"],
            "slot": m["slot"],
            "status": m["status"],
            "evidence_count": len(json.loads(m["evidence_json"])),
            "validity_summary": parsed.get("validity_summary") if parsed else rv,
            "validation_status": parsed.get("validation_status") if parsed else None,
            "failure_reasons": parsed.get("failure_reasons", []) if parsed else [],
            "regimes": parsed.get("regimes", {}) if parsed else {},
        })

    return {
        "store_verify": store.verify(),
        "trial_ledger": ledger.summary(),
        "total_cells": len(cells),
        "denominator_cells": len(denom_cells),
        "confirmed_cells": sum(1 for c in cells
                               if c["status"] == "CONFIRMED" or c["validation_status"] == "CONFIRMED"),
        "by_market": dict(sorted(by_market.items())),
        "by_market_status": {f"{m}:{s}": n for (m, s), n in sorted(by_market_status.items())},
        "by_market_validation_status": {f"{m}:{s}": n for (m, s), n in sorted(by_market_val.items())},
        "by_scope_status": {f"{sc}:{s}": n for (sc, s), n in sorted(by_scope_status.items())},
        "by_scope_validation_status": {f"{sc}:{s}": n for (sc, s), n in sorted(by_scope_val.items())},
        "by_failure_code": dict(sorted(by_failure_code.items())),
        "by_failure_reason": dict(sorted(by_reason.items())),
        "experiments_total": len(exps),
        "modules_total": len(mods),
        "modules_not_evaluated": sum(1 for m in mods
                                     if m["regime_validity"] in ("", "NOT_EVALUATED", None)),
        "modules": mod_summaries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=None)
    args = parser.parse_args()
    print(json.dumps(summarize_store(args.store), indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
