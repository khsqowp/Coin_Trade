"""Synthetic, in-process accounting parity against the K1 start revision."""
from dataclasses import replace
from datetime import date, timedelta
from hashlib import sha256
from importlib.abc import Loader, MetaPathFinder
from importlib.machinery import PathFinder
from io import BytesIO
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

BASE = "535d1e704da0165dadf7d20e2e9d40cd9ef909f3"
ATOL = 2e-12
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DATA_ROOT = str(REPO / "trading_data")
FROZEN_LOCAL = {
    "scratchpad/strategy_bt/aws_sprint/i_crypto_lane_s.py":
        "2280d0307cd5f0f5d5cf7147c832be375d7b0a68fc6eea33cd246baa592f685a",
}
SOURCE_HASHES = {}


class ReferenceLoader(Loader):
    """Import baseline Git blobs without checking out files in the shared tree."""

    def exec_module(self, module):
        path = Path(module.__file__)
        relative = str(path.relative_to(REPO))
        if relative in FROZEN_LOCAL:
            content = path.read_bytes()
        else:
            content = subprocess.check_output(["git", "show", f"{BASE}:{relative}"], cwd=REPO)
        digest = sha256(content).hexdigest()
        if relative in FROZEN_LOCAL and digest != FROZEN_LOCAL[relative]:
            raise RuntimeError(f"untracked frozen reference drift: {relative}")
        SOURCE_HASHES[relative] = digest
        exec(compile(content, str(path), "exec"), module.__dict__)


class ReferenceFinder(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        spec = PathFinder.find_spec(fullname, path, target)
        if spec and spec.origin and spec.origin.endswith(".py"):
            file = Path(spec.origin)
            if REPO in file.parents and ".venv" not in file.parts and not file.name.startswith("k1_"):
                spec.loader = ReferenceLoader()
                return spec
        return None


def load_k1():
    global k1_kernel, AccountingKernel, PositionTarget, DataGate, Panel
    global create_exclusive_data_file, require_trading_data_dir
    global require_within_trading_data

    import k1_kernel
    from k1_kernel import AccountingKernel, PositionTarget
    from k1_view import DataGate, Panel
    from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                                require_within_trading_data)


def target(symbols, row):
    weights = dict(zip(symbols, map(float, row), strict=True))
    gross = math.fsum(map(abs, weights.values()))
    if 1 < gross <= 1 + 1e-14:
        weights = {s: w * (math.nextafter(1., 0.) / gross) for s, w in weights.items()}
    return PositionTarget(weights)


def tape(symbols, days, weights):
    return {int(d): target(symbols, row) for d, row in zip(days, weights, strict=True)}


def compare(actual, expected):
    np.testing.assert_allclose(actual, expected, atol=ATOL, rtol=0, equal_nan=True)
    diff = np.abs(np.asarray(actual) - expected)
    return float(np.nanmax(diff, initial=0.))


def coin_fixture():
    import ba1_panel
    import ba3_engine
    import sa3_verify as fixture

    config = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=.05, min_qvol_usd=1_000_000., delist_haircut=.30,
        scenarios=[dict(cost=1, delay=0), dict(cost=2, delay=0), dict(cost=1, delay=1)],
        families={
            "ba2_coin_funding_carry": dict(lb=[3, 7], k=[3, 5], rebal_step=[2, 5], weighting=["equal"]),
            "ba2_coin_short_reversal": dict(lb=[2, 5], k=[3, 5], rebal_step=[2, 3], vol_norm=[False]),
            "ba2_coin_basis": dict(lb=[3, 7], k=[3, 5], rebal_step=[2, 5], direction=["carry"]),
        })
    memory = BytesIO()
    with patch.object(fixture.ba1_panel, "checksum", return_value="synthetic-in-memory"):
        meta = fixture._write_coin_parquet(memory)
    config["panel"] = dict(universe="um", delisted={
        s: f"external/crypto/binance_delisted/SA3_{s}" for s in meta["delisted"]})
    frame = fixture.pq.read_table(BytesIO(memory.getvalue())).to_pandas()
    with patch.object(ba1_panel, "parquet_train", return_value=frame):
        ba1 = ba1_panel.prepare_panel(config)
    with patch.object(fixture.ba1_panel, "checksum", return_value="synthetic-in-memory"):
        snapshot = BytesIO()
        fixture._ba1_panel_to_ba3_npz(ba1, snapshot)
    with np.load(BytesIO(snapshot.getvalue()), allow_pickle=False) as z:
        data = dict(z)
    data["symbols"] = tuple(data["symbols"])
    ba3 = ba3_engine.Panel("coin", haircut=.30, **data).validate()
    return config, ba1, ba3


