"""Run Z37 TRAIN, then the one-shot earlier-period confirmation."""
from dataclasses import asdict
from hashlib import sha256
from itertools import product
import argparse
import json
from pathlib import Path

import numpy as np

from ba2_eval import holm_adjust
from k1_kernel import AccountingKernel
from research_paths import require_within_trading_data
from rm0_contract import TrialLedger
from z33_signal_ic import (CUMULATIVE, PATHS, SEED, bootstrap_ic, cross_section,
                           forward_returns, newey_west, summary)
from z37_data import btc_spot, presample, train
from z37_portfolio import COSTS, FAMILY, benchmarks, score_grid, symbol_groups, target_book

HERE = Path(__file__).resolve().parent
OUTPUT = Path("cache/z37_20261214/spot_benchmark")
GROUPS = ("full", "symbol_0", "symbol_1")
PHASE_CELLS = len(FAMILY) * len(GROUPS) + len(COSTS) * (1 + len(GROUPS))
DENOMINATORS = tuple(base + 3 * PHASE_CELLS for base in CUMULATIVE)
# The finalized TRAIN used these two revisions before the DATA1 sparse-grid repair.
TRAIN_COMPAT = {
    "z37_data.py": "9da35115dc53846d64f8745be06af3c7b9823c848bd77f189b87eec0b355d0b3",
    "z37_run.py": "9bbbd2791369141ae71a8e3d5ab57f63fcbb87e7272a91755b222eab3e89001e",
}


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False).encode()


def coordinates(cell):
    signal, period, profile, cost = cell
    return [*signal, period, profile.name, cost]


def plan(scope, fingerprint):
    ledger = TrialLedger()
    rows = []
    jobs = [("strategy", group, coordinates(cell)) for group, cell in product(GROUPS, FAMILY)]
    jobs += [("btc", "full", [cost]) for cost in COSTS]
    jobs += [("equal", group, [cost]) for group, cost in product(GROUPS, COSTS)]
    for kind, group, key in jobs:
        row = {"scope": scope, "fingerprint": fingerprint, "kind": kind, "group": group, "key": key}
        rows.append({**row, **asdict(ledger.admit(sha256(canonical(row)).hexdigest()))})
    counts = ledger.summary()
    if counts["cells_counted_in_denominator"] != PHASE_CELLS or PHASE_CELLS > 300:
        raise RuntimeError("Z37 family count or server cell cap violated")
    return {"summary": counts, "rows": rows}


def compound(log_returns):
    return float(np.expm1(log_returns.sum())) if np.isfinite(log_returns).all() else None


def performance(strategy, btc, equal, years):
    def describe(selection):
        return {
            "net": compound(strategy[selection]),
            "btc": compound(btc[selection]),
            "equal": compound(equal[selection]),
            "excess_btc": compound((strategy - btc)[selection]),
            "excess_equal": compound((strategy - equal)[selection]),
        }

    indices = np.arange(len(strategy))
    first, second = np.array_split(indices, 2)
    return {"all": describe(indices), "time_first": describe(first), "time_second": describe(second),
            "years": {str(year): describe(years == year) for year in sorted(set(years))}}


def logs(nav, start):
    return np.diff(np.log(nav[start:]))


def reference_logs(panel, spot, groups, start, cost):
    btc = benchmarks(panel, groups["full"], start)[0]
    tapes = [benchmarks(panel, groups[group], start)[1] for group in GROUPS]
    fees = (cost / 10_000,) * 2
    result = AccountingKernel(panel, fees).run(tapes)
    btc_nav = AccountingKernel(spot, fees).run([btc]).nav[0]
    references = [logs(nav, start) for nav in (btc_nav, *result.nav)]
    if not np.isfinite(references).all():
        raise ValueError("invalid benchmark NAV")
    return references[0], dict(zip(GROUPS, references[1:], strict=True))


def diagnostics(source, grid):
    future = forward_returns(source)
    out = {}
    for key, score in grid.items():
        ic, fm, _ = cross_section(score[:len(future)], future)
        out[key] = {"ic": summary(ic), "ic_nw_t": newey_west(ic),
                    "fm_slope": summary(fm), "fm_nw_t": newey_west(fm)}
    return out


def assess_paths(panel, spot, groups, grid, start, paths):
    rows = {coordinates(cell)[0] + "/" + "/".join(map(str, coordinates(cell)[1:])):
            {"key": coordinates(cell), "groups": {}} for cell in FAMILY}
    years = panel.dates[start + 1:].year.to_numpy().copy()
    years[-1] = panel.dates[-2].year  # Last synthetic row belongs to prior close.
    for cost in COSTS:
        btc, equal = reference_logs(panel, spot, groups, start, cost)
        cells = [(i, key, cell) for i, (key, cell) in enumerate(zip(rows, FAMILY, strict=True))
                 if cell[-1] == cost]
        for group, allowed in groups.items():
            books = [target_book(grid[(signal, profile.name)], panel, allowed, start, period, profile)
                     for _, _, (signal, period, profile, _) in cells]
            result = AccountingKernel(panel, (cost / 10_000,) * 2).run([book[0] for book in books])
            for (i, key, _), nav, (_, turnover) in zip(cells, result.nav, books, strict=True):
                pnl = logs(nav, start)
                row = rows[key]
                record = performance(pnl, btc, equal[group], years)
                record["target_weight_turnover"] = turnover
                row["groups"][group] = record
                if group == "full":
                    valid = np.isfinite(pnl).all()
                    row["bootstrap"] = {
                        label: bootstrap_ic(pnl - bench, SEED + 2 * i + j, paths) if valid else None
                        for j, (label, bench) in enumerate((("btc", btc), ("equal", equal[group])))
                    }
                    row["p"] = max(stat["p"] if stat else 1. for stat in row["bootstrap"].values())
    return list(rows.values())


