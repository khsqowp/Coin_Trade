"""Y5 switch experiment: sleeves {K3 candidate, funding-neutral, cash} with X2's regime detectors.

Fixed, pre-declared grid (<= 300 cells, ledger counted), TRAIN-only, TRAIN_ONLY_NOT_G. Sleeve
tapes: K3 and cash follow X2 exactly. The funding-neutral sleeve emits a target on its own
2-day rebalance days and on entry; between rebalances it holds shares, so no drift trades.
Verdict criteria are stated before the run and reported as they fall, including failures.
"""
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import ba2_loaders as B  # noqa: E402
import k3_pilot as kp  # noqa: E402
from k1_kernel import AccountingKernel  # noqa: E402
from k3_evaluate import references  # noqa: E402
from research_paths import create_exclusive_data_file, require_trading_data_dir  # noqa: E402
from rm0_contract import TrialLedger  # noqa: E402
from rm1b_nav import _naive_daily  # noqa: E402
from rm4_position import PositionTarget  # noqa: E402
from rm4_regime_modules import Regime  # noqa: E402
from s1_search import Budget, Recorder  # noqa: E402
from x2_switch import K3_PARAMS, FEES, X2, hold_states, raw_series, half_excess  # noqa: E402
from y5_funding_neutral import ArrayCursorView, STEP, _Adapter, funding_neutral_target  # noqa: E402
from CR3_run import grid  # noqa: E402

BTC = "BTCUSDT"
SLEEVES = ("K3", "FUND", "CASH")
ASSIGNMENTS = tuple((lo, hi) for lo in SLEEVES for hi in SLEEVES if lo != hi)
DETECTORS = (("DD", 60, 0.2), ("DD", 40, 0.3), ("MA", 60, None))
HOLDS = (1, 10)
MAX_CELLS = 300
OUTPUT = "Y5_switch_sleeves_20261208.json"


class Y5Switch(X2):
    def __init__(self, panels, benchmarks, labels, source):
        super().__init__(panels, benchmarks, labels)
        self.source = source
        self.btc_col = list(source.symbols).index(BTC)
        self.rebal = {}

    def _fund(self, sample):
        panel, _ = self.panels[sample]
        n = len(panel.dates) - 1
        arrays = MappingProxyType({"close": self.source.closes[:n], "qvol": self.source.qvol_eff[:n],
                                   "funding": self.source.funding[:n]})
        days = grid(n, STEP)
        adapter = _Adapter("coin_um")
        held, latest = [], {}
        for d in days:
            latest[int(d)] = funding_neutral_target(ArrayCursorView(arrays, int(d)), self.btc_col,
                                                    panel.symbols, adapter,
                                                    mask=panel.eligible[int(d)])
        current = PositionTarget({})
        for d in range(n):
            if d in latest:
                current = latest[d]
            held.append(current)
        self.rebal[sample] = {int(d) for d in days}
        return held

    def sleeves(self, sample):
        out = super().sleeves(sample)
        if "FUND" not in out:
            out["FUND"] = self._fund(sample)
        return out

    def evaluate(self, cell):
        sample = cell.get("sample", "full")
        panel, _ = self.panels[sample]
        lists = self.sleeves(sample)
        n = len(panel.dates) - 1
        if cell["det"] == "none":
            states = [Regime.LOW] * n
            assign = {Regime.LOW: cell["low"]}
        else:
            states = hold_states(self.raw(cell["det"], cell["window"], cell["thr"]), cell["hold"])
            assign = {Regime.LOW: cell["low"], Regime.HIGH: cell["high"]}
        tape, names, prev = {}, [], None
        for d, state in enumerate(states):
            name = "CASH" if state is None else assign[state]
            names.append(name)
            if name != "FUND" or d in self.rebal[sample] or prev != "FUND":
                tape[d] = lists[name][d]
            prev = name
        switches = sum(1 for a, b in zip(names, names[1:]) if a != b)
        kernel = AccountingKernel(panel, FEES, delay_bars=cell.get("delay", 1),
                                  cost_multiplier=cell.get("cost", 1))
        result = kernel.run([tape])
        nav = pd.Series(result.nav[0].copy(), index=_naive_daily(panel.dates))
        nav.iloc[-2] = nav.iloc[-1]
        nav = nav.iloc[:-1]
        score = self.evaluator.score(nav, SimpleNamespace(episodes=result.episodes[:, :1, :]))
        out = {k: v for k, v in score.items() if k not in ("nav", "dates")}
        out["switches"] = switches
        out["sleeve_days"] = {s: names.count(s) for s in SLEEVES}
        out["per_benchmark_excess"] = {k: float(v["excess_cagr"]) for k, v in score["benchmarks"].items()}
        out["drop_year"] = {
            name: {str(y): float(row["log_excess"] - row["excess_by_year"].get(y, 0.0))
                   for y in (2021, 2022)}
            for name, row in score["year_metrics"].items()}
        out["time_halves_vs_alt"] = half_excess(nav, self.benchmarks["ALT_EW"])
        return out


def cells():
    out = [{"det": "none", "window": None, "thr": None, "hold": None, "low": s, "high": s,
            "sample": "full", "cost": 1, "delay": 1} for s in SLEEVES + ("BTC",)]
    for (kind, w, t), hold, (lo, hi) in ((d, h, a) for d in DETECTORS for h in HOLDS for a in ASSIGNMENTS):
        out.append({"det": kind, "window": w, "thr": t, "hold": hold, "low": lo, "high": hi,
                    "sample": "full", "cost": 1, "delay": 1})
    stress = [{**c, "cost": 2} for c in out] + [{**c, "delay": 2} for c in out]
    diag = [{**c, "sample": s} for c in out[:3] + [out[len(SLEEVES) + 1]]
            for s in ("symbol_0", "symbol_1")]
    return out + stress + diag


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if Path.cwd() != HERE.parents[2]:
        raise RuntimeError("run from repository root")
    if (root / OUTPUT).exists():
        raise FileExistsError(OUTPUT)
    panels, provenance, halves = kp.data_for("coin")
    benches, labels, _ = references("coin")
    source = B.load_coin_universe("with_delisted")
    x = Y5Switch(panels, benches, labels, source)
    recorder = Recorder(x.evaluate, ledger=TrialLedger(), budget=Budget(max_cells=MAX_CELLS))
    grid_cells = cells()
    rows = [{"cell": c, "record": recorder(c)} for c in grid_cells]
    summary = {"cells": len(rows), "cells_counted": recorder.cells}
    result = {"status": "TRAIN_ONLY_NOT_G", "provenance": provenance, "halves_symbols": halves,
              "k3_params": K3_PARAMS, "fees": FEES, "grid": {"detectors": DETECTORS, "holds": HOLDS,
                                                             "assignments": ASSIGNMENTS},
              "summary": summary, "ledger": recorder.ledger.summary(),
              "cells_counted_in_denominator": recorder.cells, "rows": rows}
    raw = (json.dumps(result, indent=2, allow_nan=False, default=lambda v: v.item()) + "\n").encode()
    with os.fdopen(create_exclusive_data_file(root / OUTPUT), "wb") as stream:
        stream.write(raw)
    print(OUTPUT, recorder.cells, flush=True)


if __name__ == "__main__":
    main()