def ba1_parity(config, source):
    import ba1_batch
    import ba1_panel
    import ba2_registry

    rows = []
    for uid, cell in ba1_batch.iter_cells(config):
        survivors = tuple(s for s in source.symbols if s not in source.delisted)
        panel = source if cell["mode"] == "with_delisted" else source.select(survivors)
        plugin = ba2_registry.get_plugin(cell["family"])
        old, days, weights = ba1_panel.evidence(panel, cell, plugin, panel.symbols)
        expected, forced = old.run(days, weights, details=True)
        kernel = AccountingKernel(Panel.from_ba1(old), (.0006, .0006), old.lag, cell["cost"])
        actual = kernel.run([tape(panel.symbols, days, weights)])
        assert actual.episodes[3, 0].sum() == forced
        rows.append(dict(cell_id=uid, family=cell["family"],
                         mode=cell["mode"], lag=old.lag, cost=cell["cost"], forced=forced,
                         max_nav_error=compare(actual.nav[0], expected)))
    assert len(rows) == len({row["cell_id"] for row in rows}) == 144
    return rows


def compare_thresholds(legacy, source, score, rules, fee, lag):
    """Replay the frozen simulator's effective, fill-masked order tape.

    The baseline alone selects threshold intents, including entry-price stops.
    K1 recomputes shares, fees, settlements, forced exits and NAV independently.
    """
    import ba3_engine

    tapes = [{} for _ in rules]
    old_trade = ba3_engine._trade
    day = iter(range(0, len(source.dates) - 1 - lag))

    def capture(qty, cash, price, targets, frozen, rate):
        d = next(day)
        for orders, row in zip(tapes, targets, strict=True):
            orders[d] = target(source.symbols, row)
        return old_trade(qty, cash, price, targets, frozen, rate)

    with patch.object(ba3_engine, "_trade", capture):
        expected_nav, expected_ep = legacy(source, score, rules, fee, lag)
    actual = AccountingKernel(Panel.from_ba3(source), (fee, fee), lag).run(tapes)
    compare(actual.episodes, expected_ep)
    errors = [compare(a, b) for a, b in zip(actual.nav, expected_nav, strict=True)]
    return expected_nav, expected_ep, errors


def ba3_parity(source):
    import ba3_run as runner

    axes = runner.checked_axes(dict(entry=[40, 50, 60], exit=[20, 30, 40],
                                    tp=[0, .05], sl=[0, .02, .05]))
    coarse = tuple(tuple(sorted(set(a[::2]) | {a[-1]})) for a in axes)
    legacy = runner.thresholds
    stage = []
    rows = {"exhaustive": [], "time": []}
    evidence = {"exhaustive": None, "time": None}

    def comparison(panel, score, rules, fee, lag):
        nav, episodes, errors = compare_thresholds(legacy, panel, score, rules, fee, lag)
        rows[stage[0]].extend(dict(max_nav_error=error, has_closed_trade=bool(n))
                              for error, n in zip(errors, episodes[0].sum(axis=1), strict=True))
        return nav, episodes

    scores = {f: runner.score_for(source, f) for f in runner.SCORES}
    sink = SimpleNamespace(write_table=lambda _: None)
    # Terrain schema is consumed by the frozen save_terrain function.
    terrain = SimpleNamespace(write_table=lambda _: None, schema=None)
    with patch.object(runner, "thresholds", comparison):
        stage[:] = ["exhaustive"]
        exhaustive = sum(runner.exhaustive_checkpoint(sink, source, score, family, axes, 64, 0, 54)
                         for family, score in scores.items())
        stage[:] = ["time"]
        temporal, *_ = runner.walk(sink, terrain, source, axes, coarse, scores, 64, 2)
    assert (exhaustive, temporal) == (648, 128)
    assert {key: len(v) for key, v in rows.items()} == {"exhaustive": 648, "time": 128}
    for key, values in rows.items():
        evidence[key] = dict(cells=len(values), max_nav_error=max(v["max_nav_error"] for v in values),
                             cells_with_closed_trades=sum(v["has_closed_trade"] for v in values),
                             rows=values)
    return evidence


