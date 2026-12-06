"""Shared exploratory harness for US ETF families (TRAIN <= 2018-10-26, 11 approved ETFs).

Reuses the engine of the frozen lane_t_us_etf.py (next-open fill, 10bp/20bp/1-bar-delay paths,
flatness/edge/bear checks). A family is a Plugin: axes + a causal weights function.
EXPLORATORY: every cell counts toward the denominator; results are candidate triage, not proof.

  usage: hx_us.py --out new.json [--only name,name]
"""
from __future__ import annotations
import argparse, json, os, sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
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


def main(argv=None):
    from plugins_us import PLUGINS
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    if a.out.exists():
        raise SystemExit("output exists")
    sel = [p for p in PLUGINS if not a.only or p.name in a.only.split(",")]
    fams, qa = run_plugins(sel, load_panel())
    cells = sum(f["settings"] for f in fams.values())
    a.out.write_text(json.dumps({"harness": "hx_us", "scope": "TRAIN_ONLY_NOT_G", "exploratory": True,
                                 "cells_counted_in_denominator": cells, "data_quality": qa, "families": fams},
                                allow_nan=False))
    print("families", len(fams), "cells", cells)


if __name__ == "__main__":
    main()
