"""Synthetic causality, cutoff, execution and circular-null parity tests."""
from dataclasses import replace
import os
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

import hx_coin as H
from h5_coin_core import simulate_weights_fast, build_rebal_schedule
from M5_data import aggregate, data_path, exact_available, funding_signal, OI_DELAY
from M5_plugins import episodes, features, plugins, schedule
from M5_run import EpisodeNull, shifted_episodes


def frame(minutes):
    rng = np.random.default_rng(36)
    shape = (640, 3)
    opens = 100 * np.exp(rng.normal(0, .015, size=shape).cumsum(axis=0))
    closes = opens * np.exp(rng.normal(0, .025, size=shape))
    dates = pd.date_range("2022-01-01", periods=len(opens), freq=f"{minutes}min", tz="UTC")
    return H.SignalFrame("um", ("BTCUSDT", "ETHUSDT", "ADAUSDT"), dates, opens,
                         np.maximum(opens, closes)*1.01, np.minimum(opens, closes)*.99,
                         closes, np.ones(shape), rng.lognormal(1, 1, size=shape),
                         rng.normal(0, .0004, size=shape), 0)


@pytest.mark.parametrize("minutes", [30, 60])
def test_all_plugins_causal(minutes):
    sf = frame(minutes)
    rng = np.random.default_rng(26)
    oi = np.exp(rng.normal(0, .02, sf.opens.shape).cumsum(axis=0))
    future = sf.copy()
    fields = ["opens", "highs", "lows", "closes", "qvol_eff", "volume", "funding"]
    for field in fields:
        getattr(future, field)[401:] *= 13
    changed_oi = oi.copy()
    changed_oi[401:] *= 30
    short = replace(sf, dates=sf.dates[:401], **{field: getattr(sf, field)[:401] for field in fields})
    baseline = features(sf, oi, 60 // minutes)
    perturbed = features(future, changed_oi, 60 // minutes)
    truncated = features(short, oi[:401], 60 // minutes)
    for p in plugins(minutes):
        for a in p.axes[0]:
            original = p.fn(baseline, a)
            np.testing.assert_array_equal(original[:401], p.fn(perturbed, a)[:401])
            np.testing.assert_array_equal(original[:401], p.fn(truncated, a))
            assert np.isin(original, [-1, 0, 1]).all()
            for hold in p.axes[1]:
                s, e, w = episodes(original, hold * (60 // minutes))
                assert (np.abs(w).sum(axis=1) <= 1).all()
                assert (s[1:] > e[:-1]).all()


def test_pit_delays_and_missing_rows():
    bar = 60_000
    oi = pd.Series([10., 999.], index=[45*bar, 50*bar])
    at = np.array([60, 64, 65, 70]) * bar
    np.testing.assert_array_equal(exact_available(oi, at, OI_DELAY, 5*bar), [10, 10, 999, np.nan])
    funding = pd.Series([.0001, .002], index=[0, 480*bar+500])
    np.testing.assert_array_equal(funding_signal(funding, np.array([480, 485, 486])*bar),
                                  [.0001, .0001, .002])


def test_aggregate_no_incomplete_bar():
    source = pd.DataFrame({field: np.arange(31, dtype=float)+1
                           for field in ["open", "high", "low", "close", "volume", "quote_volume"]},
                          index=np.arange(31)*60_000)
    result = aggregate(source, 15*60_000)
    assert list(result.open) == [1, 16]
    assert list(result.close) == [15, 30]
    assert list(result.volume) == [120, 345]


def test_fill_delay_funding_cost_and_null_parity():
    sf = frame(60)
    n, syms = sf.opens.shape
    settle = np.zeros((n, 3, syms))
    settle[::8, 0] = .001 * sf.opens[::8]
    panel = H.CryptoPanel("um", sf.symbols, sf.dates.asi8, sf.dates, sf.opens, sf.highs[:-1],
                          sf.lows[:-1], sf.closes.copy(), sf.volume[:-1], sf.qvol_eff[:-1],
                          settle, sf.funding[:-1], 0., None)
    panel.closes[-1] = panel.opens[-1]
    directions = np.zeros((n-1, syms))
    directions[101::7] = [1, -1, 0]
    ex = episodes(directions, 4)
    days, targets = schedule(*ex)
    base, _, _ = H.simulate_weights(panel, days, targets, .0006, 1)
    delayed, _, _ = H.simulate_weights(panel, days, targets, .0006, 2)
    assert base.nav[101] == delayed.nav[102] == 1
    assert base.nav[102] != 1 and delayed.nav[103] != 1
    assert sum(p for p, _, _ in base.trades) == pytest.approx(base.nav[-1]-1)
    engine = EpisodeNull(panel)
    active, weights, held = build_rebal_schedule(panel.n_complete, 100, days, targets)
    for shift in [0, 1, 6, 70, 533, len(active)-1]:
        shifted = np.roll(active, shift)
        values = np.roll(weights, shift, axis=0)
        if not shifted[0]:
            shifted[0] = True
            values[0] = held[-shift % len(active)]
        actual = engine.net(*shifted_episodes(*ex, 100, len(active), shift), .0006)
        failed, expected, _, _ = simulate_weights_fast(
            panel.opens, panel.closes, settle, 100+np.flatnonzero(shifted), values[shifted], .0006, 1)
        assert not failed
        assert actual == pytest.approx(expected, abs=1e-11)


def test_path_guards():
    with pytest.raises(RuntimeError):
        data_path(Path("..") / "M5_escape.json")
    with patch.dict(os.environ, {"TRADING_DATA_DIR": ""}):
        with pytest.raises(RuntimeError):
            data_path("M5_escape.json")


def test_clock_matched_null_preserves_utc_phase():
    from M5_funding import clock_matched_null

    class ClockProbe:
        final = 1102 * 24

        def net(self, starts, ends, weights, fee):
            assert len(starts) == 1
            assert starts[0] % 24 == 8 and ends[0] % 24 == 12
            assert fee == .0006
            return float(starts[0])

    result = clock_matched_null(ClockProbe(), (np.array([8]), np.array([12]), np.ones((1, 1))), 8., 24)
    assert result["draws"] == len(set(result["null_net_returns"])) == 1000
    assert result["p"] == 1
