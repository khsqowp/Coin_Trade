"""Y2 ingest: backfill K3/X2 pilot cells, the X1 early check, and the legacy registry rows.

Idempotent: the store dedupes on key and content digest, so a second run writes 0 rows.
Statuses are honest: nothing is CONFIRMED and every row carries TRAIN_ONLY_NOT_G.
Identities: K3 cells keep their recorded v2 (v21 is recomputed and checked). X2 cells have
no recorded v2, so v2 is derived from the cell and the data digest (identity_kind
v2_derived). K3 module versions are the kernel version because the pilot did not record
per-module hashes. Data digest is the SHA-256 of the run's provenance block.
"""
from __future__ import annotations

from collections import Counter
import argparse
import json
import os
from hashlib import sha256
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import REPO_ROOT, require_trading_data_dir  # noqa: E402
from rm0_contract import ParamAxis  # noqa: E402
from rm3_registry import Component, Identity, Space, Versions  # noqa: E402
from y2_store import KnowledgeStore, canonical, file_sha  # noqa: E402

TRADING = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
LEGACY = REPO_ROOT / "docs/research/registry.jsonl"
STATUS = "TRAIN_ONLY_NOT_G"
VERDICT_MAP = {"REJECT": ("FAILED", "LEGACY_UNCODED"),
               "VALIDATION_REQUIRED": ("UNVERIFIED", ""),
               "NOT_EVALUABLE": ("DATA_INSUFFICIENT", "LEGACY_NOT_EVALUABLE"),
               "BLOCKED": ("DATA_INSUFFICIENT", "LEGACY_BLOCKED"),
               # The one PASS (id 65) is a paper-live note built from a subagent summary.
               "PASS": ("UNVERIFIED", "")}
MODULE_SLOTS = {"coin": {"funding": "Indicator", "atr_stop": "Stop"},
                "us": {"ma_ratio": "Indicator", "inverse_vol": "Sizing"}}
# Finest lattice the staged search visited (divisor 2 of the pilot axes, step 20->10, 1->0.5).
K3_SPACES = {
    "coin": Space({"lookback": ParamAxis(10, 50, 10, int),
                   "threshold": ParamAxis(-1., 1., 0.5, float),
                   "funding": ParamAxis(False, True, 1, bool),
                   "atr_stop": ParamAxis(False, True, 1, bool)}),
    "us": Space({"lookback": ParamAxis(10, 50, 10, int),
                 "threshold": ParamAxis(-1., 1., 0.5, float),
                 "ma_ratio": ParamAxis(False, True, 1, bool),
                 "inverse_vol": ParamAxis(False, True, 1, bool)}),
}
TOKENS = {"k3_pilot": r"\bK3\b", "x1_early": r"\bX1\b", "x2_switch": r"\bX2\b"}
SCOPES = ("k3:coin", "k3:us", "x2:switch")


def load(name):
    return json.loads((TRADING / name).read_text(encoding="utf-8"))


def digest_of(value):
    return sha256(canonical(value).encode()).hexdigest()


def versions_of(block):
    return Versions(**{role: Component(**item) for role, item in block.items()})


def k3_cell_rows(market):
    block = load("k3_pilot_20261207.json")["markets"][market]
    versions = versions_of(block["versions"])
    data_hash = digest_of(block["provenance"])
    space = dict(K3_SPACES[market].axes)
    rows = []
    for index, item in enumerate(block["cells"]):
        cell = item["cell"]
        modules = sorted(cell.get("modules", []))
        if Identity(item["v2"], versions).v21 != item["v21"]:
            raise ValueError(f"{market} cell {index}: stored v21 disagrees with v2 and versions")
        values = {"lookback": cell["lookback"], "threshold": cell["threshold"],
                  **{m: m in modules for m in MODULE_SLOTS[market]}}
        in_space = (not set(cell) - {"lookback", "threshold", "modules"}
                    and all(space[k].accepts(v) for k, v in values.items()))
        codes = item["failure_codes"]
        rows.append({
            "key": item["v21"], "v2": item["v2"], "versions_json": canonical(block["versions"]),
            "module_versions_json": canonical({m: versions.kernel.version for m in modules}),
            "data_hash": data_hash,
            "cell_json": canonical({"cell": cell, "modules": modules}),
            "scenario_json": canonical({"cost": cell.get("cost", 1),
                                        "delay": cell.get("delay", 1),
                                        "sample": cell.get("sample")}),
            "scope": f"k3:{market}", "market": market, "status": item["state"],
            "failure_code": codes[0] if codes else "",
            "excess": item["excess_vs_benchmark"],
            "excess_json": canonical({"primary": item["excess_vs_benchmark"],
                                      "error": item["error"]}),
            "metrics_json": "{}", "regime_json": "{}", "benchmarks_json": "{}",
            "research_status": STATUS, "validation_status": "NOT_RUN", "denominator": True,
            "space_member": bool(in_space),
            "coord": canonical(values) if in_space else "",
            "identity_kind": "v2_recorded", "source": "k3_pilot_20261207.json",
            "source_ref": f"markets.{market}.cells[{index}]", "stale_reason": "",
        })
    return rows, module_rows(market, rows, versions)