def us_parity():
    import hx_us
    import sp1_adapters
    import sp1_spine as spine

    relative = (HERE / "sp1_smoke_config.json").relative_to(REPO)
    raw = subprocess.check_output(["git", "show", f"{BASE}:{relative}"], cwd=REPO)
    SOURCE_HASHES[str(relative)] = sha256(raw).hexdigest()
    config = json.loads(raw)
    rng = np.random.default_rng(71)
    end = date.fromisoformat(config["through"])
    dates = tuple(end - timedelta(days=i) for i in reversed(range(320)))
    symbols = hx_us.SYMBOLS
    closes = 100 * np.exp(np.cumsum(rng.normal(.0006, .014, (len(dates), len(symbols))), axis=0))
    opens = closes * np.exp(rng.normal(0, .003, closes.shape))
    mask = np.ones_like(closes, dtype=bool)
    source = spine.load_synthetic("us", end, lambda _: spine.TrainPanel(
        "us", dates, symbols, opens, closes, mask, np.zeros_like(closes), mask))
    panel = Panel.from_sp1(source)
    rows = []
    for cell in spine.expand(config):
        slots = cell["slots"]
        signal, scenario = slots["signal"], slots["execution"]
        name = signal["implementation"]
        multiplier = scenario["cost_multiplier"]
        strategy, clock = sp1_adapters.legacy_signal(name, signal["params"], scenario["lag"])
        days = np.arange(clock.warmup, len(dates) - 1 - clock.lag, clock.step)
        weights = [strategy.target(source, int(d) + 1) for d in days]
        want = spine.simulate(source, strategy, clock, spine.standard_cost, cost_multiplier=multiplier)
        legacy, first, reallocs, _ = hx_us.L.simulate(
            opens, closes, days, np.asarray(weights), .001 * multiplier, clock.lag)
        result = AccountingKernel(panel, (.001, .001), clock.lag, multiplier).run([tape(symbols, days, weights)])
        fills = np.flatnonzero(result.fills[0]).tolist()
        assert fills == want["fills"] and fills[0] == first and len(fills) == reallocs + 1
        rows.append(dict(plugin=name, **scenario, fills=len(fills),
                         sp1_error=compare(result.nav[0], want["nav"]),
                         hx_us_error=compare(result.nav[0], legacy)))
    assert len(rows) == 9
    return rows


def coin_signed_parity(panel):
    import hx_coin

    assert not panel.retire.any() and panel.tradable.all()
    days = np.array([0, 2, 12, 25, 70, 83])
    # Long, short, mixed, reversal, cash, and new mixed.
    pair = [[.7, 0], [-.8, 0], [-.55, .45], [.52, -.47], [0, 0], [-.31, .6]]
    weights = np.zeros((len(days), len(panel.symbols)))
    weights[:, :2] = pair
    rows = []
    for multiplier, lag in ((1, 1), (2, 1), (1, 2)):
        old, *_ = hx_coin.simulate_weights(panel, days, weights, .0006 * multiplier, lag)
        assert not old.failed
        result = AccountingKernel(panel, (.0006, .0006), lag, multiplier).run(
            [tape(panel.symbols, days, weights)])
        assert result.episodes[0].sum() == len(old.trades)
        assert abs(result.episodes[1].sum() - sum(max(0, trade[0]) for trade in old.trades)) <= ATOL
        assert abs(result.episodes[2].sum() - sum(max(0, -trade[0]) for trade in old.trades)) <= ATOL
        rows.append(dict(cost=multiplier, lag=lag, max_nav_error=compare(result.nav[0], old.nav)))
    return rows


