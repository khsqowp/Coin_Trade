"""K3 coin and US pilot. Uses pinned TRAIN inputs and writes one exclusive JSON."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import shutil

import numpy as np
import pandas as pd

from ba2_loaders import load_coin_universe, load_us_etf_universe
from k1_kernel import AccountingKernel
from k1_view import Panel
from k2_compose import build_registry, make_node
from k3_evaluate import Evaluator, references
from k3_exec import Views
from k3_hash import cell_identity, source_hash
from research_paths import create_exclusive_data_file, require_trading_data_dir
from rm0_contract import ParamAxis, Scenario, TrialLedger
from rm3_registry import Component, Versions
from s1_ablation import ablate
from s1_search import Budget, BudgetExhausted, Recorder, cell_id, staged_search

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
AXES = {"lookback": ParamAxis(10, 50, 10, int), "threshold": ParamAxis(-1., 1., .5, float)}
COARSE_AXES = {name: replace(axis, step=2 * axis.step) for name, axis in AXES.items()}
MODULES = {"coin": {"funding": "Indicator", "atr_stop": "Stop"},
           "us": {"ma_ratio": "Indicator", "inverse_vol": "Sizing"}}
WINDOWS = {"coin": ("2020-11-01", "2023-11-01"), "us": ("2004-11-18", "2018-10-26")}
FEES = {"coin": (.0006, .0006), "us": (.001, .001)}
OUTPUT = "k3_pilot_20261207.json"


def tree_factory(market):
    _, handles = build_registry()

    def node(name, params, **children):
        return make_node(handles[f"k2_{name}"], params, tuple(sorted(children.items())))

    def tree(cell):
        modules = set(cell.get("modules", MODULES[market]))
        score = node("momentum", {"lookback": cell["lookback"], "sign": 1})
        if "funding" in modules:
            other = node("funding_level", {"sign": -1})
        elif "ma_ratio" in modules:
            other = node("ma_ratio", {"window": 50, "sign": 1})
        else:
            other = None
        if other is not None:
            score = node("condition_combiner", {"mode": 0}, c0=score, c1=other)
        entry = node("entry_threshold", {"threshold": cell["threshold"]}, score=score)
        edges = {"score": score, "entry": entry}
        if "atr_stop" in modules:
            atr = node("atr_pct", {"window": 15, "sign": 1})
            edges["exit"] = node("stop_atr", {"mult": 2.}, atr=atr)
        if "inverse_vol" in modules:
            edges["vol"] = node("volatility", {"window": 20, "sign": 1})
        return node("sizing_topk", {"k": 3, "mode": int("vol" in edges)}, **edges)
    return tree


def coin_inputs(source):
    tradable = source.tradable.copy()
    eligible = np.vstack([source.eligible, np.zeros(source.n_symbols, dtype=bool)])
    retire = np.zeros_like(tradable)
    observed_open = np.where(tradable, source.opens, np.nan)
    observed_close = np.where(tradable, source.closes, np.nan)
    if any(np.any(~np.isfinite(a[tradable]) | (a[tradable] <= 0))
           for a in (observed_open, observed_close)):
        raise ValueError("invalid executable coin prices")
    # The frozen loader leaves pre-listing marks NaN. Those columns cannot hold shares.
    closes = pd.DataFrame(np.where(tradable, observed_close, source.mark_closes))
    closes = closes.where(np.isfinite(closes) & (closes > 0)).ffill().fillna(1.).to_numpy()
    previous_close = np.vstack((np.ones(source.n_symbols), closes[:-1]))
    opens = np.where(tradable, observed_open, previous_close)
    settlements = source.settlements.copy()
    for col, day in enumerate(source.delist_day):
        if day is not None and day + 1 < len(opens):
            retire[day + 1, col] = True
            tradable[day + 1:, col] = eligible[day + 1:, col] = False
            opens[day + 1, col] = closes[day, col]
            settlements[day + 1:, :, col] = 0.
    panel = Panel("coin_um", source.dates, source.symbols, opens, closes,
                  settlements, tradable, eligible, retire)
    fields = {}
    for key in ("high", "low", "funding"):
        values = getattr(source, {"high": "highs", "low": "lows"}.get(key, key))
        fields[key] = np.vstack([np.where(source.tradable[:-1], values, np.nan),
                                 np.full(source.n_symbols, np.nan)])
    return panel, fields


def us_inputs(source):
    opens, closes = source.adj_opens.to_numpy(), source.adj_closes.to_numpy()
    mask = np.ones(opens.shape, bool)
    return Panel("us_equity", source.dates, source.symbols, opens, closes,
                 np.zeros((len(opens), 3, len(source.symbols))), mask, mask, ~mask), {}


def data_for(market):
    source = load_coin_universe("with_delisted") if market == "coin" else load_us_etf_universe()
    panel, fields = coin_inputs(source) if market == "coin" else us_inputs(source)
    if tuple(str(panel.dates[i].date()) for i in (0, -1)) != WINDOWS[market]:
        raise ValueError("unexpected pilot window")
    if market == "coin":
        # Signal inputs must exclude unobserved closes, even if accounting can mark them.
        fields["signal_close"] = np.where(panel.tradable, source.closes, np.nan)
    rng = np.random.default_rng(20261207)
    columns = rng.permutation(len(panel.symbols))
    panels = {"full": (panel, Views(panel, fields))}
    for index, half in enumerate(np.array_split(columns, 2)):
        keep = np.isin(np.arange(len(columns)), half)
        part = replace(panel, eligible=panel.eligible & keep)
        panels[f"symbol_{index}"] = part, Views(part, fields)
    return panels, source.provenance, [[panel.symbols[i] for i in half]
                                       for half in np.array_split(columns, 2)]


class IdentityLedger(TrialLedger):
    """Keep S1's parameter cache while recording RM3 v2.1 identities in the ledger."""

    def __init__(self):
        super().__init__()
        self.identities = {}
        self.rows = {}
        self.records = {}

    def admit(self, key):
        return super().admit(self.identities[key].v21)

    def update(self, record):
        identity = self.identities[record.cell_id]
        record = replace(record, cell_id=identity.v21)
        super().update(record)
        self.records[identity.v21] = record
        self.rows[identity.v21] = {"v2": identity.v2, "state": record.state.value,
                                   "failure_codes": [code.value for code in record.failure_codes]}


