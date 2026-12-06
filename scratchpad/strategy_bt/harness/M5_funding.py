"""Follow up on the M5 post-settlement funding reversal after the first scan."""
import argparse
import json

import numpy as np

from h5_coin_core import sample_shifts
from M5_data import data_path, load_panel
from M5_plugins import episodes, features, plugins
from M5_run import EpisodeNull, SCENARIOS, SEED, evaluate, null_test, refs, shifted_episodes
import hx_coin as H

FAMILY = "funding_release_fade"


def clock_matched_null(engine, exercise, observed, bars_per_day):
    days, remainder = divmod(engine.final, bars_per_day)
    if remainder or days <= 1000:
        raise ValueError("clock-matched null requires at least 1,001 full UTC days")
    shifts, _ = sample_shifts(days, 1000, SEED)
    fee = SCENARIOS["base"][0]
    values = np.array([engine.net(*shifted_episodes(
        *exercise, 0, engine.final, shift * bars_per_day), fee) for shift in shifts])
    return {"draws": len(values), "seed": SEED,
            "p": float((1 + np.count_nonzero(values >= observed)) / (len(values) + 1)),
            "net_p95": float(np.quantile(values, .95)), "null_net_returns": values.tolist()}


def stress_survivors():
    source = data_path("M5_60m_20261206.json")
    base = json.loads(source.read_text())
    cells = base["families"][FAMILY]["cells"]
    survivors = [r for r in cells if r["id"] == base["families"][FAMILY]["winner"]
                 or (r["cost_2x"]["net_return"] > 0 and r["delay_1bar"]["net_return"] > 0)]
    if not survivors:
        return []
    panel, oi = load_panel(60)
    feature = features(panel.signal_frame(), oi, 1)
    plugin, = plugins(60, (FAMILY,))
    engine = EpisodeNull(panel)
    results = []
    for row in survivors:
        exercise = episodes(plugin.fn(feature, row["threshold"]), row["hold_hours"])
        observed = row["base"]["net_return"]
        full = row.get("circular_null") or null_test(engine, exercise, observed)
        clock = clock_matched_null(engine, exercise, observed, 24)
        results.append(row | {"circular_null": full, "clock_matched_null": clock})
        print(f"diagnostic M5 60m {row['id']}: random={full['p']:.6f} clock={clock['p']:.6f}", flush=True)
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cost3-diagnostics", action="store_true")
    if ap.parse_args().cost3_diagnostics:
        check_high_cost_cells()
        return
    target = data_path("M5_funding_30m_20261206.json")
    if target.exists():
        raise FileExistsError(target)
    diagnostics = stress_survivors()
    panel, oi = load_panel(30)
    feature = features(panel.signal_frame(), oi, 2)
    plugin, = plugins(30, (FAMILY,))
    family = evaluate(panel, feature, plugin, 30, refs())
    winner = next(r for r in family["cells"] if r["id"] == family["winner"])
    exercise = episodes(plugin.fn(feature, winner["threshold"]), 2 * winner["hold_hours"])
    winner["clock_matched_null"] = clock_matched_null(
        EpisodeNull(panel), exercise, winner["base"]["net_return"], 48)
    count = family["settings"]
    H.lane_s.write_output(target, json.dumps({
        "scope": "TRAIN_ONLY_NOT_G", "bar_minutes": 30, "rows": panel.n_complete,
        "symbols": panel.symbols, "last_open_ms": int(panel.index_ms[-1]),
        "cells_counted_in_denominator": count, "families": {FAMILY: family},
        "prior_cell_null_diagnostics": diagnostics,
    }, allow_nan=False) + "\n")
    print(f"cells={count} sha256={H.lane_s.digest(target)} out={target}", flush=True)


def check_high_cost_cells():
    target = data_path("M5_funding_cost3_null_20261206.json")
    if target.exists():
        raise FileExistsError(target)
    source = json.loads(data_path("M5_funding_30m_20261206.json").read_text())
    panel, oi = load_panel(30)
    feature = features(panel.signal_frame(), oi, 2)
    plugin, = plugins(30, (FAMILY,))
    engine = EpisodeNull(panel)
    results = []
    for row in source["families"][FAMILY]["cells"]:
        if row["cost_3x"]["net_return"] <= 0 or "clock_matched_null" in row:
            continue
        exercise = episodes(plugin.fn(feature, row["threshold"]), 2 * row["hold_hours"])
        observed = row["base"]["net_return"]
        results.append(row | {"circular_null": null_test(engine, exercise, observed),
                              "clock_matched_null": clock_matched_null(engine, exercise, observed, 48)})
    H.lane_s.write_output(target, json.dumps({
        "scope": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": 0, "diagnostics": results,
    }, allow_nan=False) + "\n")
    print(f"diagnostics={len(results)} sha256={H.lane_s.digest(target)} out={target}", flush=True)


if __name__ == "__main__":
    main()
