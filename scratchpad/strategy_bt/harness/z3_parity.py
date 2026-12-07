"""Synthetic parity at 1e-12, exercising the same adapters as the kernel CLI."""
import json
import os
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

import k1_parity
from z3_route import Trials, ba1_cell, ba1_hash, check_nav, threshold_block


def plugin_rows(config, panel, trials):
    import ba1_batch
    import ba1_panel
    from ba2_registry import get_plugin

    snapshot = ba1_hash(panel)
    survivors = tuple(s for s in panel.symbols if s not in panel.delisted)
    rows = []
    for legacy_id, cell in ba1_batch.iter_cells(config):
        actual = ba1_cell(cell, panel, snapshot, trials)
        assert actual["status"] == "OK", actual
        assert actual["legacy_id"] == legacy_id
        source = panel if cell["mode"] == "with_delisted" else panel.select(survivors)
        execution, days, weights = ba1_panel.evidence(
            source, cell, get_plugin(cell["family"]), source.symbols)
        expected, forced = execution.run(days, weights, details=True)
        assert forced == actual["forced_delist_exits"]
        rows.append(check_nav(actual["nav"], expected))
    return rows


def us_plugin_fixture():
    from ba1_panel import Panel
    from ba3_run import synthetic
    from ba2_registry import get_plugin

    symbols = ("SPY", "QQQ", "IEF", "TLT", "GLD")
    source = synthetic("us_etf", days=320, n=len(symbols))
    fields = dict(open=source.opens, close=source.closes, active=source.eligible)
    fields.update({k: np.zeros_like(source.opens)
                   for k in ("exit", "funding", "settle0", "settle8", "settle16")})
    panel = Panel(pd.DatetimeIndex(source.dates, tz="UTC"), symbols, fields, (), "us")
    plugin = get_plugin("ba2_us_trend_regime")
    config = dict(market="us", train_end="2018-10-26", universe_modes=["survivor_only"],
                  survivorship_gap=.05, min_qvol_usd=0., delist_haircut=0.,
                  scenarios=[dict(cost=1, delay=0), dict(cost=2, delay=0), dict(cost=1, delay=1)],
                  families={plugin.name: {k: [v] for k, v in plugin.default_params.items()}})
    return config, panel


def threshold_rows(panel, trials, *, walk):
    import ba3_run as runner

    axes = runner.checked_axes(dict(entry=[40, 50, 60], exit=[20, 30, 40],
                                    tp=[0, .05], sl=[0, .02, .05]))
    coarse = tuple(tuple(sorted(set(axis[::2]) | {axis[-1]})) for axis in axes)
    original = runner.thresholds
    sink = SimpleNamespace(write_table=lambda _: None, schema=None)
    rows = []

    def comparison(view, score, rules, fee, lag):
        base = runner.FEE[view.market]
        # Use the actual family identity for full and sliced legacy score arrays.
        actual = threshold_block(view, score, family, rules, fee / base, lag, trials)
        nav, ep = original(view, score, rules, fee, lag)
        for result, expected in zip(actual, nav, strict=True):
            assert result["status"] == "OK", result
            rows.append(check_nav(result["nav"], expected))
        return nav, ep

    with patch.object(runner, "thresholds", comparison):
        for family in runner.SCORES:
            score = runner.score_for(panel, family)
            stop = 54 if walk else 3
            runner.exhaustive_checkpoint(sink, panel, score, family, axes, 64, 0, stop)
        exhaustive = len(rows)
        if walk:
            for family in runner.SCORES:
                scores = {family: runner.score_for(panel, family)}
                runner.walk(sink, sink, panel, axes, coarse, scores, 64, 2)
    return dict(exhaustive=exhaustive, walk=len(rows)-exhaustive, max_nav_error=max(rows))


def run():
    from ba3_run import synthetic

    config, ba1, ba3 = k1_parity.coin_fixture()
    trials = Trials()
    coin_plugins = plugin_rows(config, ba1, trials)
    us_plugins = plugin_rows(*us_plugin_fixture(), trials)
    coin_thresholds = threshold_rows(ba3, trials, walk=True)
    us_thresholds = threshold_rows(synthetic("us_etf"), trials, walk=False)
    assert len(coin_plugins) == 144
    assert (coin_thresholds["exhaustive"], coin_thresholds["walk"]) == (648, 128)
    return dict(coin_ba1=dict(rows=len(coin_plugins), max_nav_error=max(coin_plugins)),
                us_ba1=dict(rows=len(us_plugins), max_nav_error=max(us_plugins)),
                coin_ba3=coin_thresholds, us_ba3=us_thresholds, **trials.ledger.summary())


if __name__ == "__main__":
    from research_paths import require_trading_data_dir

    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    print(json.dumps(run(), sort_keys=True))