def fingerprint(panel, views, benchmarks, start, stop):
    digest = sha256(repr((panel.symbols, start, stop)).encode())
    for field in (panel.dates.asi8, panel.opens, panel.closes, panel.settlements,
                  panel.tradable, panel.eligible, panel.retire, np.array([panel.haircut]),
                  *views.values.values()):
        digest.update(field.tobytes())
    for name, nav in sorted(benchmarks.items()):
        digest.update(name.encode())
        digest.update(nav.index.asi8.tobytes())
        digest.update(nav.to_numpy().tobytes())
    return digest.hexdigest()


class PilotRecorder(Recorder):
    def __init__(self, evaluator, versions):
        super().__init__(self._evaluate, ledger=IdentityLedger(), budget=Budget(max_cells=2000))
        self.evaluator = evaluator
        self.versions = versions
        self.sources = {}
        self.fingerprints = {}
        self.cells_by_id = {}

    def _evaluate(self, cell):
        try:
            return self.evaluator(cell)
        except Exception as exc:
            return {"excess_vs_benchmark": None, "error": type(exc).__name__,
                    "error_detail": str(exc)}

    def __call__(self, cell):
        cell = dict(cell)
        if any(cell[name] not in axis.values() for name, axis in AXES.items()):
            raise ValueError("cell is outside the declared K3 grid")
        cell["modules"] = sorted(cell.get("modules", MODULES[self.evaluator.market]))
        key = cell_id(cell)
        if key not in self.ledger.identities:
            if self.cells >= self.budget.max_cells:
                raise BudgetExhausted("cells")
            sample = cell.get("sample", "full")
            if sample not in self.fingerprints:
                panel, views, start, end = self.evaluator.segment(cell)
                self.fingerprints[sample] = fingerprint(panel, views, self.evaluator.benchmarks, start, end)
            scenario = Scenario(self.versions.cost.name, cell.get("cost", 1), cell.get("delay", 1))
            identity = cell_identity(self.evaluator.tree_for(cell), ROOT, self.fingerprints[sample],
                                     scenario, self.versions, self.sources)
            self.ledger.identities[key] = identity
            self.cells_by_id[identity.v21] = cell
        return super().__call__(cell)

    def rows(self):
        for key, cell in self.cells_by_id.items():
            result = self.cache[cell_id(cell)]
            yield {"v21": key, "cell": cell, **self.ledger.rows[key],
                   "excess_vs_benchmark": result.get("excess_vs_benchmark"),
                   "error": result.get("error"), "error_detail": result.get("error_detail")}


