"""Y1 parity: routed `evaluate_cell_v2` against the frozen legacy engines on synthetic data.

Plugin cells: all 144 BA1/BA2 cells of the synthetic coin fixture, against ba1_panel.evidence and
Execution.run (the frozen BA1 engine). Tree cells: a K2 tree on a synthetic K1 panel, against the
closed-loop NAV from k3_exec.execute. ba3: the K1-level threshold check (k1_parity.ba3_parity), not
routed through evaluate_cell_v2, because ba3 decisions sit inside the legacy loop.
Synthetic data only. The reported NAV is K1's; the legacy NAV is a reference, not the output.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for _path in (HERE, HERE.parent / "aws_sprint"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from y1_route import TOLERANCE, Context, TreeCell, evaluate_cell_v2  # noqa: E402


def assert_routed(actual, expected):
    """Max absolute NAV error, raising when it exceeds the K1 tolerance."""
    actual = np.asarray(actual, dtype=float)
    expected = np.asarray(expected, dtype=float)
    if actual.shape != expected.shape or not np.array_equal(np.isnan(actual), np.isnan(expected)):
        raise AssertionError("routed and legacy NAV shapes or gaps differ")
    error = float(np.nanmax(np.abs(actual - expected), initial=0.))
    if error > TOLERANCE:
        raise AssertionError(f"routed NAV differs from legacy by {error:.3e}")
    return error


def plugin_parity(config, ba1):
    import ba1_batch
    import ba1_panel
    import ba2_registry

    from ba2_registry import make_cell_spec

    ctx = Context(ba1=ba1)
    survivors = tuple(s for s in ba1.symbols if s not in ba1.delisted)
    rows = []
    for uid, cell in ba1_batch.iter_cells(config):
        contract = cell["contract"]
        spec = make_cell_spec(
            market="coin", plugin=cell["family"], universe_mode=cell["mode"],
            params=cell["params"], cost_mult=float(cell["cost"]), lag=1 + cell["delay"],
            min_qvol_usd=float(contract["min_qvol_usd"]),
            delist_haircut=float(contract["delist_haircut"]))
        if spec.cell_id != uid:
            raise AssertionError("CellSpec ID does not match the BA1 cell ID")
        routed = evaluate_cell_v2(spec, ctx)
        panel = ba1 if cell["mode"] == "with_delisted" else ba1.select(survivors)
        old, days, weights = ba1_panel.evidence(panel, cell, ba2_registry.get_plugin(cell["family"]),
                                                panel.symbols)
        expected, forced = old.run(days, weights, details=True)
        rows.append(dict(cell_id=uid, family=cell["family"], mode=cell["mode"], lag=spec.lag,
                         cost=spec.cost_mult, forced_match=routed["forced_delist_exits"] == forced,
                         max_nav_error=assert_routed(routed["nav"], expected)))
    if len(rows) != 144 or len({r["cell_id"] for r in rows}) != 144:
        raise AssertionError("expected 144 distinct BA1 cells")
    if not all(r["forced_match"] for r in rows):
        raise AssertionError("forced delist exit counts differ")
    return rows


def synthetic_k1(days=260, count=6, seed=7):
    from k1_view import Panel

    rng = np.random.default_rng(seed)
    dates = pd.date_range("2015-01-01", periods=days)
    close = 100 * np.exp(np.cumsum(rng.normal(0, .02, (days, count)), axis=0))
    opening = close * np.exp(rng.normal(0, .003, (days, count)))
    mask = np.ones((days, count), bool)
    retire = np.zeros((days, count), bool)
    retire[200, 1] = True
    mask[200:, 1] = False
    symbols = tuple(f"S{i}" for i in range(count))
    return Panel("us_equity", dates, symbols, opening, close, np.zeros((days, 3, count)),
                 mask, mask, retire, .3)


def tree_parity():
    from k2_compose import build_registry
    from k3_exec import Views
    from y1_registry import sample_tree

    panel = synthetic_k1()
    _, handles = build_registry()
    tree = sample_tree(handles)
    ctx = Context(k1_panel=panel, views=Views(panel), fees=(.001, .001))
    rows = []
    for delay, cost in ((1, 1), (2, 1), (1, 2)):
        out = evaluate_cell_v2(TreeCell(tree, delay, cost), ctx)
        rows.append(dict(delay=delay, cost=cost, path=out["path"], fills=out["fills"],
                         net=out["net"], forced_delist_exits=out["forced_delist_exits"],
                         max_nav_error=out["loop_max_nav_error"]))
    return rows


def ba3_kernel_level(ba3):
    import k1_parity

    k1_parity.load_k1()
    return k1_parity.ba3_parity(ba3)


def run():
    import k1_parity

    config, ba1, ba3 = k1_parity.coin_fixture()
    ba3_rows = ba3_kernel_level(ba3)
    return dict(scope="SYNTHETIC_ONLY", tolerance=TOLERANCE,
                plugin_ba1=plugin_parity(config, ba1), tree=tree_parity(),
                ba3_kernel_level={k: {kk: vv for kk, vv in v.items() if kk != "rows"}
                                  for k, v in ba3_rows.items()},
                real_market_bytes=0, holdout_bytes=0, sealed_bytes=0, aws_calls=0, spend=0)


def main():
    from research_paths import create_exclusive_data_file, require_trading_data_dir

    result = run()
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    payload = (json.dumps(result, allow_nan=False, sort_keys=True, indent=2, default=str) + "\n").encode()
    path = root / "cache/y1_parity_20261208.json"
    try:
        with os.fdopen(create_exclusive_data_file(path), "wb") as handle:
            handle.write(payload)
    except FileExistsError:
        pass
    plugin = result["plugin_ba1"]
    print("plugin_ba1 cells", len(plugin), "max_nav_error", max(r["max_nav_error"] for r in plugin))
    print("tree", [(r["delay"], r["cost"], r["fills"], r["max_nav_error"]) for r in result["tree"]])
    print("ba3 kernel-level", result["ba3_kernel_level"])
    print(path)


if __name__ == "__main__":
    main()
