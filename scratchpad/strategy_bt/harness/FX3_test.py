"""FX3 regressions. Every fixture is synthetic."""
from dataclasses import replace
from inspect import signature
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

import sa3_verify as audit

ba1 = audit.ba1_panel
batch = audit.ba1_batch
ba2 = audit.ba2_registry
ba3 = audit.ba3_run
engine = audit.ba3_engine


@pytest.fixture
def work():
    root = audit.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    with tempfile.TemporaryDirectory(prefix="FX3_", dir=root) as directory:
        yield Path(directory)


@pytest.fixture
def coin():
    return audit.ba2_loaders.make_synthetic_coin_panel(
        n_days=100, n_survivors=8, n_delisted=2, seed=505, mode="with_delisted"
    )


def test_reg1_pending():
    panel = ba3.synthetic("us_etf", days=8, n=1)
    panel.tradable[2] = False
    score = np.full_like(panel.opens, 40.)
    score[0] = 90.
    nav, ep = engine.thresholds(panel, score, [[80., 20., 0., 0.]], 0., 2)
    assert np.all(nav == 1) and not ep.any()
    score[3] = 90.
    _, ep = engine.thresholds(panel, score, [[80., 20., 0., 0.]], 0., 2)
    assert ep[0].sum() > 0


def test_reg3_registered_retirement(coin):
    arr = audit.ba2_adapters.ba2_coin_panel_to_ba3_arrays(coin)
    panel = engine.Panel("coin", **dict(arr, symbols=tuple(arr["symbols"])),
                         haircut=.3, min_qvol_usd=coin.min_qvol_usd)
    plugin = SimpleNamespace(name="FX3_coin", market="coin", long_only=True,
        axes={"k": (1,)}, supported_universe_modes=("with_delisted",), warmup=30,
        step_fn=lambda _: 1, weights_fn=lambda p, d, _: p.eligible[d] * 0.)
    cell = ba2.make_cell_spec(market="coin", plugin=plugin.name, universe_mode=coin.mode,
        params={"k": 1}, cost_mult=1., lag=1, min_qvol_usd=coin.min_qvol_usd,
        delist_haircut=.3).to_dict()
    with patch.object(ba2, "get_plugin", return_value=plugin):
        nav, _ = ba3.registered_execution(panel, coin, cell)
        assert np.all(nav == 1)


def config(market="us"):
    return dict(market=market, train_end=batch.CUTOFFS[market],
        universe_modes=["survivor_only"] if market == "us" else list(batch.MODES),
        survivorship_gap=.001, scenarios=[dict(cost=1, delay=0), dict(cost=2, delay=0),
                                         dict(cost=1, delay=1)],
        families={"fixture": {"k": [1]}})


def good_metrics(cell):
    return dict(net=.52 if cell["mode"] == "survivor_only" else .50,
        excess=.20, benchmark=.30, benchmark_60_40=.25,
        returns=[.002, -.001] * 30, null=[-.1] * 1000, null_sharpe_exceed=0,
        time=[.1, .1], symbols=[.1, .1], symbol_split_valid=False,
        concentration=[.3, .3])


def test_reg4_stress(work):
    cfg = config()
    batch.run_shard(cfg, good_metrics, work, 0, 1, "FX3")
    gates = batch.aggregate(cfg, work, 1, "FX3")["cells"][0]["gates"]
    assert gates["cost_2x"] and gates["delay_1bar"] and not gates["symbols"]


def test_reg4_small_etf(work):
    root = audit.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")) / "cache/ba1_inputs"
    with tempfile.TemporaryDirectory(prefix="FX3_", dir=root) as directory:
        path = Path(directory) / "FX3_us.parquet"
        meta = audit._write_us_parquet(path, ("SPY", "QQQ", "IEF", "GLD"), n_days=320)
        cfg = dict(config(), panel=dict(path=str(path), sha256=meta["sha256"],
                                       universe="us_etf", delisted={}))
        panel = ba1.prepare_panel(cfg)
    plugin = ba2.get_plugin("ba2_us_vol_scaling")
    cfg["families"] = {plugin.name: {k: [v] for k, v in plugin.default_params.items()}}
    _, cell = next(batch.iter_cells(cfg))
    result = ba1.Evaluator(cfg, panel, {plugin.name: plugin}).symbol_excess(panel, cell, plugin)
    assert len(result) == 2 and np.isfinite(result).all()


def legacy_coin(coin):
    converted = audit.ba2_adapters.ba2_coin_panel_to_ba1_panel(coin)
    return ba1.Panel(converted.dates, converted.symbols, converted.values,
                     converted.delisted, converted.universe)