def rejected(function, exception=(ValueError, KeyError, RuntimeError)):
    try:
        function()
    except exception:
        return True
    return False


def boundaries():
    dates = lambda end: pd.date_range(end=end, periods=3)
    cases = {
        "coin_holdout": rejected(lambda: DataGate.calendar("coin_um", dates("2023-11-07"))),
        "us_holdout": rejected(lambda: DataGate.calendar("us_equity", dates("2018-10-27"))),
        "kr_holdout": rejected(lambda: DataGate.calendar("kr_equity", dates("2018-10-27"))),
        "coin_sealed": rejected(lambda: DataGate.calendar("coin_um", dates("2026-06-01"))),
        "invalid_calendar": rejected(lambda: DataGate.calendar("coin_um", dates("2023-11-06")[::-1])),
    }
    assert all(cases.values())
    return cases


def mutations(panel):
    # Retirement of a held short exercises the direction of the haircut.
    retire_day, leg = np.argwhere(panel.retire)[0]
    first, last = panel.symbols[0], panel.symbols[leg]
    orders = [{0: PositionTarget({first: .3, last: -.5})}]
    engine = AccountingKernel(panel, (.0006, .0006), 2)
    baseline = engine.run(orders)
    assert baseline.episodes[3, 0, retire_day] == 1
    cases = {}
    variants = {
        "delay_removed": ("_fill_bar", lambda decision, _lag: decision),
        "funding_sign_inverted": ("_funding", lambda qty, settlement: -qty * settlement),
        "cost_removed": ("_fees", lambda notional, _fees: np.zeros_like(notional)),
        "delisting_valuation_removed": ("_retirement_price", lambda price, *_: price),
    }
    for name, (attribute, mutant) in variants.items():
        with patch.object(k1_kernel, attribute, mutant):
            changed = engine.run(orders).nav
        error = float(np.max(np.abs(baseline.nav - changed)))
        cases[name] = dict(detected=error > ATOL, max_nav_error=error)

    from rm4_regime_modules import MovingAverage, Regime

    t = 10
    altered = panel.closes.copy()
    altered[t, 0] = .01
    low = replace(panel, closes=altered, opens=altered)
    altered[t, 0] = 10000.
    high = replace(panel, closes=altered, opens=altered)
    module = MovingAverage()

    def strategy(view):
        regime = module.evaluate(view, {"window": 3}, {})
        return PositionTarget({first: .5} if regime == Regime.HIGH else {})

    def decisions(source):
        return source.decision_tape(range(module.warmup - 1, t), strategy, module.requires_fields,
                                    warmup=module.warmup, symbol=first)

    assert decisions(low) == decisions(high)
    real_view = Panel.view

    def forward_view(self, day, fields, **kwargs):
        return real_view(self, day + 1, fields, **kwargs)

    with patch.object(Panel, "view", forward_view):
        bad_changed = decisions(low) != decisions(high)
    view = panel.view(t, ("close",))
    assert rejected(lambda: view.history("opens")) and rejected(lambda: view.history("close", t + 1))
    assert not hasattr(view, "opens") and not hasattr(view, "output_path")
    assert rejected(lambda: view.history("close")[0].setflags(write=True))
    cases["lookahead_injected"] = dict(detected=bad_changed, tested_decisions=t-module.warmup+1)
    assert all(item["detected"] for item in cases.values()), cases
    return cases