def module_rows(market, rows, versions):
    out = []
    for module, slot in MODULE_SLOTS[market].items():
        members = [r for r in rows if module in json.loads(r["cell_json"])["modules"]]
        states = Counter(r["status"] for r in members)
        if states["SCREENED"]:
            status = "SCREENED"
        elif members and states["FAILED"] == len(members):
            status = "FAILED"
        elif states["DATA_INSUFFICIENT"]:
            status = "DATA_INSUFFICIENT"
        else:
            status = "UNTESTED"
        out.append({"key": f"{market}:{module}@{versions.kernel.version}", "name": module,
                    "version": versions.kernel.version, "slot": slot, "market": market,
                    "status": status, "evidence_json": canonical([r["key"] for r in members]),
                    "regime_validity": "NOT_EVALUATED",
                    "source": "k3_pilot_20261207.json (kernel version as module version)"})
    return out


def x2_cell_rows():
    doc = load("x2_switch_20261207.json")
    data_hash = digest_of(doc["provenance"])
    here = HERE / "x2_switch.py"
    versions = Versions(Component("x2-regime-switch", file_sha(here)),
                        Component("x2-static-refs", file_sha(here)),
                        Component("x2-fees-" + canonical(doc["fees"]), "1"),
                        Component("x2-analyze", file_sha(HERE / "x2_analyze.py")))
    rows = []
    for index, item in enumerate(doc["cells"]):
        cell, record = item["cell"], item["record"]
        v2 = digest_of({"scope": "x2:switch", "cell": cell, "data_hash": data_hash})
        excess = record["excess_vs_benchmark"]
        if excess is None:
            status, code = "DATA_INSUFFICIENT", "DATA_SAMPLE"
        elif excess > 0:
            status, code = "SCREENED", ""
        else:
            status, code = "FAILED", "SCREEN_NONPOSITIVE"
        base = cell["cost"] == 1 and cell["delay"] == 1 and "sample" not in cell
        coord = canonical([cell["det"], cell["window"], cell["thr"], cell["hold"],
                           cell["low"], cell["high"]]) if base else ""
        rows.append({
            "key": Identity(v2, versions).v21, "v2": v2,
            "versions_json": canonical({k: vars(v) for k, v in vars(versions).items()}),
            "module_versions_json": "{}", "data_hash": data_hash,
            "cell_json": canonical({"cell": cell}),
            "scenario_json": canonical({"cost": cell["cost"], "delay": cell["delay"]}),
            "scope": "x2:switch", "market": "coin", "status": status, "failure_code": code,
            "excess": excess, "excess_json": canonical({"primary": excess}),
            "metrics_json": canonical(record["metrics"]),
            "regime_json": canonical(record["regime_metrics"]),
            "benchmarks_json": canonical({n: {"status": b["status"], "days": b["days"],
                                              "excess_cagr": b.get("excess_cagr")}
                                          for n, b in record["benchmarks"].items()}),
            "research_status": STATUS, "validation_status": "NOT_RUN", "denominator": True,
            "space_member": base, "coord": coord, "identity_kind": "v2_derived",
            "source": "x2_switch_20261207.json", "source_ref": f"cells[{index}]",
            "stale_reason": "",
        })
    return rows


def legacy_rows():
    seen, out = set(), []
    for line in LEGACY.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if type(item["id"]) is not int or item["id"] in seen:
            raise ValueError("invalid or duplicate legacy row")
        seen.add(item["id"])
        status, code = VERDICT_MAP[item["verdict"]]
        out.append({"key": f"reg:{item['id']}", "kind": "research_log",
                    "scope": f"registry:{item['track']}", "status": status,
                    "failure_code": code, "verdict": item["verdict"],
                    "research_status": STATUS, "registry_ids_json": canonical([item["id"]]),
                    "cell_keys_json": "[]", "denominator": False,
                    "payload_json": canonical(item), "source": "docs/research/registry.jsonl",
                    "source_ref": f"id:{item['id']}"})
    return out


def registry_ids(tag):
    pattern, ids = re.compile(TOKENS[tag]), []
    for line in LEGACY.read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        text = " ".join(str(item.get(k, "")) for k in ("title", "phase", "scope", "method",
                                                       "headline_metric", "note", "doc_ref"))
        if pattern.search(text):
            ids.append(item["id"])
    return sorted(ids)