def test_reg5_no_negative_btc_alias(coin):
    panel = legacy_coin(coin)
    subset = panel.select([s for s in panel.symbols if s != "BTCUSDT"])
    plugin = ba2.get_plugin("ba2_coin_time_seasonality")
    with pytest.raises(ValueError, match="BTCUSDT"):
        ba1.registered_targets(subset, plugin, plugin.default_params, 0.)


def test_reg6_gap(work):
    cfg = config("crypto")
    batch.run_shard(cfg, good_metrics, work, 0, 1, "FX3")
    assert batch.aggregate(cfg, work, 1, "FX3")["pairs"][0]["status"] == "SURVIVORSHIP_FLAG"


def test_reg7_pit(coin):
    plugin = SimpleNamespace(name="FX3_bad", market="coin", long_only=True,
        axes={"k": (1,)}, supported_universe_modes=("with_delisted",), warmup=20,
        step_fn=lambda _: 1, required_fields=(),
        weights_fn=lambda p, d, _: np.ones((len(d), 1)) * np.eye(len(p.symbols))[0])
    with pytest.raises(ValueError, match="invalid registered BA2 weights"):
        ba1.registered_targets(legacy_coin(coin), plugin, {"k": 1}, 1e99)


def test_reg8_bool():
    with pytest.raises(ValueError, match="scenario"):
        batch.grid_spec(dict(config(), scenarios=[dict(cost=True, delay=False)]))


def test_sa4_last_trade_day(coin):
    plugin = ba2.get_plugin("ba2_coin_short_reversal")
    panel = legacy_coin(coin)
    days, weights = ba1.registered_targets(panel, plugin, plugin.default_params, coin.min_qvol_usd)
    np.testing.assert_array_equal(weights, plugin.weights_fn(coin, days, plugin.default_params))


def test_sa4_spot_export(coin):
    panel = ba1.from_ba2_coin_panel(coin)
    np.testing.assert_array_equal(panel.values["spot_close"][:-1], coin.spot_closes)
    assert np.isnan(panel.values["spot_close"][-1]).all()


def test_reg8_unicode_export(coin, work):
    path = work / "FX3.npz"
    np.savez(path, **ba3.coin_snapshot_arrays(coin))
    with np.load(path, allow_pickle=False) as data:
        assert tuple(data["symbols"]) == coin.symbols


def test_calendar_before_payload_hash():
    root = audit.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")) / "cache/ba3_inputs"
    with tempfile.TemporaryDirectory(prefix="FX3_", dir=root) as directory:
        path = Path(directory) / "FX3_calendar.npz"
        dates = np.arange("2023-11-05", "2023-11-08", dtype="datetime64[D]")
        np.savez(path, dates=dates, opens=np.ones((3, 1)))
        args = (path, "coin", 0., 0., "2023-11-06", "a"*64)
        if "calendar_sha256" in signature(ba3.load_panel).parameters:
            args += ("b"*64,)
        with patch.object(ba3.hashlib, "file_digest", side_effect=AssertionError("payload hashed")):
            with pytest.raises(ValueError, match="post-TRAIN"):
                ba3.load_panel(*args)


def smoke_args(work):
    return ["--smoke", "--out", str(work / "ba3_FX3_resume")]


def test_ba3_resume(work):
    args = smoke_args(work)
    with patch.object(ba3, "benchmark", side_effect=RuntimeError("FX3 interruption")):
        with pytest.raises(RuntimeError, match="FX3 interruption"):
            ba3.main(args)
    with patch.object(ba3, "walk", side_effect=AssertionError("recomputed finished fold")):
        ba3.main(args)
    manifest = Path(args[-1]) / "ba3_run.json"
    before = manifest.read_bytes(), manifest.stat().st_mtime_ns
    ba3.main(args)
    assert before == (manifest.read_bytes(), manifest.stat().st_mtime_ns)


def test_sa4_registered_grid():
    plugin = ba2.get_plugin("ba2_us_vol_scaling")
    panel = ba3.synthetic("us_etf", days=340, n=4)
    panel = replace(panel, symbols=("SPY", "QQQ", "IEF", "GLD"))
    rows = list(ba3.registered_grid(panel, {plugin.name:
        {k: [v] for k, v in plugin.default_params.items()}}))
    assert len(rows) == 3
    assert len({r["cell_id"] for r in rows}) == 3
    assert all(r["counts_in_denominator"] and r["status"] == "OK" for r in rows)


