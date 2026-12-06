"""Shared exploratory harness for US ETF families (TRAIN <= 2018-10-26, 11 approved ETFs).

Reuses the engine of the frozen lane_t_us_etf.py (next-open fill, 10bp/20bp/1-bar-delay paths,
flatness/edge/bear checks). A family is a Plugin: axes + a causal weights function.
EXPLORATORY: every cell counts toward the denominator; results are candidate triage, not proof.

  usage: hx_us.py --out new.json [--only name,name] [--module mod1,mod2]
"""
from __future__ import annotations
import argparse, importlib, json, os, sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "aws_sprint"))
import lane_t_us_etf as L  # frozen engine; imported, never edited

SYMBOLS = L.SYMBOLS
IDX = {s: i for i, s in enumerate(SYMBOLS)}
ROOT = Path(os.environ.get("TRADING_DATA_DIR", "")) / "aws_sprint/t/raw"


def vec(**alloc: float) -> np.ndarray:
    w = np.zeros(len(SYMBOLS))
    for k, v in alloc.items():
        w[IDX[k]] = v
    if not np.isclose(w.sum(), 1.0):
        raise ValueError(f"weights must sum to 1: {alloc}")
    return w


@dataclass
class Plugin:
    name: str
    prefix: str
    axes: tuple            # two axes (tuples of values)
    axis_names: tuple
    warmup: int
    step: Callable[[object, object], int]   # (p0,p1) -> rebalance step in sessions
    weights: Callable      # (adj_closes DataFrame, adj_opens, days ndarray, p0, p1) -> (len(days), 11)


def load_panel():
    snap, _ = L.verify_inputs(ROOT)
    frame = L.read_train_panel(snap)
    return L.aligned_prices(frame)


def run_plugins(plugins, panel):
    raw_o, raw_c, adj_o, adj_c, qa = panel
    n = len(adj_c)
    out = {}
    for p in plugins:
        out[p.name] = L.evaluate_family(
            p.prefix, adj_o, adj_c, p.axes, p.axis_names,
            lambda a, b, p=p: np.arange(p.warmup, n - 2, p.step(a, b)),
            lambda days, a, b, p=p: p.weights(adj_c, adj_o, days, a, b),
        )
    return out, qa


def load_plugins(modules: str = "") -> list[Plugin]:
    from plugins_us import PLUGINS as BASE_PLUGINS
    plugins = list(BASE_PLUGINS)
    seen = {p.name for p in plugins}
    for mod_name in [m.strip() for m in modules.split(",") if m.strip()]:
        mod = importlib.import_module(mod_name)
        for p in mod.PLUGINS:
            if p.name in seen:
                raise ValueError(f"duplicate plugin name: {p.name}")
            seen.add(p.name)
            plugins.append(p)
    return plugins


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--module", default="")
    a = ap.parse_args(argv)
    out = L.data_path(a.out)
    if out.exists():
        raise SystemExit("output exists")
    plugins = load_plugins(a.module)
    only = {s.strip() for s in a.only.split(",") if s.strip()}
    sel = [p for p in plugins if not only or p.name in only]
    if only and not sel:
        raise SystemExit(f"no plugins matched --only: {a.only}")
    fams, qa = run_plugins(sel, load_panel())
    cells = sum(f["settings"] for f in fams.values())
    out.write_text(json.dumps({"harness": "hx_us", "scope": "TRAIN_ONLY_NOT_G", "exploratory": True,
                               "cells_counted_in_denominator": cells, "data_quality": qa, "families": fams},
                              allow_nan=False))
    print("families", len(fams), "cells", cells)


if __name__ == "__main__":
    main()
