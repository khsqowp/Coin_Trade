"""Audit the pinned Z12 TRAIN results locally. No market evaluation or cloud I/O."""
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict
from functools import lru_cache
from itertools import product
import json
from math import expm1, fsum, isclose, log1p
import os

from ba5_common import MAX_PART, SCOPE, atomic, data, digest, encode
from ba6_surface import Surface
from rm1_benchmark import ANNUAL
from z7_backfill_z1 import EXCLUDED_YEAR, HISTORICAL, index_source, load_input as load_z1
from z10_backfill_z4 import load_input as load_z4, zb
from z8_collect_merge import row_for
from y2_store import KnowledgeStore
from z12_standalone_run import Deadline, admitted, prepare, read, receipt

AWS = ("aws_r1/res", "cf0c444fa28143e857a50e01013c9aa03d509a5abd59f7c8b13519d483168668",
       (19600, 4312))
LOCAL = ("local_archive_results", "666b99a2f78ffb7d603863d51200b94135ed43304372df1b54946b2673d9ec6b",
         (200, 40))
ARMS = {"base": (1, 1), "cost": (2, 1), "delay": (1, 2)}
TOL = 1e-12


def pinned(path, sha):
    blob = read(path, 8 * 1024**2)
    if digest(blob) != sha:
        raise ValueError(f"unexpected {path.name} SHA-256")
    return json.loads(blob)


def verified_part(root, run, group, saved):
    name = run.part(group)
    part = read(root / name, MAX_PART)
    sidecar = json.loads(read(root / name.replace(".parquet", ".receipt.json"), 8192))
    if sidecar != saved or digest(part) != saved["sha256"]:
        raise ValueError(f"manifest, SHA-256 or receipt mismatch: {name}")
    if any(not 0 <= saved[key] < float("inf") for key in ("cpu_seconds", "wall_seconds")):
        raise ValueError("invalid receipt timing")
    if saved != receipt(run, group, part, saved["cpu_seconds"], saved["wall_seconds"]):
        raise ValueError(f"receipt row mismatch: {name}")
    if saved["failed_ids"]:
        raise ValueError(f"unexpected failed rows: {name}")
    return run.decode(part, group)


def verify(root, input_dir, spec, expected):
    subdir, sha, counts = expected
    root = data(root / subdir)
    manifest = pinned(root / "manifest.json", sha)
    if expected == AWS:
        log = pinned(root / "run.log",
                     "8e95892a8015f6e92af2f2db45e287e89b49351e443cf0ffb71e198a5291a83f")
        if any(manifest[k] != value for k, value in log.items()):
            raise ValueError("AWS log and manifest disagree")
    bound_spec = {**spec, "grids": [
        dict(g, count=n) for g, n in zip(spec["grids"], counts, strict=True)]}
    runs = prepare(input_dir, bound_spec, Deadline(600))
    binding = {"spec": {"grids": bound_spec["grids"]}, "batches": [r.batch for r in runs]}
    if json.loads(read(root / "z12_binding.json", 65536)) != binding:
        raise ValueError("unexpected binding")
    for run in runs:
        run.expected = lru_cache(maxsize=run.grid.total)(run.expected)
    _, ids = admitted(runs)
    names = {r.part(g) for r in runs for g in range(r.grid.groups)}
    files = names | {name.replace(".parquet", ".receipt.json") for name in names}
    if (set(manifest["parts"]) != names
            or {p.name for p in root.glob("z8_*")} != files
            or manifest["declared_cell_ids"] != list(ids)
            or (manifest["scope"], manifest["state"], manifest["g_pass"],
                manifest["evaluated_cells"], manifest["failed_cells"])
            != (SCOPE, "complete", 0, sum(counts), 0)):
        raise ValueError("invalid completed manifest")
    cpu = fsum(v["cpu_seconds"] for v in manifest["parts"].values())
    ledger = manifest["ledger"]
    if (ledger["cells_counted_in_denominator"] != sum(counts)
            or ledger["cost_micros"] != 0 or not isclose(cpu, ledger["cpu_seconds"], abs_tol=TOL)):
        raise ValueError("invalid batch ledger")
    rows = {r.grid.market: [
        row for g in range(r.grid.groups)
        for row in verified_part(root, r, g, manifest["parts"][r.part(g)])] for r in runs}
    return manifest, runs, rows


def coordinate(cell):
    return (cell["lookback"], cell["threshold"], cell.get("top_k", 3),
            tuple(sorted(cell["modules"])), cell.get("sample") or "full",
            cell.get("cost", 1), cell.get("delay", 1))


