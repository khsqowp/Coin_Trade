"""Cost-matched, next-open accounting and fixed Z40 decision rules."""
from itertools import product

import numpy as np

from ba2_eval import holm_adjust
from k1_kernel import AccountingKernel
from rm4_position import PositionTarget
from z33_signal_ic import CUMULATIVE, SEED, bootstrap_ic
from z37_portfolio import PROFILES, benchmarks, symbol_groups, target_book
from z37_run import compound, logs, positive
from z40_signals import FAMILY, scores

GROUPS = ("full", "symbol_0", "symbol_1")
COSTS = (6, 12)
REFERENCES = ("btc", "btc_cash", "equal")
SCENARIOS = tuple(product(COSTS, (1,), GROUPS)) + ((6, 2, "full"),)
KEYS = tuple(("strategy", *key, *scenario) for key, scenario in product(FAMILY, SCENARIOS))
KEYS += tuple(("benchmark", cost, name, group) for cost in COSTS
              for name, group in (("btc", "full"), ("btc_cash", "full"),
                                  *(("equal", group) for group in GROUPS)))
DENOMINATORS = tuple(base + 2 * len(KEYS) for base in CUMULATIVE)


def account(panel, cost, delay=1):
    return AccountingKernel(panel, (cost / 10_000,) * 2, delay_bars=delay)


def references(panel, spot, groups, start, cost):
    spot_orders = [{start: PositionTarget({"BTCUSDT": weight})} for weight in (1., .5)]
    spot_nav = account(spot, cost).run(spot_orders).nav
    equal = [benchmarks(panel, groups[group], start)[1] for group in GROUPS]
    equal_nav = account(panel, cost).run(equal).nav
    matched = {group: dict(zip(REFERENCES, (logs(spot_nav[0], start),
                                           logs(spot_nav[1], start), logs(nav, start)), strict=True))
               for group, nav in zip(GROUPS, equal_nav, strict=True)}
    if not all(np.isfinite(path).all() for paths in matched.values() for path in paths.values()):
        raise ValueError("benchmark NAV cannot support log excess returns")
    return matched


def performance(nav, start, references_, years):
    pnl = logs(nav, start)

    def describe(indices):
        return {"net": compound(pnl[indices]),
                **{f"excess_{name}": compound((pnl - ref)[indices])
                   for name, ref in references_.items()}}

    full = np.arange(len(pnl))
    first, second = np.array_split(full, 2)
    annual = {str(year): describe(years == year) for year in sorted(set(years))}
    annual_gain = [max(0, float(pnl[years == year].sum())) for year in sorted(set(years))]
    valid = np.isfinite(pnl).all()
    concentration = max(annual_gain) / sum(annual_gain) if valid and sum(annual_gain) else None
    value = nav[start:]
    drawdown = float(np.min(value / np.maximum.accumulate(value) - 1)) if valid else None
    return {"all": describe(full), "time_first": describe(first), "time_second": describe(second),
            "years": annual, "positive_year_share": concentration, "mdd": drawdown}


def evaluate(panel, spot, source, start, paths):
    grid = scores(source, spot.closes[:-1, 0])
    groups = symbol_groups(panel.symbols)
    refs = {cost: references(panel, spot, groups, start, cost) for cost in COSTS}
    years = panel.dates[start + 1:].year.to_numpy().copy()
    years[-1] = panel.dates[-2].year
    rows = [dict(key=list(key), scenarios={}, p=1.) for key in FAMILY]
    states = {key: "SCREENED" for key in KEYS if key[0] == "benchmark"}
    for cost, delay, group in SCENARIOS:
        label = f"{cost}/{delay}/{group}"
        books = [target_book(grid[key], panel, groups[group], start, 7, PROFILES[1]) for key in FAMILY]
        navs = account(panel, cost, delay).run([book for book, _ in books]).nav
        for i, (key, row, nav, (book, turnover)) in enumerate(zip(FAMILY, rows, navs, books, strict=True)):
            matched = refs[cost][group]
            record = performance(nav, start, matched, years)
            active = sum(bool(target.weights) and day + delay < len(panel.dates) - 1
                         for day, target in book.items())
            record.update(active_targets=active, target_weight_turnover=turnover)
            row["scenarios"][label] = record
            cell_key = ("strategy", *key, cost, delay, group)
            pnl = logs(nav, start)
            states[cell_key] = ("DATA_INSUFFICIENT" if not active else
                                "SCREENED" if np.isfinite(pnl).all() else "FAILED")
            if label == "6/1/full" and states[cell_key] == "SCREENED":
                row["nulls"] = {name: bootstrap_ic(pnl - ref, SEED + 3 * i + j, paths)
                                for j, (name, ref) in enumerate(matched.items())}
                row["p"] = max(stat["p"] if stat else 1. for stat in row["nulls"].values())
    adjust(rows)
    baseline = {group: {name: compound(path) for name, path in refs[6][group].items()}
                for group in GROUPS}
    return rows, states, baseline


def beats(record):
    return all(positive(record[f"excess_{name}"]) for name in REFERENCES)


def stable(scenarios, cost):
    full = scenarios[f"{cost}/1/full"]
    return (all(beats(full[period]) for period in ("all", "time_first", "time_second"))
            and all(scenarios[f"{cost}/1/{group}"]["active_targets"]
                    and beats(scenarios[f"{cost}/1/{group}"]["all"]) for group in GROUPS))


def adjust(rows):
    p = [row["p"] for row in rows]
    adjusted = [holm_adjust(p, total) for total in (len(FAMILY), *DENOMINATORS)]
    for row, family, old, conservative in zip(rows, *adjusted, strict=True):
        scenarios = row["scenarios"]
        base = scenarios["6/1/full"]
        stress = scenarios["6/2/full"]
        annual = base["years"]
        bear = annual.get("2022", {}).get("excess_btc")
        gates = {
            "active": bool(base["active_targets"]),
            "positive_net": positive(base["all"]["net"]),
            "stable": bool(stable(scenarios, 6)),
            "double_cost": bool(scenarios["12/1/full"]["active_targets"] and stable(scenarios, 12)),
            "extra_delay": bool(stress["active_targets"] and beats(stress["all"])),
            "bear_2022": "2022" not in annual or (bear is not None and bear >= 0),
            "concentration": (len(annual) == 1 or
                              (base["positive_year_share"] is not None and base["positive_year_share"] <= .75)),
            "holm": family <= .05,
        }
        row.update(holm_family=family, holm_cumulative=[old, conservative],
                   gates=gates, sample_pass=all(gates.values()))
