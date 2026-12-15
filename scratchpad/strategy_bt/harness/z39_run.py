"""One-shot Z39 research CLI. All execution records are lane-local."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from time import process_time

import numpy as np
import pyarrow as pa

from ba2_eval import holm_adjust
from ba5_common import atomic, data, digest, encode
from rm0_contract import FailureCode, TrialLedger, TrialRecord, TrialState
from rm1_rescore import cr3_funding_nav, load_nav, read_pinned
from z29_stats import hac_p
from z39_data import load
from z39_model import execute, family, groups, schedule

HERE = Path(__file__).resolve().parent
PIN = "f542cdb25a013d1d997bb30be4f936185a2da6226463b224cdddacdfb691e266"
DENOMINATORS = (4_327_751, 5_205_418)
SAMPLES = {"train": ("full", "symbol_0", "symbol_1"), "early": ("full",)}


def plan():
    keys = []
    for sample, partitions in SAMPLES.items():
        for group in partitions:
            keys.extend((sample, group, ("equal", cost)) for cost in (6, 12))
            keys.extend((sample, group, cell) for cell in family())
    keys.extend(("reference", "full", (name,)) for name in ("CR3", "IR1"))
    if len(keys) != 298 or len(set(keys)) != 298 or len(family()) != 72:
        raise ValueError("unexpected family or server cell cap")
    return keys


class Journal:
    def __init__(self, folder):
        self.path = folder / "trial_ledger.json"
        self.ledger = TrialLedger()
        self.ids = {key: digest(encode([PIN, key])) for key in plan()}
        self.rows = {key: asdict(self.ledger.admit(cid)) for key, cid in self.ids.items()}
        self.audit = {}
        folder.mkdir(exist_ok=False)
        self.save()

    def save(self):
        atomic(self.path, encode(dict(scope="TRAIN_ONLY_NOT_G", prereg=PIN,
                    audit=self.audit, **self.ledger.summary(),
                    rows=[dict(key=key, **row) for key, row in self.rows.items()])))

    def run(self, key, fn):
        start = process_time()
        cid = self.ids[key]
        failure = None
        try:
            result, metrics = fn()
            state, codes = TrialState.SCREENED, ()
        except Exception as error:
            failure = error
            result, metrics = None, {"error": f"{type(error).__name__}: {error}"}
            state, codes = TrialState.FAILED, (FailureCode.EXECUTION,)
        record = TrialRecord(cid, state, codes, process_time() - start)
        self.ledger.update(record)
        self.rows[key] = dict(**asdict(record), metrics=metrics)
        self.save()
        if failure and not isinstance(failure, ArithmeticError):
            raise failure
        return result


def compound(values):
    return float(np.expm1(values.sum()))


def describe(returns, years, refs):
    def window(mask):
        return dict(net=compound(returns[mask]),
                    excess={key: compound((returns - ref)[mask]) for key, ref in refs.items()})

    mask = np.ones(len(returns), dtype=bool)
    halves = np.array_split(np.arange(len(returns)), 2)
    total = returns.sum()
    sigma = returns.std(ddof=1)
    return dict(full=window(mask), time=[window(half) for half in halves],
                years={str(year): window(years == year) for year in sorted(set(years))},
                without_2021=window(years != 2021),
                log_share_2021=float(returns[years == 2021].sum() / total)
                if total > 0 and np.any(years == 2021) else None,
                sharpe=float(np.sqrt(365) * returns.mean() / sigma) if sigma > 0 else None,
                p=max((hac_p(returns - ref) for ref in refs.values()), default=1.))


def run_group(sample, group, market, allowed, journal):
    def path(cell, cost):
        orders = schedule(market.panel, market.funding, market.start, allowed, cell)
        return execute(market.panel, market.high, market.low, orders, market.start,
                       cost, cell is not None)

    def equal(cost):
        returns, funding, episodes = path(None, cost)
        return returns, dict(net=compound(returns), funding=funding, episodes=episodes)

    def evaluate(cell, ref):
        returns, funding, episodes = path(cell, cell[-1])
        metrics = describe(returns, years, dict(market.refs, equal=ref))
        return metrics, dict(metrics, funding=funding, episodes=episodes)

    years = market.panel.dates[market.start + 1:].year.to_numpy()
    refs = {cost: journal.run((sample, group, ("equal", cost)), lambda: equal(cost))
            for cost in (6, 12)}
    if any(ref is None for ref in refs.values()):
        raise ArithmeticError("equal-weight benchmark failed")
    return {cell: journal.run((sample, group, cell), lambda: evaluate(cell, refs[cell[-1]]))
            for cell in family()}


def positive(window, net=True):
    return (not net or window["net"] > 0) and all(value > 0 for value in window["excess"].values())


def decisions(train, early):
    cells = family()
    full = train["full"]
    pvalues = [full[cell]["p"] if full[cell] is not None else 1. for cell in cells]
    adjusted = [holm_adjust(pvalues, total) for total in (len(cells), *DENOMINATORS)]
    outcomes = []
    for i, cell in enumerate(cells):
        row = full[cell]
        robust = full[(*cell[:-1], 12)]
        sides = [train[group][cell] for group in SAMPLES["train"][1:]]
        stable = (row is not None and positive(row["full"])
                  and all(positive(half, net=False) for half in row["time"])
                  and all(side is not None and positive(side["full"], net=False) for side in sides))
        cost_pass = robust is not None and positive(robust["full"])
        train_pass = bool(stable and cost_pass and adjusted[0][i] <= .05)
        confirmation = early[cell] is not None and positive(early[cell]["full"])
        outcomes.append(dict(cell=cell, stable=stable, cost_pass=cost_pass,
                             adjusted=[float(values[i]) for values in adjusted],
                             train_pass=train_pass, early_positive=confirmation,
                             confirmed=train_pass and confirmation))
    return outcomes


def historical(name):
    if name == "CR3":
        nav = cr3_funding_nav(json.loads(read_pinned("CR3_results_20261206.json")))
    else:
        nav = load_nav("ir1_funding_nav_20261206.csv", "coin")
    returns = np.diff(np.log(nav.to_numpy()))
    result = describe(returns, nav.index[1:].year.to_numpy(), {})
    return result, result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    options = parser.parse_args(argv)
    root = data("cache/z39_20261214")
    if digest((HERE / "z39_prereg.md").read_bytes()) != PIN:
        raise ValueError("preregistration hash mismatch")
    keys = plan()
    if options.preflight:
        print(f"Z39 preflight: {len(family())} hypotheses, {len(keys)} ledger cells")
        return
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    journal = Journal(root)
    results = {}
    for sample, partitions in SAMPLES.items():
        market = load(sample)
        journal.audit[sample] = market.audit
        journal.save()
        masks = groups(market.panel.symbols[:-1])
        results[sample] = {group: run_group(sample, group, market, masks[group], journal)
                           for group in partitions}
    for name in ("CR3", "IR1"):
        journal.run(("reference", "full", (name,)), lambda: historical(name))
    rows = decisions(results["train"], results["early"]["full"])
    atomic(root / "decisions.json", encode(rows))
    print(encode(dict(cells=len(keys), train_pass=sum(row["train_pass"] for row in rows),
                      confirmed=sum(row["confirmed"] for row in rows))).decode())


if __name__ == "__main__":
    main()