def additional_contracts(panel):
    cases = {}
    symbol = panel.symbols[0]
    engine = AccountingKernel(panel, (.0006, .0006))
    cases["cash"] = compare(engine.run([{0: PositionTarget({})}]).nav, np.ones((1, len(panel.dates)))) == 0
    cases["leverage_blocked"] = rejected(lambda: engine.run([{0: PositionTarget({symbol: -1.01})}]),
                                         NotImplementedError)
    cases["unknown_symbol"] = rejected(lambda: engine.run([{0: PositionTarget({"unknown": 1})}]))
    terms = SimpleNamespace(market="coin_um", terms=lambda _: k1_kernel.MarketTerms(False, None, "um_settlements", None))
    cases["unshortable"] = rejected(lambda: replace(engine, market_adapter=terms).run(
        [{0: PositionTarget({symbol: -.8})}]))
    opens, closes = panel.opens.copy(), panel.closes.copy()
    opens[2:, 0] *= 10
    closes[2:, 0] *= 10
    distressed = replace(panel, opens=opens, closes=closes)
    nav = replace(engine, panel=distressed).run([{0: PositionTarget({symbol: -.9})}, {}]).nav
    cases["insolvency_isolated_and_absorbing"] = bool(
        np.isfinite(nav[0, :2]).all() and np.isnan(nav[0, 2:]).all() and (nav[1] == 1).all())
    available = panel.tradable.copy()
    available[3, 0] = False
    gap = replace(panel, tradable=available)
    gap_engine = AccountingKernel(gap, (.0006, .0006))
    before_gap = {0: PositionTarget({symbol: -.5})}
    requested_exit = {**before_gap, 2: PositionTarget({})}
    held = gap_engine.run([before_gap, requested_exit]).nav
    cases["gap_keeps_frozen_short_qty"] = compare(held[0], held[1]) == 0
    us = Panel("us_equity", pd.date_range("2018-10-20", periods=4), (symbol,),
               np.ones((4, 1)), np.ones((4, 1)), np.zeros((4, 3, 1)),
               np.ones((4, 1), dtype=bool), np.ones((4, 1), dtype=bool),
               np.zeros((4, 1), dtype=bool))
    us_engine = AccountingKernel(us, (.001, .002))
    cases["us_short_blocked"] = rejected(lambda: us_engine.run([before_gap]), NotImplementedError)
    want = 1 - .5 / (1 + .0005) * .003
    got = us_engine.run([{0: PositionTarget({symbol: .5})}]).nav[0, -1]
    cases["us_cash_and_asymmetric_cost"] = bool(abs(got - want) < ATOL)
    cases["warmup_blocked"] = rejected(lambda: panel.view(1, ("close",), warmup=2))
    assert all(cases.values())
    return cases


def main():
    if os.environ.get("TRADING_DATA_DIR") != DATA_ROOT:
        raise RuntimeError("TRADING_DATA_DIR must equal the canonical K1 data root")
    finder = ReferenceFinder()
    sys.meta_path.insert(0, finder)
    try:
        load_k1()
        run()
    finally:
        sys.meta_path.remove(finder)


def run():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    config, ba1, ba3 = coin_fixture()
    canonical = Panel.from_ba3(ba3)
    survivor = ba3.slice(0, len(ba3.dates), np.flatnonzero(ba3.survivors))
    result = dict(
        baseline_commit=BASE, scope="SYNTHETIC_ONLY", absolute_nav_tolerance=ATOL,
        ba3=ba3_parity(ba3), ba1_ba2=ba1_parity(config, ba1), sp1_hx_us=us_parity(),
        hx_coin=coin_signed_parity(Panel.from_ba3(survivor)),
        mutations=mutations(canonical), train_boundaries=boundaries(), contracts=additional_contracts(canonical),
        cells_counted_in_denominator=0, real_market_bytes=0, holdout_bytes=0, sealed_bytes=0,
        aws_calls=0, pypi_calls=0, spend=0)
    result["reference_source_sha256"] = SOURCE_HASHES
    path = root / "cache/k1_parity_final_20261207.json"
    payload = (json.dumps(result, allow_nan=False, sort_keys=True, indent=2) + "\n").encode()
    try:
        with os.fdopen(create_exclusive_data_file(path), "wb") as handle:
            handle.write(payload)
    except FileExistsError:
        if require_within_trading_data(path).read_bytes() != payload:
            raise
    print(path, sha256(payload).hexdigest())
    for name, values in result["ba3"].items():
        print("ba3", name, values["cells"], values["max_nav_error"], values["cells_with_closed_trades"])
    for name, key in (("ba1_ba2", "max_nav_error"), ("sp1_hx_us", "sp1_error"),
                      ("sp1_hx_us", "hx_us_error"), ("hx_coin", "max_nav_error")):
        print(name, key, len(result[name]), max(row[key] for row in result[name]))
    print("mutations", result["mutations"])


if __name__ == "__main__":
    main()
