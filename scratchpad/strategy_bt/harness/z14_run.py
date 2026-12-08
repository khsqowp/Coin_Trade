"""Audit and triage the pinned second K3 batch within TRAIN."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
import json
from math import isfinite
from pathlib import Path
import sys

import numpy as np

from ba5_common import SCOPE, atomic, data, encode
from ba6_effective_trials import ReturnSample
from rm2_funnel import TrialFamily, confirm, resolution, screen
from rm2_null import bootstrap_mean_null
from z7_backfill_z1 import load_input as load_z1
from z8_k3_worker import ARMS
from z10_backfill_z4 import load_input as load_z4
from z13_audit import (AWS, TOL, MergeStore, coordinate, delta, pinned, plan, scores,
                       verify, year_adjustment, zb)

R2 = ("aws_r2/res", "01904f0990910cc7e5837a1d96390c2d54262998626dc974f1888cf5e39a8c44",
      (30240, 6048))
REFERENCES = {"coin": {"BTC", "ALT_EW", "BTC_CASH_50_50"},
              "us": {"SPY", "ETF_EW", "60_40"}}
PREREG_SHA = "ff8f03666816ff5a24caf6280fad546a9a49a478e2812f4931cf0eba560168cc"


def relative(evidence, market):
    values = scores(evidence["benchmarks"])
    if (values.keys() != REFERENCES[market] or not all(map(isfinite, values.values()))
            or min(values.values()) != evidence["excess_vs_benchmark"]):
        raise ValueError("invalid benchmark evidence")
    return values


def by_coordinate(rows):
    result = {coordinate(json.loads(row["cell"])): row for row in rows}
    if len(result) != len(rows):
        raise ValueError("repeated cell coordinate")
    return result


def overlap(old, new, market):
    prior, current = by_coordinate(old), by_coordinate(new)
    if not prior.keys() <= current.keys():
        raise ValueError("r1 coordinate absent from r2")
    differences = []
    for coord, left in prior.items():
        right = current[coord]
        if any(left[key] != right[key] for key in ("cell_id", "v2", "data_hash", "versions")):
            raise ValueError("r1/r2 identity differs")
        a, b = [json.loads(row["evidence"]) for row in (left, right)]
        diff = delta(relative(a, market), relative(b, market))
        year = max(delta(a["year_metrics"][k]["excess_by_year"],
                         b["year_metrics"][k]["excess_by_year"]) for k in REFERENCES[market])
        if max(diff, year) > TOL:
            raise ValueError("r1/r2 benchmark or year score differs")
        differences.append((diff, year))
    return set(prior), dict(skipped=len(prior), max_cagr=max(x for x, _ in differences),
                            max_year_log=max(y for _, y in differences))


def reconcile(runs, novel, manifest):
    root = zb.trading_dir()
    docs = {r.grid.market: (load_z1(root, r.grid.market), load_z4(root, r.grid.market))
            for r in runs}
    store = MergeStore()
    with store.transaction():
        existing = store.latest("cells")
        before = zb.build_trial_ledger(store).summary()
        plans = {r.grid.market: plan(r, novel[r.grid.market], manifest, existing,
                                    docs[r.grid.market]) for r in runs}
        updates = []
        markets = {}
        for market, (fresh, upgrades, aliases, skipped, divergent) in plans.items():
            if aliases or divergent:
                raise ValueError(f"unresolved historical reconciliation in {market}")
            updates.extend({**row, "scope": f"z14:{market}"} for row in fresh)
            updates.extend(upgrades)
            markets[market] = dict(new=len(fresh), upgraded=len(upgrades), skipped=skipped)
        written = store.append("cells", updates)
        ledger = zb.build_trial_ledger(store)
        after = ledger.summary()
        field = "cells_counted_in_denominator"
        if written != len(updates) or after[field] - before[field] != sum(
                result["new"] for result in markets.values()):
            raise RuntimeError("shared denominator mismatch")
        snapshot = zb.write_trial_ledger_snapshot(store, ledger, {"enriched_by": "z14_run"})
    return dict(before=before, after=after, written=written, markets=markets, snapshot=snapshot)


def arms_by_setting(run, rows):
    groups = defaultdict(dict)
    for coord, row in by_coordinate(rows).items():
        evidence = json.loads(row["evidence"])
        groups[coord[:4]][coord[4:]] = dict(
            scores=relative(evidence, run.grid.market), evidence=evidence, row=row)
    for arms in groups.values():
        if arms.keys() != set(ARMS):
            raise ValueError("incomplete setting")
    return groups


def retained(key, effects, offsets):
    lookback, threshold, top_k, modules = key
    center = effects[key]
    return sum(effects.get((lookback + dx, threshold + dy, top_k, modules), -np.inf)
               >= center / 2 for dx, dy in offsets)


def reason(margins, neighbors):
    codes = ("NO_EDGE", "COST_FRAGILE", "DELAY_FRAGILE", "YEAR_DEPENDENT", "SPLIT_FAIL")
    for code, margin in zip(codes, margins, strict=True):
        if margin <= 0:
            return "PRUNED_" + code
    return "KEEP" if neighbors >= 6 else "PRUNED_ISOLATED"


def classify(run, rows):
    grouped = arms_by_setting(run, rows)
    adjust = year_adjustment(run)
    effects = {key: min(arms[ARMS[0]]["scores"].values()) for key, arms in grouped.items()}
    axes = dict(run.grid.space.axes)
    steps = [axes[name].step for name in ("lookback", "threshold")]
    offsets = [p for p in product(*[(-s, 0, s) for s in steps]) if p != (0, 0)]
    records, signatures = {}, {}
    for key, arms in grouped.items():
        items = [arms[arm] for arm in ARMS]
        excluded = [adjust(item["evidence"]) for item in items[:3]]
        values = [min(item["scores"].values()) for item in items]
        margins = [*values[:3], min(v for arm in excluded for v in arm.values()), min(values[3:])]
        neighbors = retained(key, effects, offsets)
        base = items[0]["row"]
        records[key] = dict(status=reason(margins, neighbors), key=key, margins=margins,
                            neighbors=neighbors, scores=items[0]["scores"],
                            year_excluded=excluded, base_id=base["cell_id"],
                            ids=[item["row"]["cell_id"] for item in items], ordinal=base["ordinal"])
        signatures[key] = encode([*[a["scores"] for a in items], *excluded])
    deduplicate(records, signatures)
    return records


def deduplicate(records, signatures):
    representatives = {}
    for key in sorted(records, key=lambda k: (abs(k[1]), k[1], k)):
        record = records[key]
        if record["status"] != "KEEP":
            continue
        family = (key[0], key[2], key[3], signatures[key])
        previous = representatives.setdefault(family, record["base_id"])
        if previous != record["base_id"]:
            record.update(status="PRUNED_DUPLICATE", representative=previous)


def paired_tape(nav, benchmark, market, name):
    common = nav.rename("strategy").to_frame().join(benchmark.rename("ref"), how="inner")
    values = np.diff(np.log(common.strategy.to_numpy())) - np.diff(np.log(common.ref.to_numpy()))
    days = [str(d.date()) for d in common.index[1:]]
    return dict(daily_returns=values, market=market, start=days[0], end=days[-1],
                return_calendar_id=sha256(encode([name, days])).hexdigest())


def restore(run, record):
    cell = run.grid.cell(record["ordinal"])
    if run.expected(record["ordinal"])["cell_id"] != record["base_id"]:
        raise ValueError("unexpected replay ID")
    nav, _, result = run.evaluate.run(cell)
    replay = relative(run.evaluate.score(nav, result), run.grid.market)
    difference = delta(replay, record["scores"])
    if difference > TOL:
        raise ValueError("replayed benchmark score differs")
    primary = run.evaluate.primary
    binding = min(replay, key=lambda k: (record["scores"][k], k))
    tracks = {name: paired_tape(nav, run.evaluate.benchmarks[name], run.grid.market, name)
              for name in {primary, binding}}
    return tracks[primary], tracks[binding], binding, difference


def statistical(runs, records, n):
    keeps = {item["base_id"]: (run, item) for run in runs
             for item in records[run.grid.market].values() if item["status"] == "KEEP"}
    calibration, test, bindings, differences = {}, {}, {}, []
    for cid, (run, record) in sorted(keeps.items()):
        a, b, name, difference = restore(run, record)
        calibration[cid], test[cid], bindings[cid] = a, b, name
        differences.append(difference)
    # Use every available KEEP tape for representatives; use BA6's default
    # bounded sample separately for the denominator estimate in confirm().
    sampled = ReturnSample(capacity=max(1, min(len(keeps), 1024)))
    for cid, tape in calibration.items():
        sampled.add(cid, tape)
    clusters = sampled.estimate(n)
    if clusters["sampled_tapes"] != len(keeps):
        raise ValueError("KEEP clustering lacks some usable tapes")
    effects = {cid: info["margins"][0] for cid, (_, info) in keeps.items()}
    reps = [min(group, key=lambda cid: (-effects[cid], cid))
            for group in clusters["sample_clusters"]]
    if not reps:
        return dict(keeps=0, clusters=0, effective_trials=n, scores={})
    roster = screen({cid: effects[cid] for cid in reps}, dict.fromkeys(reps, 1.0),
                    limit=20, minimum=np.nextafter(0.0, 1.0))
    return run_nulls(roster, n, calibration, test, bindings, clusters, max(differences))


def run_nulls(roster, n, calibration, test, bindings, clusters, max_diff):
    paths = resolution(n, n)["full_paths"]
    pairs = {}
    for cid in roster:
        pairs[cid] = tuple(bootstrap_mean_null(
            test[cid]["daily_returns"], paths=paths, method=method,
            seed=int(sha256(encode([cid, method])).hexdigest()[:16], 16))
            for method in ("stationary", "fixed"))
        print("null", cid[:12], *(result.exceedances for result in pairs[cid]), flush=True)
    result = confirm(TrialFamily(roster, n, True), pairs, calibration,
                     {cid: test[cid] for cid in roster})
    for cid, score in result["scores"].items():
        score.update(reference=bindings[cid], tails=[vars(v) for v in pairs[cid]])
    return dict(result, keeps=len(calibration), clusters=len(clusters["sample_clusters"]),
                cluster_ids=clusters["sample_clusters"], max_replay_delta=max_diff)


def main():
    if sha256(Path(__file__).with_name("z14_prereg.md").read_bytes()).hexdigest() != PREREG_SHA:
        raise ValueError("preregistration changed")
    root = data(zb.trading_dir() / "cache/z12_20261208")
    old_input = data(root / "measurement_job_v3")
    new_input = data(root / "job_r2")
    a = pinned(old_input / "batch.json", "b30a22bdb6bea9b2b0a4426fce83a76fe5e178563b2e6edaafde58400fb8cfef")
    b = pinned(new_input / "batch.json", "c1d258de95f04921be96c2752c792c3a4ade00cf8d5f31cb93f41c6c5c09ecab")
    _, _, old = verify(root, old_input, a, AWS)
    manifest, runs, new = verify(root, new_input, b, R2)
    log = pinned(root / R2[0] / "run.log", "466f899183827cc2aecb77df6c1c4d9740ca88693aad01b3505e9c635ee35882")
    if any(manifest[k] != value for k, value in log.items()):
        raise ValueError("r2 log disagrees with manifest")
    novel, parity, records = {}, {}, {}
    for run in runs:
        market = run.grid.market
        shared, parity[market] = overlap(old[market], new[market], market)
        novel[market] = [row for key, row in by_coordinate(new[market]).items() if key not in shared]
        records[market] = classify(run, new[market])
    print("parity", parity, "states", {m: Counter(r["status"] for r in rs.values())
                                       for m, rs in records.items()}, flush=True)
    output = data(zb.trading_dir() / "cache/z14_20261208.json")
    result = dict(scope=SCOPE, g_pass=0, prereg=PREREG_SHA, parity=parity,
                  parts=len(manifest["parts"]), records={m: list(r.values()) for m, r in records.items()})
    if sys.argv[1:] == ["--merge"]:
        result["merge"] = reconcile(runs, novel, manifest)
        atomic(output, encode(result))
        result["replay"] = reconcile(runs, novel, manifest)
        if (result["replay"]["written"] or result["merge"]["after"] != result["replay"]["after"]
                or result["merge"]["snapshot"]["sha256"] != result["replay"]["snapshot"]["sha256"]):
            raise RuntimeError("merge replay changed denominator or snapshot")
        atomic(output, encode(result))
        n = result["merge"]["after"]["cells_counted_in_denominator"]
        result["statistics"] = statistical(runs, records, n)
        atomic(output, encode(result))
    elif sys.argv[1:]:
        raise ValueError("expected --merge or no arguments")


if __name__ == "__main__":
    main()
