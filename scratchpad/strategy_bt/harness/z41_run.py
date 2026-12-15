"""Z41 local entry point. Persist the TRAIN verdict before opening the early panel."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path
from time import process_time

import numpy as np
import pyarrow as pa

from ba2_eval import holm_adjust
from ba5_common import atomic, data, digest, encode
from rm0_contract import FailureCode, TrialLedger, TrialRecord, TrialState
from z41_data import load
from z41_model import (GROUPS, REFS, describe, diagnostics, evaluate_path,
                       excess_positive, family)

PIN = "fd4041773b87a5cea10e2e07d3c4fb52605726375f48e737177534ba81a8c04f"
DENOMINATORS = (33, 4_327_751, 5_205_418)
DESIGN = {"train": (("full", 6, 0), ("full", 12, 0), ("full", 6, 1),
                    ("a", 6, 0), ("b", 6, 0)),
          "early": (("full", 6, 0), ("full", 12, 0))}


def plan():
    keys = [(sample, *scenario, cell) for sample, scenarios in DESIGN.items()
            for scenario in scenarios for cell in (*REFS, *family())]
    if len(keys) != 252 or len(set(keys)) != 252:
        raise ValueError("preregistered design mismatch")
    return keys


class Journal:
    def __init__(self, root):
        self.root = root
        self.ledger = TrialLedger()
        self.rows = {key: asdict(self.ledger.admit(digest(encode((PIN, key))))) for key in plan()}
        if root.exists():
            saved = json.loads(data(root / "trial_ledger.json").read_bytes())
            if (saved["prereg"] != PIN or len(saved["rows"]) != len(self.rows)
                    or any(encode(row) != encode(dict(key=key, **self.rows[key]))
                           for key, row in zip(self.rows, saved["rows"], strict=True))):
                raise ValueError("refusing to replay admitted results")
            return
        root.mkdir(exist_ok=False)
        self.save()

    def save(self):
        atomic(self.root / "trial_ledger.json", encode(dict(
            scope="TRAIN_ONLY_NOT_G", prereg=PIN, **self.ledger.summary(),
            rows=[dict(key=key, **row) for key, row in self.rows.items()])))

    def run(self, key, fn=None):
        started = process_time()
        error = None
        result, metrics = None, {"reason": "missing early alt prices"}
        state, codes = TrialState.FAILED, (FailureCode.EXECUTION,)
        if fn is None:
            state, codes = TrialState.DATA_INSUFFICIENT, (FailureCode.DATA_SAMPLE,)
        if fn is not None:
            try:
                result, metrics = fn()
                state, codes = TrialState.SCREENED, ()
            except Exception as exc:
                error = exc
                metrics = {"error": f"{type(exc).__name__}: {exc}"}
        record = TrialRecord(self.rows[key]["cell_id"], state, codes, process_time() - started)
        self.ledger.update(record)
        self.rows[key] = dict(**asdict(record), metrics=metrics)
        self.save()
        if error is not None:
            raise error
        return result


def scenario(journal, prefix, market):
    _, group, cost, delay = prefix
    members = GROUPS[group] if market.opens.shape[1] > 1 else (0,)

    def reference(name):
        axis, r, extra = evaluate_path(market, members, name, cost, delay)
        return (axis, r), dict(net=float(np.expm1(r.sum())), hours=len(r), **extra)

    refs = {name: journal.run((*prefix, name), lambda: reference(name)) for name in REFS}

    def score(cell):
        axis, r, extra = evaluate_path(market, members, cell, cost, delay)
        if any(not np.array_equal(axis, pair[0]) for pair in refs.values()):
            raise ValueError("benchmark dates differ")
        row = dict(**describe(axis, r, {k: pair[1] for k, pair in refs.items()}), **extra)
        return row, row

    for cell in family():
        missing = cell[0] == "lag" and market.opens.shape[1] == 1
        journal.run((*prefix, cell), None if missing else lambda: score(cell))


def train_verdict(journal):
    rows = journal.rows
    base = [rows[("train", "full", 6, 0, cell)]["metrics"] for cell in family()]
    adjusted = [holm_adjust([row["p"] for row in base], n) for n in DENOMINATORS]
    outcomes = []
    for i, (cell, row) in enumerate(zip(family(), base, strict=True)):
        metrics = lambda group, cost, delay: rows[("train", group, cost, delay, cell)]["metrics"]
        checks = dict(
            net=row["full"]["net"] > 0,
            benchmarks=all(x > 0 for x in row["full"]["excess"].values()),
            time=all(all(x > 0 for x in half["excess"].values()) for half in row["time"]),
            symbols=all(excess_positive(metrics(g, 6, 0), False) for g in ("a", "b")),
            bear=row["years"][2022]["excess"]["btc"] >= 0,
            concentration=row["concentration"] is not None and row["concentration"] <= .70
            and row["without_top"]["excess"]["btc"] > 0,
            cost=excess_positive(metrics("full", 12, 0)),
            delay=excess_positive(metrics("full", 6, 1)),
            holm=adjusted[0][i] <= .05,
        )
        outcomes.append(dict(cell=cell, checks=checks, train_pass=all(checks.values()),
                             adjusted=[float(values[i]) for values in adjusted]))
    return outcomes


def confirm(journal, verdict):
    rows = journal.rows
    base = [rows[("early", "full", 6, 0, cell)]["metrics"] for cell in family()]
    adjusted = holm_adjust([row.get("p", 1.) for row in base], len(base))
    for i, (cell, row, record) in enumerate(zip(family(), base, verdict, strict=True)):
        stress = rows[("early", "full", 12, 0, cell)]["metrics"]
        available = "full" in row
        early = available and excess_positive(row) and excess_positive(stress) and adjusted[i] <= .05
        record.update(early_available=available, early_holm=float(adjusted[i]),
                      early_pass=bool(early), confirmed=bool(early and record["train_pass"]))
    return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    root = data("cache/z41_20261214")
    if digest(Path(__file__).with_name("z41_prereg.md").read_bytes()) != PIN:
        raise ValueError("preregistration changed")
    if args.preflight:
        print(f"Z41 preflight: {len(family())} hypotheses, {len(plan())} cells")
        return
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    journal = Journal(root)
    for sample, scenarios in DESIGN.items():
        print(f"Loading {sample}", flush=True)
        market = load(sample)
        atomic(root / f"{sample}_sources.json", encode(market.audit))
        atomic(root / f"{sample}_diagnostics.json", encode(diagnostics(market)))
        for spec in scenarios:
            print(sample, spec, flush=True)
            scenario(journal, (sample, *spec), market)
        if sample == "train":
            verdict = train_verdict(journal)
            atomic(root / "train_verdict.json", encode(verdict))
        else:
            atomic(root / "decisions.json", encode(confirm(journal, verdict)))
    print("Z41 read and scored both fixed windows.")


if __name__ == "__main__":
    main()
