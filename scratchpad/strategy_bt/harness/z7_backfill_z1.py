"""Register existing Z1 TRAIN results in ky_store and rebuild its RM0 ledger."""
from collections import Counter
import fcntl
from hashlib import sha256
import json
import math

import z2_backfill_y3 as zb
import z2_enrich_ingest as ze
import z2_ledger_report as zr
from rm3_registry import Identity
from y2_ingest import versions_of
from y2_store import KnowledgeStore, canonical
from z1_run import EXCLUDED_YEAR, HISTORICAL, SCENARIOS

INPUTS = {
    "coin": ("2023-11-06", "039a434d5951badbcc6fed282db863999e1185c30455fcbc1970dfad460b808d"),
    "us": ("2018-10-26", "13b1de5f15ec7f802ea463b3edb72465d3f685a094c672e174f599976937a83d"),
}
RESEARCH_STATUS = "TRAIN_ONLY_NOT_G"
SCOPE = "z7:z1"


class InsertOnlyStore(KnowledgeStore):
    def is_duplicate(self, prior_digest, digest):
        # The store supplies prior_digest while holding its writer lock.
        return prior_digest is not None


def load_input(td, market):
    cutoff, digest = INPUTS[market]
    filename = f"z1_{market}_20261208.json"
    path = zb.require_within_trading_data(td / filename)
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"{filename}: unverified input")
    doc = json.loads(raw)
    if (doc["status"] != RESEARCH_STATUS or doc["market"] != market
            or doc["provenance"]["train_cutoff"] != cutoff
            or doc["excluded_year"] != EXCLUDED_YEAR[market]
            or len(doc["cells"]) != doc["cells_counted_in_denominator"]
            or len(doc["cells"]) != 300):
        raise ValueError(f"{filename}: invalid TRAIN manifest")
    return filename, doc


def coordinate(cell):
    return (cell["lookback"], cell["threshold"], tuple(sorted(cell["modules"])),
            cell.get("cost", 1), cell.get("delay", 1), cell.get("sample"))


def index_source(doc):
    versions = versions_of(doc["versions"])
    seen = set()
    indexed = {}
    for item in doc["cells"]:
        key = item["v21"]
        coord = coordinate(item["cell"])
        if Identity(item["v2"], versions).v21 != key:
            raise ValueError("Z1 v2.1 identity mismatch")
        if key in seen or coord in indexed:
            raise ValueError("duplicate v2.1 ID or coordinate inside Z1 artifact")
        if (item["state"] not in {"SCREENED", "FAILED", "DATA_INSUFFICIENT"}
                or coord[3:5] != SCENARIOS[item["scenario"]] or coord[-1] is not None):
            raise ValueError("invalid Z1 TRAIN state or scenario")
        indexed[coord] = item
        seen.add(key)
    return indexed


def matching_score(left, right):
    return (left is not None and right is not None
            and math.isclose(left, right, abs_tol=1e-12, rel_tol=0))


def prior_trials(existing, market, doc):
    """Index scored K3/Y3 trials on the same input and fee model."""
    data_hash = zb.digest_of(doc["provenance"])
    matches = {}
    for row in existing.values():
        if (row["scope"] not in {f"k3:{market}", f"y3:{market}"}
                or row["market"] != market or not row["denominator"]
                or row["research_status"] != RESEARCH_STATUS
                or row["data_hash"] != data_hash or row["excess"] is None
                or json.loads(row["versions_json"])["cost"] != doc["versions"]["cost"]):
            continue
        cell = json.loads(row["cell_json"])["cell"]
        matches.setdefault(coordinate(cell), []).append(row)
    return matches


def equivalent(item, prior, market):
    if not matching_score(item["excess_vs_benchmark"], prior["excess"]):
        return False
    if prior["source"] == HISTORICAL[market][0] and prior["scope"] == f"k3:{market}":
        # Z1 pins the historical result and records its exact-coordinate parity.
        return True
    recorded = json.loads(prior["benchmarks_json"])
    current = item.get("benchmarks", {})
    return bool(recorded) and recorded.keys() == current.keys() and all(
        matching_score(bench["excess_cagr"], current[name]["excess_cagr"])
        for name, bench in recorded.items()
    )


def dropped_year(item, year):
    return {name: {str(year): row["excess_cagr"]}
            for name, row in item.get("benchmarks_excluding_year", {}).items()}