def failure_counts(rows):
    return {
        "ledger_failure_counts": dict(Counter(code for row in rows for code in row["failure_codes"])),
        "execution_failure_counts": dict(Counter(
            f"{row['error']}: {row['error_detail']}" for row in rows if row["error"])),
    }


def axis_manifest(market):
    return {**{name: list(axis.values()) for name, axis in AXES.items()},
            **{module: [False, True] for module in sorted(MODULES[market])}}


def axis_hash(market):
    payload = json.dumps(axis_manifest(market), sort_keys=True, separators=(",", ":"))
    return sha256(payload.encode()).hexdigest()


def null_test(evaluator, cell, chunk=50):
    nav, tape, _ = evaluator.run(cell)
    panel, _, _, end = evaluator.segment(cell)
    first, last = min(tape), max(tape)
    targets = np.stack([tape[day] for day in range(first, last + 1)])
    if len(targets) <= 1000:
        return {"status": "INSUFFICIENT_DISTINCT_SHIFTS", "paths": 0}
    shifts = np.random.default_rng(8127).choice(np.arange(1, len(targets)), 1000, replace=False)
    common = nav.index.intersection(evaluator.benchmarks[evaluator.primary].index)
    left, right = (int(np.flatnonzero(panel.dates.strftime("%Y-%m-%d") == str(common[i].date()))[0])
                   for i in (0, -1))
    if evaluator.market == "coin":
        right = end
    observed = float(np.log(nav.loc[common[-1]] / nav.loc[common[0]]))
    selector = np.arange(len(targets))[:, None]
    outcomes = []
    kernel = AccountingKernel(panel, evaluator.fees)
    for start in range(0, len(shifts), chunk):
        shifted = targets[(selector - shifts[start:start + chunk]) % len(targets)]
        orders = {day + 1: list(enumerate(shifted[i] * panel.eligible[day]))
                  for i, day in enumerate(range(first, last + 1))}
        comparison = kernel._execute(orders, shifted.shape[1], evaluator.fees).nav
        outcomes.extend(np.log(comparison[:, right] / comparison[:, left]))
    valid = np.asarray(outcomes)
    if not np.isfinite(valid).all():
        raise ArithmeticError("unscored circular shift")
    return {"status": "SCORED_FIXED_TARGET_PLACEBO", "paths": len(valid),
            "distinct_offsets": len(set(shifts)), "p_return": float((1 + (valid >= observed).sum())
                                                                   / (1 + len(valid))),
            "observed_log_return": observed, "null_p95_log_return": float(np.quantile(valid, .95))}