def scores(benchmarks):
    return {name: score["excess_cagr"] for name, score in benchmarks.items()}


def delta(left, right):
    if left.keys() != right.keys() or not left:
        raise ValueError("score fields differ")
    return max(abs(left[k] - right[k]) for k in left)


def compare(rows, saved, adjust=None):
    by_id = {item["v21"]: item for item in saved}
    by_coord = {coordinate(item["cell"]): item for item in saved}
    audit = Counter()
    maximum = 0.
    year_max = 0.
    for row in rows:
        by_identity = by_id.get(row["cell_id"])
        prior = by_identity or by_coord.get(coordinate(json.loads(row["cell"])))
        if prior is None:
            continue
        audit["id" if by_identity else "coordinate"] += 1
        if prior["excess_vs_benchmark"] is None:
            audit["unscored"] += 1
            continue
        current = json.loads(row["evidence"])
        diff = max(delta(scores(current["benchmarks"]), scores(prior["benchmarks"])),
                   abs(current["excess_vs_benchmark"] - prior["excess_vs_benchmark"]))
        audit["different"] += diff > TOL
        if adjust is not None and prior.get("benchmarks_excluding_year"):
            year_diff = delta(adjust(current), scores(prior["benchmarks_excluding_year"]))
            audit["year_compared"] += 1
            audit["year_different"] += year_diff > TOL
            year_max = max(year_max, year_diff)
        maximum = max(maximum, diff)
    compared = audit["id"] + audit["coordinate"] - audit["unscored"]
    return {**audit, "compared": compared, "max_abs": maximum if compared else None,
            "year_max_abs": year_max if audit["year_compared"] else None}


def year_adjustment(run):
    market = run.grid.market
    year = EXCLUDED_YEAR[market]

    @lru_cache(maxsize=None)
    def window(name, first, last):
        nav = run.evaluate.benchmarks[name].loc[first:last]
        if len(nav) < 3:
            raise ValueError("invalid paired window")
        daily = nav.pct_change().iloc[1:]
        kept = daily[daily.index.year != year]
        return len(daily), len(kept), fsum(log1p(r) for r in kept)

    def adjust(evidence):
        result = {}
        for name, ref in evidence["benchmarks"].items():
            days, kept, bench = window(name, *ref["dates"])
            if days != ref["days"] or not kept:
                raise ValueError("invalid year-deletion window")
            yearly = evidence["year_metrics"][name]["excess_by_year"]
            if str(year) not in yearly:
                raise ValueError("excluded year missing from full sample")
            excess = fsum(v for y, v in yearly.items() if int(y) != year)
            annual = ANNUAL[market] / kept
            result[name] = expm1((bench + excess) * annual) - expm1(bench * annual)
        return result

    return adjust


def summarize(run, rows):
    adjust = year_adjustment(run)
    surfaces = {name: {} for name in ARMS}
    by_arm = {arm: name for name, arm in ARMS.items()}
    counts = {name: Counter() for name in ARMS}
    for row in rows:
        key = coordinate(json.loads(row["cell"]))
        if key[4] != "full":
            continue
        name = by_arm[key[5:]]
        ev = json.loads(row["evidence"])
        base, dropped = scores(ev["benchmarks"]), adjust(ev)
        surfaces[name][key[:4]] = (min(base.values()), min(dropped.values()), base, dropped)
        counts[name].update(total=1, beat_all=min(base.values()) > 0,
                            excluded=min(dropped.values()) > 0,
                            both=min(*base.values(), *dropped.values()) > 0)

    base = surfaces["base"]
    joint = sum(all(min(arm[k][:2]) > 0 for arm in surfaces.values()) for k in base)
    grid = Surface({key: tuple(axis.values()) for key, axis in run.grid.space.axes
                    if key in ("lookback", "threshold")})
    cohorts = {}
    for (lb, th, top_k, modules), value in base.items():
        cohorts.setdefault((top_k, modules), {})[grid.coordinate(
            {"lookback": lb, "threshold": th})] = value[0]
    plateaus = {key: grid.plateau(grid.coordinate({"lookback": key[0], "threshold": key[1]}),
                                  cohorts[key[2:]]) for key in base}
    top = sorted(base, key=lambda key: (-base[key][0], key))[:5]
    return dict(counts=counts, joint=joint, plateaus=sum(p["pass"] for p in plateaus.values()),
                top=[dict(key=k, base=base[k], cost=surfaces["cost"][k][:2],
                          delay=surfaces["delay"][k][:2], plateau=plateaus[k],
                          sensitivity=sensitivity(grid, k, cohorts[k[2:]], base[k][0]))
                     for k in top])


