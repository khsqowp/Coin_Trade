"""X2 regime-switch exploration on coin TRAIN. Status TRAIN_ONLY_NOT_G, exploration only.

Defined before any evaluation:
- detectors: RM4 MovingAverage / Volatility / Drawdown on BTC closes, with longer windows than
  their declared 3-7 axes (declared axes are too short for daily regimes; disclosed in report).
- causal: decision d reads BTC closes at rows < d only (data <= d-1).
- min-hold filter: a regime change is accepted only if >= hold bars since the last accepted change.
- sleeves: K3 candidate target tape (k3_pilot tree via k3_evaluate.Evaluator), BTC buy-and-hold, cash.
  Funding-2d neutral is NOT a kernel sleeve (parity not attempted); stored NAV is diagnostic only.
- execution: K1 AccountingKernel, next-open fills, 6bp per side. Stress = 2x cost or +1 bar delay.
  Stress reruns use the base-scenario sleeve tapes (closed-loop K3 stops are not re-simulated).
"""
import json
import os
import sys
from dataclasses import dataclass  # noqa: F401  (kept for report parity with harness style)
from itertools import product
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import k3_pilot as kp  # read-only import of frozen K3 pilot inputs
from k1_kernel import AccountingKernel
from k1_view import CausalView
from k3_evaluate import Evaluator, references
from research_paths import create_exclusive_data_file, require_trading_data_dir
from rm0_contract import TrialLedger
from rm1b_nav import _naive_daily
from rm4_position import PositionTarget
from rm4_regime_modules import Drawdown, MovingAverage, Regime, Volatility
from s1_search import Budget, Recorder

FEES = kp.FEES["coin"]
K3_PARAMS = {"lookback": 40, "threshold": -0.5}
BTC = "BTCUSDT"
SLEEVES = ("K3", "CASH", "BTC")
ASSIGNMENTS = tuple((lo, hi) for lo, hi in product(SLEEVES, repeat=2) if lo != hi)
WINDOWS = {"MA": (10, 20, 40, 60), "VOL": (10, 20, 40, 60), "DD": (20, 40, 60, 120)}
THRESHOLDS = {"MA": (None,), "VOL": (0.02, 0.03, 0.04), "DD": (0.1, 0.2, 0.3)}
HOLDS = (1, 10, 30)
MAX_CELLS = 2000
OUTPUT = "x2_switch_20261207.json"
EMPTY = PositionTarget({})
DETECTORS = {"MA": MovingAverage(), "VOL": Volatility(), "DD": Drawdown()}


def detector_configs():
    return [(kind, w, t) for kind in WINDOWS for w in WINDOWS[kind] for t in THRESHOLDS[kind]]


def raw_series(closes, kind, window, thr, n, leak=0):
    """Regime at decision d from closes[:d]. leak=1 is a deliberate mutation (uses close d)."""
    params = {"window": window} if thr is None else {"window": window, "threshold": thr}
    need = window + 1 if kind == "VOL" else window
    out = []
    for d in range(n):
        if d < need:
            out.append(None)
            continue
        view = CausalView((), (), MappingProxyType({"close": np.asarray(closes[:d + leak], float)}))
        out.append(DETECTORS[kind].evaluate(view, params, {}))
    return out


def hold_states(raw, hold):
    """Min-hold filter: accept a changed regime only after `hold` bars since the last accepted change."""
    out, cur, last = [], None, None
    for d, regime in enumerate(raw):
        if regime is None:
            out.append(None)
            continue
        if cur is None:
            cur, last = regime, d
        elif regime != cur and d - last >= hold:
            cur, last = regime, d
        out.append(cur)
    return out


def base_cells():
    cells = [{"det": "none", "window": None, "thr": None, "hold": None,
              "low": s, "high": s, "cost": 1, "delay": 1} for s in SLEEVES]
    for (kind, w, t), hold, (lo, hi) in product(detector_configs(), HOLDS, ASSIGNMENTS):
        cells.append({"det": kind, "window": w, "thr": t, "hold": hold,
                      "low": lo, "high": hi, "cost": 1, "delay": 1})
    return cells


def cell_key(cell):
    return tuple(cell.get(k) for k in ("det", "window", "thr", "hold", "low", "high", "sample", "cost", "delay"))


