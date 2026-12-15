"""Single-worker Z43 entry point with lane-local TrialLedger."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from time import process_time

import numpy as np

from ba2_eval import holm_adjust
from ba5_common import atomic, data, digest, encode
from rm0_contract import FailureCode, TrialLedger, TrialRecord, TrialState
from z33_signal_ic import cross_section
from z37_portfolio import symbol_groups
from z43_data import load
from z43_model import FIRST, GRID, HORIZONS, STEP, fit, split
from z43_portfolio import FAMILY, REFERENCES, account, benchmark, metrics, targets, window

HERE = Path(__file__).resolve().parent
ROOT = Path("cache/z43_20261214")
DENOMINATORS = (4_327_751, 5_205_418)
GROUPS = {"train": ("full", "symbol_0", "symbol_1", "delay"), "early": ("full",)}


def plan(size):
    for day in range(FIRST, size - 1, STEP):
        yield from (("inner", day, name) for name in REFERENCES)
        yield from (("inner", day, model, param) for model in GRID for param in GRID[model])
    for sample, groups in GROUPS.items():
        for group in groups:
            for cost in ((6,) if group == "delay" else (6, 12)):
                yield from ((sample, group, name, cost) for name in REFERENCES)
            yield from ((sample, group, *cell) for cell in FAMILY if group != "delay" or cell[-1] == 6)


class Journal:
    def __init__(self, folder, size, synthetic):
        self.folder = data(folder)
        self.ledger = TrialLedger()
        files = ("z43_prereg.md", "z43_data.py", "z43_model.py", "z43_portfolio.py", "z43_run.py")
        self.identity = {name: digest((HERE / name).read_bytes()) for name in files}
        keys = list(plan(size))
        if len(set(keys)) != len(keys) or len(keys) > 300 or len(FAMILY) != 16:
            raise ValueError("invalid Z43 evaluation count")
        self.rows = {key: asdict(self.ledger.admit(digest(encode([self.identity, synthetic, key]))))
                     for key in keys}
        self.folder.parent.mkdir(exist_ok=True)
        self.folder.mkdir(exist_ok=False)
        self.save()

    def save(self):
        atomic(self.folder / "trial_ledger.json", encode(
            dict(scope="TRAIN_ONLY_NOT_G", source=self.identity, **self.ledger.summary(),
                 rows=[dict(key=key, **row) for key, row in self.rows.items()])))

    def check(self, key, fn):
        began = process_time()
        row = self.rows[key]
        if row["state"] != TrialState.UNTESTED:
            raise ValueError("duplicate cell evaluation")
        failure = None
        try:
            value, summary = fn()
            state, codes = TrialState.SCREENED, ()
        except Exception as error:
            value, summary = None, {"error": str(error)}
            state, codes = TrialState.FAILED, (FailureCode.EXECUTION,)
            failure = error
        trial = TrialRecord(row["cell_id"], state, codes, process_time() - began)
        self.ledger.update(trial)
        self.rows[key] = dict(**asdict(trial), metrics=summary)
        self.save()
        if failure is not None and not isinstance(failure, ArithmeticError):
            raise failure
        return value


def reference(market, allowed, start, end, cost, delay, key, journal):
    def compute(name):
        source = market.panel if name == "equal" else market.spot
        tape = benchmark(source, allowed, start, end, name)
        logs, mdd, extra = account(window(source, start, end), tape, cost, delay)
        return logs, dict(net=float(np.expm1(logs.sum())), mdd=mdd, **extra)

    refs = {name: journal.check((*key, name, *(() if key[0] == "inner" else (cost,))),
                                lambda: compute(name)) for name in REFERENCES}
    if any(value is None for value in refs.values()):
        raise ArithmeticError("benchmark failed")
    return refs


def validation_cost(market, model, allowed, start, end, refs):
    scores = np.full(market.ready.shape, np.nan)
    scores[start:end] = np.where(market.ready[start:end],
                                 model.predict(market.values[start:end])[..., 1], np.nan)
    tape = targets(market.panel, scores, allowed, start, end, 7, "long")
    logs, mdd, extra = account(window(market.panel, start, end), tape, 6)
    detail = metrics(logs, refs, market.panel.dates[start+1:end+1].year.to_numpy(), mdd, extra)
    objective = min(detail["full"]["excess"].values()) if mdd > -.5 else -np.inf
    detail["objective"] = float(objective) if np.isfinite(objective) else None
    return objective, detail


def walk_forward(market, journal):
    n = len(market.ready)
    scores = {name: np.full(market.ranks.shape, np.nan) for name in GRID}
    allowed = np.ones(len(market.panel.symbols), dtype=bool)
    frozen, history = {}, []
    for day in range(FIRST, n-1, STEP):
        inner, validate, final = split(day)
        refs = reference(market, allowed, validate.start, validate.stop, 6, 1, ("inner", day), journal)
        selected = {}
        for name, grid in GRID.items():
            def evaluate(param):
                model = fit(market.values[inner], market.ranks[inner], name, param)
                return validation_cost(market, model, allowed, validate.start, validate.stop, refs)

            choices = {param: journal.check(("inner", day, name, param), lambda: evaluate(param))
                       for param in grid}
            usable = {p: v for p, v in choices.items() if v is not None and np.isfinite(v)}
            if not usable:
                continue
            best = max(usable, key=usable.get)
            selected[name] = best
            model = fit(market.values[final], market.ranks[final], name, best)
            frozen[name] = model
            block = slice(day, day + STEP)
            scores[name][block] = np.where(market.ready[block, :, None],
                                           model.predict(market.values[block]), np.nan)
        history.append(dict(date=str(market.panel.dates[day].date()), parameters=selected))
    return scores, frozen, history


def evaluate(market, predictions, sample, start, journal):
    end = len(market.ready)
    groups = symbol_groups(market.panel.symbols)
    groups["delay"] = groups["full"]
    result = []
    for group in GROUPS[sample]:
        allowed = groups[group]
        delay = 2 if group == "delay" else 1
        refs = {cost: reference(market, allowed, start, end, cost, delay, (sample, group), journal)
                for cost in ((6,) if delay == 2 else (6, 12))}
        panel = window(market.panel, start, end)
        years = panel.dates[1:].year.to_numpy().copy()
        years[-1] = panel.dates[-2].year  # synthetic liquidation at last observed close
        for cell in FAMILY:
            model, horizon, rule, cost = cell
            if cost not in refs:
                continue
            j = HORIZONS.index(horizon)
            score = predictions[model][..., j]

            def run():
                tape = targets(market.panel, score, allowed, start, end, horizon, rule)
                logs, mdd, extra = account(panel, tape, cost, delay)
                detail = metrics(logs, refs[cost], years, mdd, extra)
                ic = cross_section(np.where(allowed, score[start:], np.nan),
                                   market.returns[start:, :, j])[0]
                valid = np.isfinite(ic)
                detail.update(ic=float(ic[valid].mean()) if valid.any() else None,
                              ic_days=int(valid.sum()))
                return detail, detail

            value = journal.check((sample, group, *cell), run)
            result.append(dict(group=group, cell=cell, result=value))
    return result


def judge(train, early):
    def table(rows):
        return {(row["group"], *row["cell"]): row["result"] for row in rows}

    def eligible(row):
        return (row is not None and row["mdd"] > -.5 and row["full"]["net"] > 0
                and all(x > 0 for x in row["full"]["excess"].values()))

    tr, pre = table(train), table(early)
    primary = [tr["full", *cell] for cell in FAMILY]
    independent = [pre["full", *cell] for cell in FAMILY]
    pvals, early_ps = [holm_adjust([row["p"] if row else 1. for row in rows], len(FAMILY))
                       for rows in (primary, independent)]
    decisions = []
    for cell, row, pre_row, holm, early_holm in zip(FAMILY, primary, independent, pvals, early_ps,
                                                    strict=True):
        p = row["p"] if row else 1.
        cumulative = [min(1., p * n) for n in DENOMINATORS]
        stable = eligible(row) and all(
            min(segment["excess"].values()) > 0
            for segment in (*row["halves"], row["without_2021"]))
        bear = row and row["annual"].get("2022", {}).get("excess", {}).get("btc", -1) >= 0
        model, period, rule, cost = cell
        stresses = [("full", model, period, rule, other) for other in (6, 12)]
        stresses += [(group, *cell) for group in ("symbol_0", "symbol_1")]
        stresses.append(("delay", model, period, rule, 6))
        passed = bool(stable and bear and all(eligible(tr[key]) for key in stresses)
                      and holm <= .05 and max(cumulative) <= .05)
        decisions.append(dict(cell=cell, holm=holm, cumulative_bonferroni=cumulative,
                              early_holm=early_holm, train_candidate=passed,
                              confirmed=bool(passed and eligible(pre_row) and early_holm <= .05)))
    return decisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    folder = data(ROOT / ("smoke" if args.smoke else "evaluation"))
    if folder.exists():
        raise FileExistsError("Z43 run already started")
    if args.smoke:
        from z43_test import fixture
        read_market = lambda phase: fixture(397 if phase == "train" else 90)
    else:
        read_market = load
    market = read_market("train")
    journal = Journal(folder, len(market.ready), args.smoke)
    scores, frozen, history = walk_forward(market, journal)
    if set(frozen) != set(GRID):
        raise ValueError("missing frozen model")
    train = evaluate(market, scores, "train", FIRST, journal)
    frozen_models = {name: asdict(model) for name, model in frozen.items()}
    frozen_blob = json.dumps(frozen_models, default=lambda values: values.tolist(),
                             allow_nan=False, sort_keys=True).encode()
    atomic(folder / "frozen_models.json", frozen_blob)
    atomic(folder / "train_final.json", encode(dict(train=train, history=history, audit=market.audit,
                                                   model_sha=digest(frozen_blob))))
    early = read_market("early")
    preds = {name: np.where(early.ready[..., None], model.predict(early.values), np.nan)
             for name, model in frozen.items()}
    rows = evaluate(early, preds, "early", 1, journal)
    decisions = judge(train, rows)
    if any(row["state"] == TrialState.UNTESTED for row in journal.rows.values()):
        raise ValueError("incomplete evaluation ledger")
    summary = dict(early=rows, decisions=decisions, audit=early.audit, g_pass=0,
                   **journal.ledger.summary())
    atomic(folder / "result.json", encode(summary))
    print(encode(dict(cells=len(journal.rows), candidates=sum(r["train_candidate"] for r in decisions),
                      confirmed=sum(r["confirmed"] for r in decisions), g_pass=0)).decode())


if __name__ == "__main__":
    main()
