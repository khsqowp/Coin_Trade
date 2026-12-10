"""Rank TRAIN regions and exclude the entire declared r3/r4 coordinate sets."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json
from statistics import fmean

from ba5_common import atomic, data, encode
from z12_standalone_run import declaration as r3_grid
from z16_run import declaration as r4_grid
from z17_audit import key, root, spec
from z17_plan import pack_points
from z17_run import declaration

ATR_ALIAS = ("k2_momentum", 1, False, "atr", False, False, 0)
RATES = {"precision": .579, "expansion": .614, "us": 1.411}
TARGET = 7 * (420000 // 7)


def economic(point):
    look, tick, top, combo = point
    if combo and combo[0] == "k2_momentum":
        look = look or 20
        if combo == ATR_ALIAS:
            combo = ("atr_stop",)
    return look, tick, top, combo


def declared(round_id):
    grids = r3_grid if round_id == "r3" else r4_grid
    result = {}
    for _, grid in grids(spec(round_id)):
        points = set()
        for i in range(0, grid.total, 7):
            params, _ = grid.plan.cell(i, grid.modules)
            points.add(economic(key(params)))
        result[grid.market] = points
    return result


def validate(batch, old):
    counts = Counter()
    for _, grid in declaration(batch):
        seen = set()
        for i in range(0, grid.total, 7):
            coord = economic(key(grid.cell(i)))
            if coord in seen or any(coord in run.get(grid.market, ()) for run in old):
                raise ValueError("overlapping r5 coordinate")
            seen.add(coord)
        counts[grid.market] = len(seen) * 7
    return dict(counts)


def records(round_id, market):
    path = data(root() / f"{round_id}_{market}.json")
    return json.loads(path.read_bytes()) if path.exists() else []


def rank(row):
    category = (0 if row["status"] == "KEEP" else
                1 if min(row["margins"]) > 0 else 2)
    return category, -min(row["margins"]), -row["margins"][0], tuple(row["key"])


def variants(combo, allowed):
    if len(combo) != 7:
        return [c for c in sorted(allowed) if len(c) != 7 and c != combo]
    replacements = [(2, not combo[2]), (3, "atr" if combo[3] != "atr" else "fixed"),
                    (4, not combo[4]), (5, not combo[5]), (6, 1 - combo[6])]
    return [c for idx, value in replacements
            if (c := combo[:idx] + (value,) + combo[idx + 1:]) in allowed]


@lru_cache(maxsize=6)
def relative_offsets(radius, movable):
    looks = range(-radius, radius + 1) if movable else (0,)
    offsets = product(looks, range(-4 * radius, 4 * radius + 1), (-1, 0, 1))
    return sorted(offsets, key=lambda p: (abs(p[0]) + abs(p[1])/4 + abs(p[2]), p))


def neighborhood(row, radius, allowed, extend):
    look, threshold, top, combo = row["key"]
    combo = tuple(combo)
    tick = round(threshold * 80)
    center = look or (20 if combo and combo[0] == "k2_momentum" else 0)
    choices = [combo] + (variants(combo, allowed) if extend else [])
    for dn, dt, dk in relative_offsets(radius, bool(center)):
        n, t, k = center + dn, tick + dt, top + dk
        if (n == 0 or 5 <= n <= 60) and -160 <= t <= 160 and 1 <= k <= 10:
            for variant in choices:
                yield n, t, k, variant


def market_points(rows, excluded, cap):
    selected = []
    seen = set(excluded)
    ranked = sorted((r for r in rows if r["margins"][0] > 0), key=rank)
    eligible = {tuple(r["key"][3]) for r in rows if r["status"] != "PRUNED_NO_EDGE"}
    near = [r for r in ranked if rank(r)[0] < 2]
    nearby_families = {tuple(r["key"][3]) for r in near}
    nearby_families |= {v for combo in nearby_families for v in variants(combo, eligible)}
    related = [r for r in ranked if tuple(r["key"][3]) in nearby_families]
    for seeds, radius, extend in ((near, 1, False), (near, 10, True), (related, 15, False)):
        for row in seeds:
            for coord in neighborhood(row, radius, eligible, extend):
                canon = economic(coord)
                if canon in seen:
                    continue
                seen.add(canon)
                selected.append(coord)
                if len(selected) == cap:
                    return selected
    return selected


def allocation(points):
    families = dict.fromkeys(p[3] for p in points)
    family_index = {f: i for i, f in enumerate(families)}
    return dict(families=list(families), points=pack_points(
        [(family_index[combo], n, tick, top) for n, tick, top, combo in points]))


def make_spec(chosen):
    grids = []
    for entry in spec("r3")["grids"]:
        points = chosen.get(entry["market"])
        if points:
            grids.append(dict({k: v for k, v in entry.items() if k != "expansion"},
                              count=len(points) * 7, r5=allocation(points)))
    return dict(deadline_seconds=21000, shards=256, grids=grids)


def report_stats(rows):
    families = defaultdict(list)
    for row in rows:
        families[tuple(row["key"][3])].append(row)
    summary = []
    for combo, members in families.items():
        keep = [r["key"][:3] for r in members if r["status"] == "KEEP"]
        summary.append(dict(combo=combo, keep=len(keep), count=len(members),
                            keep_rate=len(keep) / len(members),
                            mean=fmean(r["margins"][0] for r in members),
                            state=Counter(r["status"] for r in members), coordinates=keep))
    return sorted(summary, key=lambda x: (-x["keep_rate"], -x["mean"], tuple(x["combo"])))


def rate_name(market, point):
    return "us" if market == "us" else "expansion" if len(point[3]) == 7 else "precision"


def calibrated_prefix(market, points, rates, budget):
    selected = []
    for point in points:
        kind = rate_name(market, point)
        budget -= 7 * rates.get(kind, RATES[kind]) / RATES[kind]
        if budget < 0:
            break
        selected.append(point)
    return selected


def main():
    if len(list(data(root()).glob("r4_*.json"))) not in (0, 2):
        raise ValueError("r4 market audit is incomplete")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibrated", action="store_true")
    args = parser.parse_args()
    sample_path = data(root() / "z17_sample.json")
    rates = json.loads(sample_path.read_bytes())["rates"] if args.calibrated else {}
    old = [declared("r3"), declared("r4")]
    chosen = {}
    stats = {}
    for market in ("coin", "us"):
        r3 = records("r3", market)
        if not r3:
            raise ValueError("missing r3 audit")
        r4 = records("r4", market)
        stats[market] = dict(r3=report_stats(r3), r4=report_stats(r4),
                             r3_counts=Counter(r["status"] for r in r3))
        if market == "us" and not any(r["status"] == "KEEP" for r in r3):
            continue
        cap = (600000 if args.calibrated else TARGET) // (7 if market == "coin" else 140)
        chosen[market] = market_points(r3 + r4, old[0][market] | old[1][market], cap)
        if args.calibrated:
            chosen[market] = calibrated_prefix(market, chosen[market], rates,
                                               412500 if market == "coin" else 20625)
    batch = make_spec(chosen)
    counts = validate(batch, old)
    atomic(data(root() / "z17_spec_r5.json"), encode(batch))
    atomic(data(root() / "z17_rankings.json"), encode(stats))
    by_type = Counter()
    for market, points in chosen.items():
        for point in points:
            by_type[rate_name(market, point)] += 7
    effective = sum(count * rates.get(kind, RATES[kind]) / RATES[kind]
                    for kind, count in by_type.items())
    summary = dict(cells=counts, by_type=by_type, duplicate_cells=0,
                   family_counts={m: len({p[3] for p in points}) for m, points in chosen.items()},
                   lower_hours=effective / 81400, upper_hours=effective / 75000,
                   batch_sha256=sha256(encode(batch)).hexdigest())
    atomic(data(root() / "z17_design.json"), encode(summary))
    print(summary, flush=True)


if __name__ == "__main__":
    main()