class X2:
    def __init__(self, panels, benchmarks, labels):
        self.panels = panels
        self.benchmarks = benchmarks
        self.evaluator = Evaluator("coin", panels, benchmarks, labels, "BTC",
                                   kp.tree_factory("coin"), FEES, start=0)
        self.regime_closes = panels["full"][1].values["close"][:, panels["full"][0].symbols.index(BTC)]
        self.sleeve_cache = {}
        self.raw_cache = {}
        self.navs = {}
        self.k3_parity = {}

    def sleeves(self, sample):
        if sample not in self.sleeve_cache:
            panel, _ = self.panels[sample]
            n = len(panel.dates) - 1
            _, tape, _ = self.evaluator.run({**K3_PARAMS, "sample": sample})
            k3 = [EMPTY if tape.get(d) is None else PositionTarget(
                {s: float(x) for s, x in zip(panel.symbols, tape[d]) if x != 0}) for d in range(n)]
            col = panel.symbols.index(BTC)
            btc = [PositionTarget({BTC: 1.0}) if panel.eligible[d, col] and panel.tradable[d, col]
                   else EMPTY for d in range(n)]
            self.sleeve_cache[sample] = {"K3": k3, "BTC": btc, "CASH": [EMPTY] * n}
        return self.sleeve_cache[sample]

    def raw(self, kind, window, thr):
        key = (kind, window, thr)
        if key not in self.raw_cache:
            self.raw_cache[key] = raw_series(self.regime_closes, kind, window, thr,
                                             len(self.regime_closes) - 1)
        return self.raw_cache[key]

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
        tape, names = {}, []
        for d, state in enumerate(states):
            name = "CASH" if state is None else assign[state]
            names.append(name)
            tape[d] = lists[name][d]
        switches = sum(1 for a, b in zip(names, names[1:]) if a != b)
        kernel = AccountingKernel(panel, FEES, delay_bars=cell.get("delay", 1),
                                  cost_multiplier=cell.get("cost", 1))
        result = kernel.run([tape])
        nav = pd.Series(result.nav[0].copy(), index=_naive_daily(panel.dates))
        nav.iloc[-2] = nav.iloc[-1]  # same synthetic 2023-11-01 liquidation as Evaluator.run
        nav = nav.iloc[:-1]
        score = self.evaluator.score(nav, SimpleNamespace(episodes=result.episodes[:, :1, :]))
        self.navs[cell_key(cell)] = nav
        out = {k: v for k, v in score.items() if k not in ("nav", "dates")}
        out["switches"] = switches
        out["sleeve_days"] = {s: names.count(s) for s in SLEEVES}
        out["drop_year"] = {
            name: {str(y): float(row["log_excess"] - row["excess_by_year"].get(y, 0.0))
                   for y in (2021, 2022)}
            for name, row in score["year_metrics"].items()}
        out["time_halves_vs_alt"] = half_excess(nav, self.benchmarks["ALT_EW"])
        return out


def half_excess(nav, bench):
    common = nav.index.intersection(bench.index)
    s, b = nav.loc[common], bench.loc[common]
    mid = len(common) // 2
    result = {}
    for label, part in (("early", slice(0, mid)), ("late", slice(mid, None))):
        ss, bb = s.iloc[part], b.iloc[part]
        result[label] = float(np.log(ss.iloc[-1] / ss.iloc[0]) - np.log(bb.iloc[-1] / bb.iloc[0]))
    return result


def excess(rec):
    if not rec or rec.get("excess_vs_benchmark") is None:
        return None
    return rec["excess_vs_benchmark"]


def base_key(det, window, thr, hold, low, high):
    return {"det": det, "window": window, "thr": thr, "hold": hold, "low": low, "high": high,
            "cost": 1, "delay": 1}


def neighbor_cells(cell):
    kind, w, t, h = cell["det"], cell["window"], cell["thr"], cell["hold"]
    ws, ts = WINDOWS[kind], THRESHOLDS[kind]
    out = []
    for dw in (-1, 1):
        if 0 <= ws.index(w) + dw < len(ws):
            out.append((kind, ws[ws.index(w) + dw], t, h))
    if t is not None:
        for dt in (-1, 1):
            if 0 <= ts.index(t) + dt < len(ts):
                out.append((kind, w, ts[ts.index(t) + dt], h))
    for dh in (-1, 1):
        if 0 <= HOLDS.index(h) + dh < len(HOLDS):
            out.append((kind, w, t, HOLDS[HOLDS.index(h) + dh]))
    return [base_key(k, ww, tt, hh, cell["low"], cell["high"]) for k, ww, tt, hh in out]