def test_reg8_ba3_bool():
    import pandas as pd

    panel = replace(ba3.synthetic("us_etf", days=340, n=4), symbols=("SPY", "QQQ", "IEF", "GLD"))
    dates = pd.DatetimeIndex(panel.dates, tz="UTC")
    op = pd.DataFrame(panel.opens, index=dates, columns=panel.symbols)
    cl = pd.DataFrame(panel.closes, index=dates, columns=panel.symbols)
    source = audit.ba2_loaders.UsEtfUniversePanel(
        "survivor_only", panel.symbols, dates, op, cl, op, cl, False, {}
    )
    plugin = ba2.get_plugin("ba2_us_vol_scaling")
    cell = ba2.make_cell_spec(market="us_etf", plugin=plugin.name, universe_mode=source.mode,
        params=plugin.default_params, cost_mult=1., lag=1, min_qvol_usd=0., delist_haircut=0.).to_dict()
    with pytest.raises(ValueError, match="scenario"):
        ba3.registered_execution(panel, source, dict(cell, cost_mult=True))


def test_registered_cli_approval_and_denominator(work):
    root = audit.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    approved_root = audit.require_within_trading_data(root / "cache/ba3_approvals")
    approved_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="FX3_", dir=root / "cache/ba3_inputs") as directory, \
            tempfile.NamedTemporaryFile(prefix="FX3_", suffix=".json", dir=approved_root) as approved:
        snapshot = Path(directory) / "FX3_registered.npz"
        panel = replace(ba3.synthetic("us_etf", days=340, n=4), symbols=("SPY", "QQQ", "IEF", "GLD"))
        fields = ("dates", "symbols", "opens", "closes", "settlements",
                  "tradable", "eligible", "retire", "survivors")
        np.savez(snapshot, **{key: getattr(panel, key) for key in fields})
        plugin = ba2.get_plugin("ba2_us_vol_scaling")
        # This member family requires SPY. The second one requires other ETFs and counts as failed.
        missing = ba2.get_plugin("ba2_us_credit_corr_macro")
        families = {p.name: {k: [v] for k, v in p.default_params.items()} for p in (plugin, missing)}
        cfg = dict(market="us_etf", train_npz=str(snapshot), train_end=str(panel.dates[-1]),
                   train_npz_sha256=ba1.checksum(snapshot), train_approval=approved.name,
                   registered_families=families)
        record = dict(snapshot=str(snapshot.relative_to(root)), market=cfg["market"],
                      train_end=cfg["train_end"], snapshot_sha256=cfg["train_npz_sha256"],
                      calendar_sha256=ba3.calendar_digest(panel.dates))
        plan = work / "FX3_registered.json"
        plan.write_text(json.dumps(cfg))
        out = work / "ba3_FX3_registered"
        args = ["--config", str(plan), "--out", str(out)]
        approval = Path(approved.name)
        approval.write_text(json.dumps(dict(record, train_end="2018-10-25")))
        with patch.object(ba3, "load_panel", side_effect=AssertionError("snapshot opened")):
            with pytest.raises(ValueError, match="independent approval disagree"):
                ba3.main(args)
        approval.write_text(json.dumps(dict(record, calendar_sha256="b"*64)))
        with patch.object(ba3.hashlib, "file_digest", side_effect=AssertionError("payload hashed")):
            with pytest.raises(ValueError, match="pinned calendar disagree"):
                ba3.main(args)
        approval.write_text(json.dumps(record))
        ba3.main(args)

    report = json.loads((out / "ba3_run.json").read_bytes())
    assert report["registered_cells"] == report["cells_counted_in_denominator"] == 6
    rows = [row for file in out.glob("ba3_cells_*.parquet")
            for row in audit.pq.read_table(file).to_pylist()]
    assert len({row["row_id"] for row in rows}) == 6
    ok = [row for row in rows if row["status"] == "OK"]
    assert len(ok) == 3
    assert sum(row["status"] == "FAILED_MISSING_SYMBOL" for row in rows) == 3
    assert all(json.loads(row["registered_diagnostics_json"])["null"]["draws"] == 1000 for row in ok)
    assert all(not row["g_eligible"] for row in rows)


@pytest.mark.parametrize("name", ["ba2_coin_funding_carry", "ba2_coin_short_reversal", "ba2_coin_basis"])
def test_ba1_weight_prefix_invariance(coin, name):
    panel = ba1.from_ba2_coin_panel(coin)
    plugin = ba2.get_plugin(name)
    days, original = ba1.registered_targets(panel, plugin, plugin.default_params, coin.min_qvol_usd)
    split = 75
    changed_values = {key: values.copy() for key, values in panel.values.items()}
    for key in ("open", "close", "high", "low", "qvol", "funding", "spot_close"):
        changed_values[key][split:] *= 5.
    changed = replace(panel, values=changed_values)
    _, rerun = ba1.registered_targets(changed, plugin, plugin.default_params, coin.min_qvol_usd)
    np.testing.assert_array_equal(original[days < split], rerun[days < split])
    np.testing.assert_array_equal(original, plugin.weights_fn(coin, days, plugin.default_params))