def run_rows(cells):
    k3 = load("k3_pilot_20261207.json")
    out = []
    for market in ("coin", "us"):
        block = k3["markets"][market]
        cand = block["candidate"]
        keys = [c["key"] for c in cells if c["scope"] == f"k3:{market}"]
        out.append({"key": f"run:k3_pilot:{market}", "kind": "pilot_run",
                    "scope": f"k3:{market}", "status": "UNVERIFIED", "failure_code": "",
                    "verdict": "", "research_status": STATUS,
                    "registry_ids_json": canonical(registry_ids("k3_pilot")),
                    "cell_keys_json": canonical(keys), "denominator": False,
                    "payload_json": canonical({
                        "cells": len(keys),
                        "cells_counted_in_denominator": block["cells_counted_in_denominator"],
                        "search_status": block["search"]["status"],
                        "candidate_params": cand["params"] if cand else None,
                        "candidate_base_excess":
                            cand["base"]["excess_vs_benchmark"] if cand else None}),
                    "source": "k3_pilot_20261207.json", "source_ref": f"markets.{market}"})
    x1 = load("x1_early_20261207.json")
    base = x1["results"]["K3|base"]
    out.append({"key": "run:x1_early", "kind": "fixed_check", "scope": "x1:early",
                "status": "UNVERIFIED", "failure_code": "", "verdict": "",
                "research_status": x1["status"],
                "registry_ids_json": canonical(registry_ids("x1_early")),
                "cell_keys_json": "[]", "denominator": False,
                "payload_json": canonical({
                    "usable_dates": x1["usable_dates"],
                    "K3_base_metrics": base["metrics"],
                    "K3_base_excess": base["excess_vs_benchmark"],
                    "K3_base_regime": base["regime_metrics"],
                    "nulls": {k: v["p"] for k, v in x1["nulls"].items() if "p" in v}}),
                "source": "x1_early_20261207.json", "source_ref": "results.K3|base"})
    x2 = load("x2_switch_20261207.json")
    out.append({"key": "run:x2_switch", "kind": "pilot_run", "scope": "x2:switch",
                "status": "UNVERIFIED", "failure_code": "", "verdict": "",
                "research_status": x2["status"],
                "registry_ids_json": canonical(registry_ids("x2_switch")),
                "cell_keys_json": canonical([c["key"] for c in cells
                                             if c["scope"] == "x2:switch"]),
                "denominator": False,
                "payload_json": canonical({
                    "summary": {k: x2["summary"][k] for k in
                                ("detector_cells", "detector_cells_positive_min_excess",
                                 "static_references_excess")},
                    "parity": x2["parity"], "ledger": x2["ledger"]}),
                "source": "x2_switch_20261207.json", "source_ref": "summary"})
    return out


def ingest(root=None):
    store = KnowledgeStore(root)
    k3, modules = {}, []
    for market in ("coin", "us"):
        k3[market], mods = k3_cell_rows(market)
        modules += mods
    cells = k3["coin"] + k3["us"] + x2_cell_rows()
    if any(c["status"] == "CONFIRMED" for c in cells):
        raise ValueError("no cell may be CONFIRMED in this ingest")
    written = {
        "cells": store.append("cells", cells),
        "experiments": store.append("experiments", legacy_rows() + run_rows(cells)),
        "modules": store.append("modules", modules),
    }
    return store, written


def space_totals():
    return {"k3:coin": K3_SPACES["coin"].total, "k3:us": K3_SPACES["us"].total,
            "x2:switch": load("x2_switch_20261207.json")["search"]["base_cells"]}


def progress_table(store):
    cells = list(store.latest("cells").values())
    totals = space_totals()
    table = []
    for scope in SCOPES:
        rows = [r for r in cells if r["scope"] == scope]
        newest = {}
        for row in rows:
            if row["space_member"] and row["coord"]:
                prior = newest.get(row["coord"])
                if prior is None or row["seq"] > prior["seq"]:
                    newest[row["coord"]] = row
        counts = Counter(r["status"] for r in newest.values())
        total = totals[scope]
        done = counts["SCREENED"] + counts["FAILED"] + counts["CONFIRMED"]
        insufficient, excluded, stale = (counts["DATA_INSUFFICIENT"], counts["EXCLUDED"],
                                         counts["STALE"])
        table.append({
            "scope": scope, "total": total, "done": done, "failed": counts["FAILED"],
            "candidate": counts["SCREENED"], "insufficient": insufficient,
            "excluded": excluded, "stale": stale,
            "unexplored": total - done - insufficient - excluded - stale,
            "progress_pct": round(100 * done / total, 2),
            "in_space_coords": len(newest), "denominator_cells": len(rows),
            "diagnostic_cells": sum(1 for r in rows if not r["space_member"]),
        })
    return table


def print_progress(store):
    table = progress_table(store)
    header = ["scope", "total", "done", "failed", "candidate", "insufficient", "excluded",
              "stale", "unexplored", "progress_pct", "in_space_coords", "denominator_cells",
              "diagnostic_cells"]
    print(" | ".join(header))
    for row in table:
        print(" | ".join(str(row[h]) for h in header))
    legacy = [r for r in store.latest("experiments").values() if r["scope"].startswith("registry:")]
    print("legacy registry rows:", len(legacy),
          dict(sorted(Counter(r["status"] for r in legacy).items())))
    print("denominator cells (ledger):", sum(row["denominator_cells"] for row in table))
    return table


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=None)
    args = parser.parse_args()
    store, written = ingest(args.store)
    print("written:", json.dumps(written, sort_keys=True))
    print_progress(store)
    print("verify:", json.dumps(store.verify(), sort_keys=True))