def retention(recorder, cell):
    """Share of grid neighbors keeping at least half of a positive center's min excess."""
    center = excess(recorder(cell))
    if center is None or center <= 0:
        return None
    values = [excess(recorder(c)) for c in neighbor_cells(cell)]
    values = [v for v in values if v is not None]
    return float(np.mean([v >= 0.5 * center for v in values])) if values else None


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if Path.cwd() != HERE.parents[2]:
        raise RuntimeError("run from repository root")
    if (root / OUTPUT).exists():
        raise FileExistsError(OUTPUT)
    panels, provenance, halves = kp.data_for("coin")
    benches, labels, _ = references("coin")
    x2 = X2(panels, benches, labels)
    recorder = Recorder(x2.evaluate, ledger=TrialLedger(), budget=Budget(max_cells=MAX_CELLS))
    base = base_cells()
    for cell in base:
        recorder(cell)
    for cell in base:
        recorder({**cell, "cost": 2})
        recorder({**cell, "delay": 2})
    detector_base = [c for c in base if c["det"] != "none"]
    top = max(detector_base, key=lambda c: excess(recorder(c)) if excess(recorder(c)) is not None else -np.inf)
    static_k3 = base[0]
    diagnostics = []
    for sample in ("symbol_0", "symbol_1"):
        for cell in (top, static_k3):
            diagnostics.append({**cell, "sample": sample})
            recorder(diagnostics[-1])
    k3_nav = x2.navs[cell_key(static_k3)]
    ref_nav, _, _ = x2.evaluator.run({**K3_PARAMS})
    common = k3_nav.index.intersection(ref_nav.index)
    parity = {"static_k3_excess_kernel": excess(recorder(static_k3)),
              "max_abs_nav_diff_vs_execute": float(np.max(np.abs(k3_nav.loc[common] - ref_nav.loc[common]))),
              "final_nav_kernel": float(k3_nav.iloc[-1]), "final_nav_execute": float(ref_nav.iloc[-1])}
    ranked = sorted(((excess(recorder(c)), c) for c in detector_base if excess(recorder(c)) is not None),
                    key=lambda item: -item[0])
    summary = {
        "detector_cells": len(detector_base),
        "detector_cells_positive_min_excess": sum(1 for v, _ in ranked if v > 0),
        "top_by_min_excess": [{"excess": v, "cell": c} for v, c in ranked[:5]],
        "static_references_excess": {s: excess(recorder(base[i])) for i, s in enumerate(SLEEVES)},
        "neighbor_retention": {f"{c['det']}|{c['window']}|{c['thr']}|{c['hold']}|{c['low']}>{c['high']}":
                               retention(recorder, c) for _, c in ranked[:10]},
    }
    rows = [{"cell": c, "record": recorder(c)} for c in base + diagnostics]
    rows += [{"cell": {**c, "cost": 2}, "record": recorder({**c, "cost": 2})} for c in base]
    rows += [{"cell": {**c, "delay": 2}, "record": recorder({**c, "delay": 2})} for c in base]
    result = {"status": "TRAIN_ONLY_NOT_G", "provenance": provenance, "halves_symbols": halves,
              "window": ["2020-11-01", "2023-11-01"], "fees": FEES, "k3_params": K3_PARAMS,
              "search": {"detector_configs": detector_configs(), "holds": HOLDS,
                         "assignments": ASSIGNMENTS, "base_cells": len(base),
                         "stress": "2x cost and +1 bar delay for every base cell",
                         "diagnostics": "top base cell and static K3 on symbol halves"},
              "parity": parity, "summary": summary,
              "ledger": recorder.ledger.summary(), "cells_counted_in_denominator": recorder.cells,
              "cells": rows}
    raw = (json.dumps(result, indent=2, allow_nan=False, default=lambda v: v.item()) + "\n").encode()
    with os.fdopen(create_exclusive_data_file(root / OUTPUT), "wb") as stream:
        stream.write(raw)
    print(OUTPUT, recorder.cells, json.dumps(summary["static_references_excess"]), flush=True)


if __name__ == "__main__":
    main()
