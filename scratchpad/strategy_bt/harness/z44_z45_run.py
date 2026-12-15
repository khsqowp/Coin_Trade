"""Run the Z45 TRAIN family, freeze decisions, then evaluate DATA1 once."""
import argparse
from dataclasses import asdict
from pathlib import Path
from time import process_time

import numpy as np
import pyarrow as pa

from ba2_eval import holm_adjust
from ba5_common import atomic, data, digest, encode
from rm0_contract import FailureCode, TrialLedger, TrialRecord, TrialState
from z39_data import load
from z39_model import execute, groups
from z39_run import describe, positive
from z44_z45_features import family, features, orders_for
from z44_run import equal_orders

PIN = "14947912017dd131e03e6f7128ba759477c52389c2fca0f4d396a55a5bdb8949"
DENOMS = (12, 4_327_751, 5_205_418)
PARTITIONS = {"train": ("full", "symbol_0", "symbol_1"), "early": ("full",)}
EQUAL = ("equal",)


def plan():
    keys = [(phase, group, cell, "base")
            for phase, partitions in PARTITIONS.items() for group in partitions
            for cell in (EQUAL, *family()) if group == "full" or cell == EQUAL or cell[-1] == "xs"]
    keys.extend(("train", "full", cell, scenario) for cell in family()
                for scenario in ("cost2", "delay"))
    if len(keys) != 64 or len(set(keys)) != 64:
        raise ValueError("Z45 cell plan changed")
    return tuple(keys)


class Journal:
    def __init__(self, root):
        self.path = root / "trial_ledger.json"
        self.ledger = TrialLedger()
        self.rows = {key: asdict(self.ledger.admit(digest(encode((PIN, key))))) for key in plan()}
        self.audit = {}
        root.mkdir(exist_ok=False)
        self.save()

    def save(self):
        atomic(self.path, encode(dict(prereg_sha256=PIN, scope="TRAIN_ONLY_NOT_G", audit=self.audit,
                    **self.ledger.summary(), rows=[dict(key=key, **row) for key, row in self.rows.items()])))

    def run(self, key, fn):
        row = self.rows[key]
        if row["state"] != TrialState.UNTESTED:
            raise ValueError("duplicate evaluation")
        start = process_time()
        try:
            result, metrics = fn()
        except Exception as error:
            record = TrialRecord(row["cell_id"], TrialState.FAILED, (FailureCode.EXECUTION,),
                                 process_time() - start)
            self.ledger.update(record)
            self.rows[key] = dict(**asdict(record), metrics={"error": str(error)})
            self.save()
            if not isinstance(error, ArithmeticError):
                raise
            return None
        record = TrialRecord(row["cell_id"], TrialState.SCREENED, (), process_time() - start)
        self.ledger.update(record)
        self.rows[key] = dict(**asdict(record), metrics=metrics)
        self.save()
        return result


def evaluate(market, allowed, cell, scenario, refs, signals):
    def run(orders):
        return execute(market.panel, market.high, market.low, orders, market.start,
                       12 if scenario == "cost2" else 6, False)

    if cell == EQUAL:
        returns, funding, episodes = run(equal_orders(market, allowed))
        return returns, dict(net=float(np.expm1(returns.sum())), funding=funding, episodes=episodes)
    orders, offset, weeks = orders_for(market, allowed, cell, signals[cell[:2]], scenario == "delay")
    if offset is None:
        return None, dict(weeks=0, p=1., reason="no eligible signal window")
    returns, funding, episodes = run(orders)
    dates = market.panel.dates[market.start + 1 + offset:]
    sliced = {k: v[offset:] for k, v in refs.items()}
    metrics = describe(returns[offset:], dates.year.to_numpy(), sliced)
    metrics.update(first=str(dates[0].date()), days=len(dates), weeks=weeks,
                   funding=funding, episodes=episodes)
    return metrics, metrics


def sample(phase, market, journal):
    signals = features(market)
    journal.audit[phase] = market.audit
    journal.save()
    profiles = {}
    for group in PARTITIONS[phase]:
        allowed = groups(market.panel.symbols[:-1])[group]
        equal = journal.run((phase, group, EQUAL, "base"),
                            lambda: evaluate(market, allowed, EQUAL, "base", {}, signals))
        if equal is None:
            raise ArithmeticError("equal-weight reference failed")
        refs = dict(market.refs, equal=equal)
        profiles[group] = {
            (cell, scenario): journal.run((phase, group, cell, scenario),
                         lambda: evaluate(market, allowed, cell, scenario, refs, signals))
            for p, g, cell, scenario in plan() if p == phase and g == group and cell != EQUAL
        }
    return profiles


def training_decisions(train):
    full = train["full"]
    cells = family()
    raw = [full[cell, "base"]["p"] if full[cell, "base"] else 1. for cell in cells]
    adjusted = [holm_adjust(raw, total) for total in DENOMS]
    output = []
    for i, cell in enumerate(cells):
        row = full[cell, "base"]
        halves = [train[group][cell, "base"] for group in PARTITIONS["train"][1:] if cell[-1] == "xs"]
        stable = bool(row and positive(row["full"]) and positive(row["without_2021"], net=False)
                      and row["years"]["2022"]["excess"]["btc"] >= 0
                      and all(positive(half, net=False) for half in row["time"])
                      and all(half and positive(half["full"], net=False) for half in halves))
        robust = all(
            full[cell, s] and positive(full[cell, s]["full"]) for s in ("cost2", "delay"))
        output.append(dict(cell=cell, raw=raw[i], holm=[values[i] for values in adjusted],
                           stable=stable, stress_pass=robust,
                           train_pass=stable and robust and adjusted[0][i] <= .05))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    root = data("cache/z45_20261214")
    if digest(Path(__file__).with_name("z45_prereg.md").read_bytes()) != PIN:
        raise ValueError("Z45 preregistration hash differs")
    keys = plan()
    print(f"Z45: {len(family())} hypotheses, {len(keys)} ledger cells", flush=True)
    if args.preflight:
        return
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    journal = Journal(root)
    train = training_decisions(sample("train", load("train"), journal))
    atomic(root / "train_frozen.json", encode(train))
    print("TRAIN decisions frozen", flush=True)
    early = sample("early", load("early"), journal)["full"]
    for row, cell in zip(train, family(), strict=True):
        result = early[cell, "base"]
        row["early_p"] = result["p"] if result else None
        row["early_positive"] = bool(result and positive(result["full"]))
        row["confirmed"] = row["train_pass"] and row["early_positive"] and row["early_p"] <= .05
    atomic(root / "decisions.json", encode(train))
    print(encode(dict(train_pass=sum(row["train_pass"] for row in train),
                      confirmed=sum(row["confirmed"] for row in train))).decode(), flush=True)


if __name__ == "__main__":
    main()