def positive(value):
    return value is not None and value > 0


def beats_both(record):
    return all(positive(record[key]) for key in ("excess_btc", "excess_equal"))


def stable(row):
    groups = row["groups"]
    return (all(beats_both(groups["full"][key]) for key in ("all", "time_first", "time_second"))
            and all(beats_both(groups[group]["all"]) for group in GROUPS[1:]))


def adjust(rows):
    p = [row["p"] for row in rows]
    adjusted = [holm_adjust(p, total) for total in (len(FAMILY), *DENOMINATORS)]
    stress = {tuple(row["key"][:-1]): stable(row) for row in rows if row["key"][-1] == 12}
    for row, family, baseline, conservative in zip(rows, *adjusted, strict=True):
        net = row["groups"]["full"]["all"]["net"]
        row.update(holm_family=family, holm_cumulative=[baseline, conservative], stable=stable(row),
                   positive_net=positive(net))
        row["pass"] = (family <= .05 and positive(net) and row["stable"]
                       and stress[tuple(row["key"][:-1])])


def result(scope, loaded, paths):
    source, panel, start, audit = loaded
    if scope == "synthetic":
        spot = panel
    else:
        spot, spot_sha = btc_spot(panel.dates)
        audit = {**audit, "btc_spot_price_sha256": spot_sha}
    groups = symbol_groups(panel.symbols)
    grid = score_grid(source)
    stats = diagnostics(source, grid)
    rows = assess_paths(panel, spot, groups, grid, start, paths)
    adjust(rows)
    for row in rows:
        name, window, _, profile, _ = row["key"]
        row.update(stats[((name, window), profile)])
    return {"scope": scope, "audit": audit, "family_size": len(FAMILY),
            "cumulative_denominators": DENOMINATORS, "bootstrap_paths": paths,
            "symbols": panel.symbols, "groups": {key: np.asarray(panel.symbols)[mask].tolist()
                                                  for key, mask in groups.items()},
            "first_scored": str(panel.dates[start + 1].date()),
            "last_scored": str(panel.dates[-2].date()),
            "scored_days": len(panel.dates) - start - 2, "rows": rows, "g_pass": 0}


def fingerprint():
    files = ("z37_prereg.md", "z37_run.py", "z37_portfolio.py", "z37_data.py",
             "z33_signal_ic.py", "z34_panel.py", "rm2_null.py", "ba2_loaders.py",
             "k1_kernel.py", "k3_pilot.py")
    return {file: sha256((HERE / file).read_bytes()).hexdigest() for file in files}


def write(path, value):
    from research_paths import create_exclusive_data_file
    import os

    with os.fdopen(create_exclusive_data_file(path), "wb") as handle:
        handle.write(canonical(value) + b"\n")
        handle.flush()
        os.fsync(handle.fileno())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("train", "presample", "smoke"))
    args = parser.parse_args()
    output = require_within_trading_data(OUTPUT)
    if args.phase == "smoke":
        from z37_test import synthetic

        report = result("synthetic", synthetic(), 3)
        if len(report["rows"]) != len(FAMILY):
            raise RuntimeError("incomplete smoke")
        print(f"synthetic CLI smoke {len(report['rows'])}/{len(FAMILY)} family rows")
        return
    trained = None
    recovery = False
    pins = fingerprint()
    if args.phase == "presample":
        trained_path = require_within_trading_data(output / "train.json")
        train_bytes = trained_path.read_bytes()
        trained = json.loads(train_bytes)
        recovery = trained["pins"] == {**pins, **TRAIN_COMPAT}
        if (trained["scope"] != "train" or (trained["pins"] != pins and not recovery)
                or [row["key"] for row in trained["rows"]] != [coordinates(cell) for cell in FAMILY]):
            raise ValueError("TRAIN execution and family must be finalized before DATA1")
    report_path = require_within_trading_data(output / f"{args.phase}.json")
    staged_path = require_within_trading_data(report_path.with_suffix(".part"))
    ledger_path = require_within_trading_data(output / f"{args.phase}_ledger.json")
    if report_path.exists() or staged_path.exists():
        raise FileExistsError("a phase outcome already exists")
    output.mkdir(parents=True, exist_ok=True)
    ledger = plan(args.phase, pins)
    if recovery:
        ledger = plan(args.phase, trained["pins"])
        if ledger_path.read_bytes() != canonical(ledger) + b"\n":
            raise ValueError("the pre-evaluation DATA1 admission ledger differs")
        receipt = require_within_trading_data(output / "presample_input_repair.json")
        write(receipt, {"pins": pins, "prior_pins": trained["pins"], "train_sha256": sha256(train_bytes).hexdigest()})
    else:
        write(ledger_path, ledger)
    report = result(args.phase, (train if trained is None else presample)(), PATHS)
    report.update(pins=pins, local_ledger=ledger["summary"])
    if trained is not None:
        report["train_sha256"] = sha256(train_bytes).hexdigest()
        for row, older in zip(report["rows"], trained["rows"], strict=True):
            row.update(train_pass=older["pass"], confirmed=older["pass"] and row["pass"])
    write(staged_path, report)
    staged_path.rename(report_path)
    print(report_path)


if __name__ == "__main__":
    main()