def sensitivity(grid, key, scores_at, center):
    """Describe measured edge neighbors too. Plateau eligibility stays interior-only."""
    coord = grid.coordinate({"lookback": key[0], "threshold": key[1]})
    windows = [range(max(0, i - 1), min(len(values), i + 2))
               for i, values in zip(coord, grid.axes.values(), strict=True)]
    neighbors = [scores_at[other] for other in product(*windows)
                 if other != coord and other in scores_at]
    return dict(observed=len(neighbors), retained=sum(x > 0 and x >= center / 2
                                                     for x in neighbors))


class MergeStore(KnowledgeStore):
    """Keep coordinate reconciliation and snapshot publication under the writer lock."""

    @contextmanager
    def transaction(self):
        with super()._locked():
            self.in_transaction = True
            try:
                yield
            finally:
                self.in_transaction = False

    @contextmanager
    def _locked(self):
        if not getattr(self, "in_transaction", False):
            raise RuntimeError("Z13 writer lock required")
        yield


def prior_index(existing, docs, run):
    market = run.grid.market
    hashes = {zb.digest_of(doc["provenance"]) for _, doc in docs}
    hashes.add(run.fingerprints["full"])
    matched = {}
    for row in existing.values():
        if (row["market"] != market or row["scope"].split(":")[0] not in {"z7", "z10", "y3", "k3"}
                or row["data_hash"] not in hashes or row["research_status"] != SCOPE
                or not row["denominator"] or row["excess"] is None
                or json.loads(row["versions_json"])["cost"] != asdict(run.versions.cost)):
            continue
        coord = coordinate(json.loads(row["cell_json"])["cell"])
        if coord[4] == "full":
            matched.setdefault(coord, []).append(row)
    return matched