def versions_for(market):
    return Versions(
        Component("k1+k3-closed-loop", source_hash(HERE / "k3_exec.py", ROOT)),
        Component("rm1+rm1b", source_hash(HERE / "k3_evaluate.py", ROOT)),
        Component(f"{market}-{FEES[market]}", "1"),
        Component(f"k3-train-only/axes-sha256:{axis_hash(market)}",
                  source_hash(HERE / "k3_pilot.py", ROOT)))


def summarize_candidate(evaluator, recorder, params):
    base = recorder(params)
    diagnostics = {
        "cost_2x": recorder({**params, "cost": 2}),
        "delay_1bar": recorder({**params, "delay": 2}),
        **{sample: recorder({**params, "sample": sample})
           for sample in ("time_early", "time_late", "symbol_0", "symbol_1")},
    }
    removal = ablate(MODULES[evaluator.market], lambda cell: recorder({**params, **cell}),
                     tolerance=.005)
    return {"params": params, "base": base, "diagnostics": diagnostics, "ablation": removal,
            "circular_null": null_test(evaluator, params)}


def run_market(market):
    panels, provenance, halves = data_for(market)
    benches, labels, primary = references(market)
    print(f"{market}: verified TRAIN inputs, {len(panels['full'][0].symbols)} symbols", flush=True)
    evaluator = Evaluator(market, panels, benches, labels, primary, tree_factory(market),
                          FEES[market], start=253 if market == "us" else 0)
    versions = versions_for(market)
    recorder = PilotRecorder(evaluator, versions)
    search = staged_search(COARSE_AXES, recorder, divisors=(1, 2), max_seeds=1, min_excess=1e-12)
    print(f"{market}: search {search['status']}, {recorder.cells} cells", flush=True)
    ranked = [(recorder(cell)["excess_vs_benchmark"], cell)
              for cell in ({name: value for name, value in zip(COARSE_AXES, pair)}
              for pair in product(*(axis.values() for axis in COARSE_AXES.values())))]
    ranked = sorted((item for item in ranked if item[0] is not None), key=lambda item: -item[0])
    plateaus = search["final_plateaus"]
    params = plateaus[0]["params"] if plateaus else (ranked[0][1] if ranked else None)
    candidate = summarize_candidate(evaluator, recorder, params) if params is not None else None
    rows = list(recorder.rows())
    return {"status": "TRAIN_ONLY_NOT_G", "market": market, "provenance": provenance,
            "axes": axis_manifest(market), "axes_sha256": axis_hash(market),
            "versions": {key: vars(value) for key, value in vars(versions).items()},
            "symbol_halves": halves, "search": search, "candidate": candidate,
            "diagnostic_only": not bool(plateaus), **recorder.ledger.summary(),
            **failure_counts(rows), "cells": rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--market", choices=("both", "coin", "us"), default="both")
    args = parser.parse_args()
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if Path.cwd() != ROOT or min(shutil.disk_usage(p).free for p in (root, ROOT)) < 40 * 1024**3:
        raise RuntimeError("pilot requires repository cwd and 40 GiB free")
    output = OUTPUT if args.market == "both" else f"k3_pilot_{args.market}_20261207.json"
    if (root / output).exists():
        raise FileExistsError(output)
    markets = ("coin", "us") if args.market == "both" else (args.market,)
    with ProcessPoolExecutor(max_workers=len(markets)) as workers:
        results = dict(zip(markets, workers.map(run_market, markets)))
    result = {"status": "TRAIN_ONLY_NOT_G", "markets": results, "kr_train_cutoff": "2018-10-26",
              "cells_counted_in_denominator": sum(r["cells_counted_in_denominator"]
                                                  for r in results.values())}
    raw = (json.dumps(result, indent=2, allow_nan=False, default=lambda value: value.item()) + "\n").encode()
    with os.fdopen(create_exclusive_data_file(Path(output)), "wb") as stream:
        stream.write(raw)
    print(output, sha256(raw).hexdigest(), result["cells_counted_in_denominator"], flush=True)


if __name__ == "__main__":
    main()
