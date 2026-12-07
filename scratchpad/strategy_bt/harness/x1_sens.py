"""X1 sensitivity check: same fixed rules, with unverified non-crash >=30% close moves removed.

A flagged symbol-day move d (from data1_quality.json) is removed by rescaling that symbol's prices and
settlements from d onward by close[d-1]/close[d], so the counterfactual keeps every later return.
The 2020-03-12 crash is kept: it is a market-wide event, not a single-name artifact. Checks only, no new cells.
"""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent / "orderblock_loop")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import x1_panel as X
import x1_run

CRASH = "2020-03-12"


def remove_unverified_moves(src):
    for name in ("opens", "closes", "mark_closes", "settlements", "highs", "lows"):
        setattr(src, name, np.array(getattr(src, name), dtype=float))
    dates = [str(d.date()) for d in src.dates]
    col = {s: j for j, s in enumerate(src.symbols)}
    events = sorted((d, sym) for sym, v in src.quality["symbols"].items()
                    for d in v["absolute_close_move_ge_30pct_dates"] if d != CRASH)
    removed = []
    for day, sym in events:
        i, j = dates.index(day), col[sym]
        if i == 0 or not src.closes[i - 1, j] > 0:
            continue
        f = src.closes[i - 1, j] / src.closes[i, j]
        src.opens[i:, j] *= f
        src.closes[i:, j] *= f
        src.mark_closes[i:, j] *= f
        src.settlements[i:, :, j] *= f
        src.highs[i:, j] *= f
        src.lows[i:, j] *= f
        removed.append({"symbol": sym, "date": day, "factor": float(f)})
    return src, removed


if __name__ == "__main__":
    original = X.load_source
    log = {}

    def adjusted():
        src, removed = remove_unverified_moves(original())
        log["removed"] = removed
        return src

    X.load_source = adjusted
    x1_run.OUTPUT = "x1_early_sens_20261207.json"
    x1_run.main()
    print("removed moves:", len(log["removed"]), flush=True)
