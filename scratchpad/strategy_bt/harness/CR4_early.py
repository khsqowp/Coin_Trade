"""Run the fixed IR1 funding rule against CR3's bounded early UM input."""
import json

import numpy as np
import pandas as pd

from CR4_diagnostics import performance
from CR4_inputs import BASE, funding_inputs
from CR4_run import benchmark, evaluate, nulls, score_orders
from CR3_early import load_early
from ir1_data import write_new


def convert(dynamic):
    p = dynamic.panel
    dates = p.dates[:-1]
    expected = pd.date_range("2020-01-01", "2020-10-31", tz="UTC")
    if not dates.equals(expected):
        raise ValueError("Unexpected early UM dates")
    tradable = dynamic.tradable[:-1]
    close = np.where(tradable, p.closes[:-1], np.nan)
    opening = np.where(tradable, p.opens[:-1], np.nan)
    terminal = np.zeros_like(close)
    for j, day in enumerate(dynamic.delist_day):
        if day is not None and 0 <= day < len(dates):
            terminal[day, j] = 1
    return dict(open=opening, close=close, volume=p.qvol_eff, rate=p.funding,
                mid_cash=p.settlements[:-1, 0], day_cash=p.settlements[:-1, 1:].sum(axis=1),
                delist=terminal)


def main():
    dynamic, hashes = load_early()
    panel = convert(dynamic)
    btc = dynamic.panel.symbols.index("BTCUSDT")
    inputs = funding_inputs(panel, btc, BASE)
    schedule = np.arange(0, len(panel["close"]) - 1, 2)
    weights = score_orders(inputs, schedule, BASE)
    ret = evaluate(panel, schedule, weights)[0]
    market = benchmark(panel, schedule, inputs[2])
    result = {"cells_counted_in_denominator": 1, "strategy": performance(ret),
              "market": performance(market), "sources": hashes,
              "orders": int(np.isfinite(weights).any(axis=1).sum()),
              "dates": ["2020-01-01", "2020-10-31"], "symbols": dynamic.panel.symbols,
              "terminal_exits": int(panel["delist"].sum()),
              "circular": nulls(panel, inputs, schedule, BASE, ret, False),
              "random": nulls(panel, inputs, schedule, BASE, ret, True)}
    write_new("CR4_early_20261206.json", lambda fh: fh.write(
        (json.dumps(result, allow_nan=False, indent=2) + "\n").encode()))
    print(result, flush=True)


if __name__ == "__main__":
    main()
