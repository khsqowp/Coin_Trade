"""Run the Z44 TRAIN family, freeze decisions, then evaluate DATA1 once."""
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
from z44_signals import event_orders, family, pair_orders

PIN = "6ab906357164fd44a8f8534c1292927402a55489abe875d21d98ae77a73c2649"
DENOMS = (64, 4_327_751, 5_205_418)
PARTITIONS = {"train": ("full", "symbol_0", "symbol_1"), "early": ("full",)}
EQUAL = ("equal",)


def plan():
    keys = [(phase, group, cell, "base")
            for phase, partitions in PARTITIONS.items() for group in partitions
            for cell in (EQUAL, *family())]
    keys.extend(("train", "full", cell, scenario) for cell in family() if cell[0] == "pair"
                for scenario in ("cost2", "delay"))
    if len(keys) != 268 or len(set(keys)) != 268:
        raise ValueError("Z44 cell plan changed")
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


def equal_orders(market, allowed):
    p = market.panel
    orders = {}
    for day in range(market.start, len(p.dates) - 2, 30):
        mask = p.eligible[day, :-1] & p.tradable[day, :-1] & allowed
        orders[day + 1] = np.r_[mask / max(1, mask.sum()), 0.]
    return orders


def bootstrap(values, simple_interval=False):
    count = len(values)
    if count < 2:
        return None, 1.
    indices = np.random.default_rng(44).integers(count, size=(9999, count))
    means = values[indices].mean(axis=1)
    interval = None
    if simple_interval:
        interval = np.quantile(np.expm1(values)[indices].mean(axis=1), [.025, .975]).tolist()
    p = (1 + np.count_nonzero(means - values.mean() >= values.mean())) / 10_000 if count >= 8 else 1.
    return interval, float(p)


def event_metrics(spans, returns, refs, market):
    def windows(values):
        return np.array([values[a - market.start:b - market.start].sum() for a, b, _ in spans])

    net = windows(returns)
    interval, _ = bootstrap(net, simple_interval=True)
    excess = {name: bootstrap(windows(returns - ref))[1] for name, ref in refs.items()}
    observations = [dict(trigger=str(market.panel.dates[a].date()),
                         exit=str(market.panel.dates[b].date()), allocation=active,
                         net=float(np.expm1(ret))) for (a, b, active), ret in zip(spans, net, strict=True)]
    return dict(events=len(net), ci95=interval, event_p=excess, event_rows=observations,
                mean_event=float(np.expm1(net).mean()) if len(net) else None, p=max(excess.values()))


def evaluate(market, allowed, cell, scenario, refs):
    def run(orders):
        return execute(market.panel, market.high, market.low, orders, market.start,
                       12 if scenario == "cost2" else 6, False)

    if cell == EQUAL:
        returns, funding, episodes = run(equal_orders(market, allowed))
        return returns, dict(net=float(np.expm1(returns.sum())), funding=funding, episodes=episodes)
    if cell[0] == "event":
        orders, spans = event_orders(market, allowed, cell)
    else:
        orders = pair_orders(market, allowed, cell, 2 if scenario == "delay" else 1)
    returns, funding, episodes = run(orders)
    years = market.panel.dates[market.start + 1:].year.to_numpy()
    metrics = describe(returns, years, refs)
    if cell[0] == "event":
        metrics.update(event_metrics(spans, returns, refs, market))
    metrics.update(funding=funding, episodes=episodes)
    return metrics, metrics


def sample(phase, market, journal):
    journal.audit[phase] = market.audit
    journal.save()
    profiles = {}
    for group in PARTITIONS[phase]:
        allowed = groups(market.panel.symbols[:-1])[group]
        equal = journal.run((phase, group, EQUAL, "base"),
                            lambda: evaluate(market, allowed, EQUAL, "base", {}))
        if equal is None:
            raise ArithmeticError("equal-weight reference failed")
        refs = dict(market.refs, equal=equal)
        profiles[group] = {
            (cell, scenario): journal.run((phase, group, cell, scenario),
                         lambda: evaluate(market, allowed, cell, scenario, refs))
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
        halves = [train[group][cell, "base"] for group in PARTITIONS["train"][1:]]
        stable = bool(row and positive(row["full"]) and positive(row["without_2021"], net=False)
                      and row["years"]["2022"]["excess"]["btc"] >= 0
                      and all(positive(half, net=False) for half in row["time"])
                      and all(half and positive(half["full"], net=False) for half in halves))
        robust = cell[0] == "event" or all(
            full[cell, s] and positive(full[cell, s]["full"]) for s in ("cost2", "delay"))
        output.append(dict(cell=cell, raw=raw[i], holm=[values[i] for values in adjusted],
                           stable=stable, stress_pass=robust if cell[0] == "pair" else None,
                           train_pass=stable and robust and adjusted[0][i] <= .05))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    root = data("cache/z44_20261214")
    if digest(Path(__file__).with_name("z44_prereg.md").read_bytes()) != PIN:
        raise ValueError("Z44 preregistration hash differs")
    keys = plan()
    print(f"Z44: {len(family())} hypotheses, {len(keys)} ledger cells", flush=True)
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