def plan(run, rows, manifest, existing, docs):
    prior = prior_index(existing, docs, run)
    bridge = {coordinate(row["cell"]): row for row in index_source(docs[0][1]).values()} if docs else {}
    fresh, upgrades, aliases, skipped, divergent = [], [], [], Counter(), Counter()
    for row in rows:
        part = run.part(row["ordinal"] // run.grid.group_size)
        item = row_for(row, run.batch, part)
        current = json.loads(item["metrics_json"])
        coord = coordinate(json.loads(row["cell"]))
        exact = existing.get(item["key"])
        if exact:
            if (exact["data_hash"] != item["data_hash"]
                    or exact["v2"] != item["v2"] or exact["market"] != item["market"]):
                raise ValueError("incompatible existing v2.1 ID")
        equivalents = set()
        legacy_alias = False
        current_scores = scores(current["benchmarks"])
        for candidate in prior.get(coord, ()):
            benchmarks = scores(json.loads(candidate["benchmarks_json"]))
            score_agrees = abs(item["excess"] - candidate["excess"]) <= TOL
            legacy = (score_agrees and not benchmarks and coord in bridge
                      and candidate["scope"] == f"k3:{run.grid.market}"
                      and candidate["source"] == HISTORICAL[run.grid.market][0]
                      and delta(scores(bridge[coord]["benchmarks"]), current_scores) <= TOL)
            if legacy or (score_agrees and benchmarks.keys() == current_scores.keys()
                          and delta(benchmarks, current_scores) <= TOL):
                equivalents.add(candidate["scope"])
                legacy_alias |= legacy
            else:
                divergent[candidate["scope"]] += 1
        if exact and exact["status"] != "UNTESTED":
            if exact["excess"] is None or abs(exact["excess"] - item["excess"]) > TOL:
                raise ValueError("divergent existing result for v2.1 ID")
            if legacy_alias and exact["scope"] == f"z13:{run.grid.market}":
                if exact["denominator"]:
                    aliases.append({**{k: v for k, v in exact.items() if k not in {"seq", "digest"}},
                                    "denominator": False, "identity_kind": "v2_alias"})
                elif exact["identity_kind"] != "v2_alias":
                    raise ValueError("incompatible v2.1 alias record")
                skipped["historical_k3_alias"] += 1
            elif exact["denominator"]:
                skipped["id:" + exact["scope"]] += 1
            else:
                raise ValueError("existing v2.1 ID lacks a verified denominator entry")
            continue
        if equivalents and exact is None:
            skipped["+".join(sorted(equivalents))] += 1
            continue
        timing = manifest["parts"][part]
        # Shared TrialLedger reader expects the historical CPU field name.
        current["y3_cpu_seconds"] = timing["cpu_seconds"] / timing["cells"]
        item.update(scope="z13:" + run.grid.market, metrics_json=encode(current).decode())
        if exact:
            upgrades.append({**{k: v for k, v in exact.items() if k not in {"seq", "digest"}},
                             **item, "scope": exact["scope"]})
        else:
            fresh.append(item)
    return fresh, upgrades, aliases, dict(skipped), dict(divergent)


def reconcile(runs, rows, manifest, docs):
    store = MergeStore()
    with store.transaction():
        existing = store.latest("cells")
        before = zb.build_trial_ledger(store).summary()
        plans = {r.grid.market: plan(r, rows[r.grid.market], manifest, existing,
                                     docs[r.grid.market]) for r in runs}
        fresh = [row for selected, _, _, _, _ in plans.values() for row in selected]
        upgrades = [row for _, selected, _, _, _ in plans.values() for row in selected]
        aliases = [row for _, _, selected, _, _ in plans.values() for row in selected]
        changed = {row["key"] for row in upgrades + aliases}
        written = store.append("cells", fresh + upgrades + aliases)
        current = store.latest("cells")
        ledger = zb.build_trial_ledger(store)
        after = ledger.summary()
        expected_n = before["cells_counted_in_denominator"] + len(fresh) - len(aliases)
        if (written != len(fresh) + len(upgrades) + len(aliases)
                or len(current) != len(existing) + len(fresh)
                or any(current[k] != row for k, row in existing.items() if k not in changed)
                or after["cells_counted_in_denominator"] != expected_n):
            raise RuntimeError("TrialLedger reconciliation failed")
        snap = zb.write_trial_ledger_snapshot(store, ledger, {"enriched_by": "z13_audit"})
    return dict(before=before, after=after, written=written, new=len(fresh),
                upgraded=len(upgrades), aliases=len(aliases), snapshot=snap,
                markets={m: dict(new=len(f), upgraded=len(u), aliases=len(a), skipped=s, divergent=d)
                         for m, (f, u, a, s, d) in plans.items()})


def main():
    root = data(zb.trading_dir() / "cache/z12_20261208")
    inputs = data(root / "measurement_job_v3")
    spec = pinned(inputs / "batch.json",
                  "b30a22bdb6bea9b2b0a4426fce83a76fe5e178563b2e6edaafde58400fb8cfef")
    manifest, runs, rows = verify(root, inputs, spec, AWS)
    local, _, local_rows = verify(root, inputs, spec, LOCAL)
    docs, parity, findings = {}, {}, {}
    for run in runs:
        m = run.grid.market
        docs[m] = (load_z1(zb.trading_dir(), m), load_z4(zb.trading_dir(), m))
        old = {name: compare(rows[m], doc["cells"], year_adjustment(run))
               for name, (_, doc) in zip(("z1", "z4"), docs[m], strict=True)}
        samples = []
        for row in local_rows[m]:
            evidence = json.loads(row["evidence"])
            samples.append(dict(v21=row["cell_id"], cell=json.loads(row["cell"]), **evidence))
        old["z12"] = compare(rows[m], samples)
        if old["z12"]["id"] != len(samples):
            raise ValueError("missing Z12 parity rows")
        parity[m] = old
        findings[m] = summarize(run, rows[m])
    result = {"parity": parity, "findings": findings, "scope": SCOPE, "g_pass": 0,
              "timing": {"aws": timing(manifest), "local": timing(local)}}
    output = data(zb.trading_dir() / "cache/z13_audit_20261208.json")
    atomic(output, encode(result))
    if any(a.get("different", 0) or a.get("year_different", 0) for p in parity.values() for a in p.values()):
        raise RuntimeError("score divergence requires investigation before reconciliation")
    if os.environ.get("Z13_MERGE") == "1":
        result["merge"] = reconcile(runs, rows, manifest, docs)
        result["replay"] = reconcile(runs, rows, manifest, docs)
        if (result["replay"]["written"] or result["replay"]["after"] != result["merge"]["after"]
                or result["replay"]["snapshot"]["sha256"] != result["merge"]["snapshot"]["sha256"]):
            raise RuntimeError("reconciliation was not idempotent")
        atomic(output, encode(result))
    print(json.dumps(result, indent=2))


def timing(manifest):
    groups = {market: [part for name, part in manifest["parts"].items()
                       if name.startswith(f"z8_{market}_")] for market in ("coin", "us")}
    return dict(wall=manifest["wall_seconds"], **{
        market: dict(parts=len(parts), cells=sum(p["cells"] for p in parts),
                     cpu=fsum(p["cpu_seconds"] for p in parts),
                     part_wall_sum=fsum(p["wall_seconds"] for p in parts),
                     bytes=sum(p["bytes"] for p in parts))
        for market, parts in groups.items()})


if __name__ == "__main__":
    main()