def to_row(item, indexed, filename, index, doc):
    market = doc["market"]
    cell = item["cell"]
    lookback, threshold, modules, cost, delay, _ = coordinate(cell)
    year = doc["excluded_year"]
    base = cost == delay == 1
    c2 = indexed.get((lookback, threshold, modules, 2, 1, None), {}) if base else {}
    d2 = indexed.get((lookback, threshold, modules, 1, 2, None), {}) if base else {}
    regime = ze.extract_regime_for_market(item.get("regime_metrics"), market)
    if not regime["regimes"]:
        regime = ze.normalize_regime_block(
            {name: {"status": "NOT_EVALUATED"} for name in ze.REGIME_LABELS_KO}, regime["primary"])
    diag = ze.diagnose_cell(
        item["excess_vs_benchmark"], market, error=item["error"], regime_norm=regime,
        year_metrics=item.get("year_metrics"), drop_year=dropped_year(item, year),
        cost2_excess=c2.get("excess_vs_benchmark"), delay_excess=d2.get("excess_vs_benchmark"),
        delay_drop_year=dropped_year(d2, year), scenario={"cost": cost, "delay": delay},
    )
    codes = list(dict.fromkeys([*item["failure_codes"], *diag["rm0_codes"]]))
    metrics = {
        **item.get("metrics", {}), "z1_state": item["state"],
        "rm0_failure_codes": codes, "failure_reasons": diag["failure_reasons"],
        "lifecycle_path": diag["lifecycle_path"], "excluded_year": year,
        "excess_excluding_year": item.get("excess_excluding_year"),
        "benchmarks_excluding_year": item.get("benchmarks_excluding_year", {}),
    }
    coord = {"lookback": lookback, "threshold": threshold,
             **{name: name in modules for name in doc["axes"] if name not in ("lookback", "threshold")}}
    return {
        "key": item["v21"], "v2": item["v2"], "versions_json": canonical(doc["versions"]),
        "module_versions_json": canonical({m: doc["versions"]["kernel"]["version"] for m in modules}),
        "data_hash": zb.digest_of(doc["provenance"]),
        "cell_json": canonical({"cell": cell, "modules": modules}),
        "scenario_json": canonical({"cost": cost, "delay": delay, "sample": None}),
        "scope": SCOPE, "market": market, "status": diag["validation_status"],
        "validation_status": diag["validation_status"], "failure_code": ",".join(codes),
        "research_status": RESEARCH_STATUS, "denominator": True, "space_member": base,
        "coord": canonical(coord) if base else "", "identity_kind": "v2_recorded",
        "excess": item["excess_vs_benchmark"],
        "excess_json": canonical({"primary": item["excess_vs_benchmark"], "error": item["error"],
                                  "error_detail": item.get("error_detail")}),
        "regime_json": canonical(regime), "metrics_json": canonical(metrics),
        "benchmarks_json": canonical(item.get("benchmarks", {})),
        "source": filename, "source_ref": f"cells[{index}]", "stale_reason": "",
    }


def plan_market(existing, filename, doc):
    market = doc["market"]
    indexed = index_source(doc)
    prior = prior_trials(existing, market, doc)
    counts = Counter()
    fresh = []
    for index, item in enumerate(doc["cells"]):
        key = item["v21"]
        coord = coordinate(item["cell"])
        if key in existing:
            counts["existing_v21"] += 1
            continue
        scopes = sorted({row["scope"].split(":")[0] for row in prior.get(coord, [])
                         if equivalent(item, row, market)})
        if scopes:
            counts["+".join(scopes)] += 1
            continue
        fresh.append(to_row(item, indexed, filename, index, doc))
    return fresh, dict(sorted(counts.items()))


def report_counts(root):
    report = zr.summarize_store(root)
    if report["confirmed_cells"] or report["trial_ledger"]["cost_micros"]:
        raise ValueError("TRAIN ledger must have zero confirmations and zero cost")
    return {k: v for k, v in report.items() if k != "modules"}


def backfill(store_root=None):
    td = zb.trading_dir()
    docs = [load_input(td, market) for market in INPUTS]
    store = InsertOnlyStore(store_root)
    lock = zb.require_within_trading_data(store.root / ".z7_backfill.lock")
    with lock.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        before = report_counts(store.root)
        existing = store.latest("cells")
        planned = [plan_market(existing, filename, doc) for filename, doc in docs]
        fresh = [row for rows, _ in planned for row in rows]
        written = store.append("cells", fresh)
        ledger = zb.build_trial_ledger(store)
        snapshot = zb.write_trial_ledger_snapshot(store, ledger, {"enriched_by": "z7_backfill_z1"})
        after = report_counts(store.root)
        if (after["denominator_cells"] != before["denominator_cells"] + written
                or snapshot["summary"] != after["trial_ledger"]):
            raise RuntimeError("ky_store/TrialLedger reconciliation failed; retry the backfill")
        return {"before": before, "after": after, "written": written, "snapshot": snapshot,
                "by_market": {doc["market"]: {"planned": len(rows), "skipped": skips}
                              for (_, doc), (rows, skips) in zip(docs, planned, strict=True)}}


if __name__ == "__main__":
    print(json.dumps(backfill(), indent=2, ensure_ascii=False, sort_keys=True))
