"""Synthetic-only verification tests for the frozen PLAN_I crypto stage 1 runner."""

import csv
import json
import os
from pathlib import Path
import sys
import tempfile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import i_crypto_stage1 as runner


@pytest.fixture
def fixture_root():
    root = runner.data_path(Path(os.environ["TRADING_DATA_DIR"]))
    with tempfile.TemporaryDirectory(prefix="i-crypto-stage1-test-", dir=root) as directory:
        yield Path(directory)


def write_prices(path: Path, times, prices):
    pq.write_table(pa.table({"open_time": times, **{f: prices for f in runner.OHLC}}), path)


def test_mixed_november_rows_blocked_for_um_spot_and_funding(fixture_root):
    month = pd.Period("2023-11", freq="M")
    start, _ = runner.month_range(month)
    times = np.r_[np.arange(start, runner.LAST_OPEN + runner.MINUTE, runner.MINUTE),
                  runner.LAST_OPEN + runner.MINUTE, runner.TRAIN_CUTOFF]
    prices = np.full(len(times), 100.0)

    for kind in (runner.UM_PRICE, runner.SPOT_PRICE):
        path = fixture_root / f"mixed_{kind}.parquet"
        write_prices(path, times, prices)
        before = runner.read_month(path, month, kind)
        corrupted = prices.copy()
        corrupted[-2:] = [-999.0, np.nan]
        write_prices(path, times, corrupted)
        pd.testing.assert_frame_equal(runner.read_month(path, month, kind), before)
        assert before.index[-1] == runner.LAST_OPEN

    funding = fixture_root / "mixed_funding.parquet"
    ftimes = [runner.LAST_OPEN + 1000, runner.LAST_OPEN + runner.FUNDING_STEP, runner.TRAIN_CUTOFF]
    pq.write_table(pa.table({
        "calc_time": ftimes,
        "funding_interval_hours": [8, 4, 2],
        "last_funding_rate": [0.001, np.nan, 25.0],
    }), funding)
    res = runner.read_month(funding, month, runner.UM_FUNDING)
    assert res.index.tolist() == ftimes[:1]


def test_only_frozen_months_enumerated_and_post_train_never_opened(fixture_root, monkeypatch):
    specs = list(runner.input_specs(fixture_root))
    assert len(specs) == 15 * 37 * 2 + 8 * 65  # 1110 + 520 = 1630
    um_months = {str(m) for k, _, m, _, _ in specs if k != runner.SPOT_PRICE}
    spot_months = {str(m) for k, _, m, _, _ in specs if k == runner.SPOT_PRICE}
    assert max(um_months) == "2023-11" and min(um_months) == "2020-11"
    assert max(spot_months) == "2023-11" and min(spot_months) == "2018-07"
    assert all(path.is_relative_to(fixture_root) for _, _, _, _, path in specs)

    def forbid_open(*args, **kwargs):
        pytest.fail("post-TRAIN or holdout file was opened")

    monkeypatch.setattr(runner.pq, "read_table", forbid_open)
    for bad_month in ("2023-12", "2026-06"):
        for kind in (runner.UM_PRICE, runner.UM_FUNDING, runner.SPOT_PRICE):
            with pytest.raises(ValueError, match="outside TRAIN"):
                runner.read_month(fixture_root / f"{bad_month}.parquet", pd.Period(bad_month, freq="M"), kind)

    with pytest.raises(ValueError, match="unsupported input kind"):
        runner.read_month(fixture_root / "2023-11.parquet", pd.Period("2023-11", freq="M"), "unknown_kind")


def test_um_and_spot_qa_fail_closed_and_spot_maintenance_allowed(fixture_root):
    month = pd.Period("2023-11", freq="M")
    start, _ = runner.month_range(month)
    um_miss = fixture_root / "um_miss.parquet"
    write_prices(um_miss, np.arange(start, runner.LAST_OPEN, runner.MINUTE), np.ones(5 * 1440))
    with pytest.raises(ValueError, match="missing or disordered"):
        runner.read_month(um_miss, month, runner.UM_PRICE)

    full_times = np.arange(start, runner.LAST_OPEN + runner.MINUTE, runner.MINUTE)
    maint_times = np.r_[full_times[:100], full_times[220:]]
    spot_ok = fixture_root / "spot_ok.parquet"
    write_prices(spot_ok, maint_times, np.full(len(maint_times), 50.0))
    assert len(runner.read_month(spot_ok, month, runner.SPOT_PRICE)) == len(maint_times)

    spot_low = fixture_root / "spot_low.parquet"
    short_times = full_times[: int(0.90 * len(full_times))]
    write_prices(spot_low, short_times, np.full(len(short_times), 50.0))
    with pytest.raises(ValueError, match="spot QA failed"):
        runner.read_month(spot_low, month, runner.SPOT_PRICE)

    spot_align = fixture_root / "spot_align.parquet"
    bad_times = full_times.copy()
    bad_times[10] += 123
    write_prices(spot_align, bad_times, np.full(len(bad_times), 50.0))
    with pytest.raises(ValueError, match="spot QA failed"):
        runner.read_month(spot_align, month, runner.SPOT_PRICE)

    spot_ohlc = fixture_root / "spot_ohlc.parquet"
    pq.write_table(pa.table({
        "open_time": full_times,
        "open": np.full(len(full_times), 100.0),
        "high": np.full(len(full_times), 99.0),
        "low": np.full(len(full_times), 98.0),
        "close": np.full(len(full_times), 100.0),
    }), spot_ohlc)
    with pytest.raises(ValueError, match="invalid OHLC"):
        runner.read_month(spot_ohlc, month, runner.SPOT_PRICE)

    spot_str = fixture_root / "spot_str.parquet"
    pq.write_table(pa.table({
        "open_time": full_times,
        **{f: ["100.0"] * len(full_times) for f in runner.OHLC},
    }), spot_str)
    with pytest.raises(ValueError, match="non-numeric OHLC"):
        runner.read_month(spot_str, month, runner.SPOT_PRICE)


def test_assemble_rejects_missing_day_low_bar_count_and_missing_last_open():
    exp_spot = np.arange(runner.START_38, runner.LAST_OPEN, runner.DAY)
    good_spot = pd.DataFrame({
        "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5, "count": 1440,
    }, index=exp_spot)
    good_final = pd.Series([10.5], index=[runner.LAST_OPEN])
    empty_final = pd.Series(dtype=float)

    parts_missing_day = {s: [(good_spot.iloc[1:] if s == "BTCUSDT" else good_spot, good_final)]
                         for s in runner.SPOT_SYMBOLS}
    with pytest.raises(ValueError, match="incomplete spot daily grid"):
        runner._assemble_spot(parts_missing_day)

    low_day = good_spot.copy()
    low_day.iloc[5, low_day.columns.get_loc("count")] = 59
    parts_low_bar = {s: [(low_day if s == "BTCUSDT" else good_spot, good_final)]
                     for s in runner.SPOT_SYMBOLS}
    with pytest.raises(ValueError, match="low bar count"):
        runner._assemble_spot(parts_low_bar)

    parts_no_final = {s: [(good_spot, empty_final if s == "BTCUSDT" else good_final)]
                      for s in runner.SPOT_SYMBOLS}
    with pytest.raises(ValueError, match="incomplete spot daily grid"):
        runner._assemble_spot(parts_no_final)

    exp_um = np.arange(runner.START_04, runner.LAST_OPEN, runner.DAY)
    good_um = pd.DataFrame({"open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5}, index=exp_um)
    um_marks = pd.Series(10.5, index=np.arange(runner.START_04 + runner.FUNDING_STEP, runner.LAST_OPEN + 1, runner.FUNDING_STEP))
    um_parts = {s: [(good_um, um_marks, empty_final if s == "BTCUSDT" else good_final)]
                for s in runner.UM_SYMBOLS}
    um_fund = {s: [pd.DataFrame({"last_funding_rate": 0.0, "funding_interval_hours": 8}, index=um_marks.index)]
               for s in runner.UM_SYMBOLS}
    with pytest.raises(ValueError, match="incomplete UM daily grid"):
        runner._assemble_um(um_parts, um_fund)


def test_funding_cashflow_validation_and_edge_cases():
    expected = np.arange(runner.START_04 + runner.FUNDING_STEP, runner.LAST_OPEN + 1, runner.FUNDING_STEP)
    marks = pd.Series(200.0, index=expected)
    # Include START_04 00:00Z row: must be excluded cleanly
    with_start_idx = np.r_[runner.START_04 + 200, expected + 500]
    funding = pd.DataFrame({"last_funding_rate": 0.0005, "funding_interval_hours": 8}, index=with_start_idx)
    cf = runner.funding_cashflow(funding, marks)
    assert len(cf) == len(expected) and cf.index[0] == expected[0] and cf.index[-1] == runner.LAST_OPEN
    assert cf.iloc[-1] == pytest.approx(0.1)

    # Rounding error > 1000ms -> fail
    bad_offset = funding.copy()
    bad_offset.index = np.r_[runner.START_04 + 1500, expected + 500]
    with pytest.raises(ValueError, match="invalid 8-hour"):
        runner.funding_cashflow(bad_offset, marks)

    # Duplicate floored time -> fail
    dup = funding.copy()
    dup.index = np.r_[expected[0] + 100, expected + 500]
    with pytest.raises(ValueError, match="invalid 8-hour"):
        runner.funding_cashflow(dup, marks)

    # |rate| >= 1 -> fail
    bad_rate = funding.copy()
    bad_rate.iloc[1, bad_rate.columns.get_loc("last_funding_rate")] = 1.0
    with pytest.raises(ValueError, match="invalid 8-hour"):
        runner.funding_cashflow(bad_rate, marks)

    # Interval != 8 -> fail
    bad_interval = funding.copy()
    bad_interval.iloc[1, bad_interval.columns.get_loc("funding_interval_hours")] = 4
    with pytest.raises(ValueError, match="invalid 8-hour"):
        runner.funding_cashflow(bad_interval, marks)

    # Missing pre-settlement close -> fail
    with pytest.raises(ValueError, match="pre-settlement"):
        runner.funding_cashflow(funding, marks.iloc[:-1])


def test_hysteresis_update_keep_drop_refill_and_disjointness():
    order = list(range(15))
    # Initial entry from flat: top 2 long (0, 1), bottom 2 short (14, 13)
    t0 = runner._hysteresis_update(np.zeros(15, dtype=int), order, k_in=2, k_out=4)
    assert set(np.where(t0 == 1)[0]) == {0, 1}
    assert set(np.where(t0 == -1)[0]) == {13, 14}
    # Shift: sym 0 falls to rank 4 (kept <= K_out=4), sym 1 falls to rank 5 (dropped > 4);
    # sym 14 moves to rank 12 (kept >= 12 = 16-4), sym 13 moves to rank 11 (dropped < 12).
    new_order = [2, 3, 4, 0, 1, 5, 6, 7, 8, 9, 13, 14, 10, 11, 12]
    t1 = runner._hysteresis_update(t0, new_order, k_in=2, k_out=4)
    assert set(np.where(t1 == 1)[0]) == {0, 2}      # kept 0 (rank 4), added best non-long 2 (rank 1)
    assert set(np.where(t1 == -1)[0]) == {14, 12}   # kept 14 (rank 12), added worst non-short 12 (rank 15)


def test_signals_newi04_hand_verified_formula_ties_and_sig_skip():
    n_syms = len(runner.UM_SYMBOLS)
    btc_idx = runner.UM_SYMBOLS.index("BTCUSDT")
    # Build 68 days: days 1..60 have exact 10 BTC down days (negative return -0.02, -0.04, ...)
    # and distinct linear slopes across symbols so rank ordering is hand-verifiable.
    n_days = 68
    rets = np.full((n_days, n_syms), 0.005, dtype=float)
    down_days = list(range(10, 20))  # 10 down days inside [1..60]
    btc_shocks = np.linspace(-0.01, -0.055, len(down_days))
    for k, d in enumerate(down_days):
        rets[d, btc_idx] = btc_shocks[k]
        for i in range(n_syms):
            # Sym 0 has lowest downside beta (-0.5) & highest drift, sym 14 highest downside beta & lowest drift
            slope = -0.5 + 0.2 * i if i != btc_idx else 1.0
            rets[d, i] = slope * btc_shocks[k]
    for d in range(47, 61):
        jitter = 0.001 if d % 2 == 0 else -0.001
        for i in range(n_syms):
            rets[d, i] += jitter + ((n_syms - 1 - i) * 0.002 if i != btc_idx else 0.0)
    closes = 100.0 * np.cumprod(1.0 + rets, axis=0)
    targets, is_rebal = runner.signals_newi04(closes, lookback=14, band=(2, 4))
    assert bool(is_rebal[60]) is True
    assert set(np.where(targets[60] == 1)[0]) == {0, 1}
    assert set(np.where(targets[60] == -1)[0]) == {13, 14}

    # SIG_SKIP when |D| < 5 (all BTC returns positive)
    pos_closes = 100.0 * np.cumprod(1.0 + np.full((65, n_syms), 0.01), axis=0)
    t_skip, r_skip = runner.signals_newi04(pos_closes, lookback=14, band=(2, 4))
    assert not r_skip.any() and not t_skip.any()

    # SIG_SKIP when rv_L == 0 (flat symbol 0 over lookback window)
    flat_closes = closes.copy()
    flat_closes[46:61, 0] = flat_closes[46, 0]
    _, r_flat = runner.signals_newi04(flat_closes, lookback=14, band=(2, 4))
    assert bool(r_flat[60]) is False

    # Deterministic tie-breaking (-score, symbol_name): identical symbols pick alphabetically first for long, last for short
    tie_rets = np.full((65, n_syms), 0.01, dtype=float)
    for d in range(47, 61):
        tie_rets[d, :] += 0.002 if d % 2 == 0 else -0.002
    for k, d in enumerate(range(10, 16)):
        tie_rets[d, :] = -0.01 - 0.005 * k
    tie_closes = 100.0 * np.cumprod(1.0 + tie_rets, axis=0)
    t_tie, r_tie = runner.signals_newi04(tie_closes, lookback=14, band=(2, 4))
    assert bool(r_tie[60]) is True
    assert set(np.where(t_tie[60] == 1)[0]) == {0, 1}
    assert set(np.where(t_tie[60] == -1)[0]) == {13, 14}


def test_signals_newi38_hand_verified_resampling_breakout_and_atr_trailing_stop():
    # bar_days = 3, 20 bars = 60 complete days
    bar_days, n_bars, n_syms = 3, 20, len(runner.SPOT_SYMBOLS)
    n_days = n_bars * bar_days
    highs = np.full((n_days, n_syms), 102.0)
    lows = np.full((n_days, n_syms), 98.0)
    closes = np.full((n_days, n_syms), 100.0)
    # Bars 0..13 (warmup): TR = 4.0 every bar -> ATR(14) = 4.0, chan_high(10) = 102.0
    # Bar 14 (days 42..44, sig_day=44) on sym 0: breakout close = 104.0 (> 102.0), high=104, low=100 -> TR=4.0, ATR=4.0
    highs[42:45, 0], lows[42:45, 0], closes[42:45, 0] = 104.0, 100.0, 104.0
    # Bar 15 (days 45..47, sig_day=47) on sym 0: rallies to close = 110.0 -> peak_close=110.0, TR=6.0, ATR=(13*4+6)/14=4.142857
    highs[45:48, 0], lows[45:48, 0], closes[45:48, 0] = 110.0, 104.0, 110.0
    # Bar 16 (days 48..50, sig_day=50) on sym 0: holds close = 106.0; TR=4.0, ATR=(13*4+6)/14=4.142857 -> stop = 110 - 2*4.142857 = 101.714 < 106 -> HOLD
    highs[48:51, 0], lows[48:51, 0], closes[48:51, 0] = 109.0, 105.0, 106.0
    # Bar 17 (days 51..53, sig_day=53) on sym 0: drops to close = 100.0; TR=6.0, ATR=(12*4+2*6)/14=4.285714 -> stop = 110 - 2*4.285714 = 101.42857 > 100 -> EXIT!
    highs[51:54, 0], lows[51:54, 0], closes[51:54, 0] = 105.0, 100.0, 100.0

    actions = runner.signals_newi38(highs, lows, closes, bar_days=bar_days, atr_mult=2.0)
    nz = [(int(d), int(actions[d, 0])) for d in range(n_days) if actions[d, 0] != 0]
    assert nz == [(44, 1), (53, -1)]
    assert not actions[:, 1:].any()


@pytest.mark.parametrize("lag", [1, 2])
def test_newi04_prefix_invariance(lag):
    n_days, prefix = 220, 140
    rng = np.random.default_rng(104)
    rets = rng.normal(0.001, 0.03, size=(n_days, len(runner.UM_SYMBOLS)))
    closes = 100.0 * np.exp(np.cumsum(rets, axis=0))
    opens = closes * rng.uniform(0.99, 1.01, size=closes.shape)
    settlements = rng.normal(0.0001, 0.0005, size=(n_days, 3, len(runner.UM_SYMBOLS))) * closes[:, None, :]

    t1, r1 = runner.signals_newi04(closes[:-1], 28, (3, 5))
    p1 = runner.simulate_newi04(opens, closes, t1, r1, settlements, 3, 0.0006, lag)

    closes2, opens2, set2 = closes.copy(), opens.copy(), settlements.copy()
    closes2[prefix:] *= 1.8
    opens2[prefix:] *= 1.8
    set2[prefix:] = 0.05 * closes2[prefix:, None, :]
    t2, r2 = runner.signals_newi04(closes2[:-1], 28, (3, 5))
    p2 = runner.simulate_newi04(opens2, closes2, t2, r2, set2, 3, 0.0006, lag)

    np.testing.assert_array_equal(t1[:prefix], t2[:prefix])
    np.testing.assert_array_equal(r1[:prefix], r2[:prefix])
    assert p1.nav[:prefix] == p2.nav[:prefix]
    pre_fills = [f for f in p1.fills if f[0] < prefix]
    assert pre_fills
    assert pre_fills == [f for f in p2.fills if f[0] < prefix]


@pytest.mark.parametrize("bar_days", [3, 5, 7])
@pytest.mark.parametrize("lag", [1, 2])
def test_newi38_prefix_invariance(bar_days, lag):
    n_days, prefix = 420, 260
    rng = np.random.default_rng(138 + bar_days)
    t = np.arange(n_days)[:, None]
    wave = 0.35 * np.sin(2 * np.pi * t / 90.0 + np.arange(len(runner.SPOT_SYMBOLS)) * 0.4)
    noise = np.cumsum(rng.normal(0.001, 0.02, size=(n_days, len(runner.SPOT_SYMBOLS))), axis=0)
    closes = 100.0 * np.exp(wave + noise)
    opens = closes * 0.995
    highs = np.maximum(opens, closes) * 1.02
    lows = np.minimum(opens, closes) * 0.98

    a1 = runner.signals_newi38(highs[:-1], lows[:-1], closes[:-1], bar_days, 2.0)
    p1 = runner.simulate_newi38(opens, closes, a1, 0.0006, lag)

    opens2, highs2, lows2, closes2 = opens.copy(), highs.copy(), lows.copy(), closes.copy()
    opens2[prefix:] *= 2.1
    highs2[prefix:] *= 2.1
    lows2[prefix:] *= 2.1
    closes2[prefix:] *= 2.1
    a2 = runner.signals_newi38(highs2[:-1], lows2[:-1], closes2[:-1], bar_days, 2.0)
    p2 = runner.simulate_newi38(opens2, closes2, a2, 0.0006, lag)

    np.testing.assert_array_equal(a1[:prefix], a2[:prefix])
    assert p1.nav[:prefix] == p2.nav[:prefix]
    pre_fills = [f for f in p1.fills if f[0] < prefix]
    assert pre_fills
    assert pre_fills == [f for f in p2.fills if f[0] < prefix]


@pytest.mark.parametrize("fee", [0.0006, 0.0012])
def test_newi04_hysteresis_no_churn_direct_flip_funding_and_cost2x(fee):
    # 5 days (0..4, final=4), 4 synthetic symbols, K_in=1
    opens = np.full((5, 4), 100.0)
    opens[2] = [110.0, 100.0, 90.0, 100.0]
    opens[4] = [120.0, 100.0, 108.0, 100.0]
    closes = opens.copy()
    targets = np.zeros((4, 4), dtype=int)
    is_rebal = np.zeros(4, dtype=bool)
    # Day 0 -> Day 1: sym 0 long (+1), sym 2 short (-1)
    targets[0] = [1, 0, -1, 0]
    is_rebal[0] = True
    # Day 1 -> Day 2: sym 0 HELD (+1, zero churn), sym 2 FLIPS directly -1 -> +1 (exit + re-entry!), sym 3 short (-1)
    targets[1] = [1, 0, 1, -1]
    is_rebal[1] = True
    settlements = np.zeros((5, 3, 4))
    settlements[1, 0, :] = 50.0   # 00Z before day-1 entry: must NOT charge new positions
    settlements[1, 1, 0] = 0.5    # 08Z day 1: newly entered sym 0 pays 0.5 * qty
    settlements[2, 0, 0] = 1.0    # 00Z day 2: sym 0 long pays 1.0 * qty
    settlements[2, 0, 2] = 2.0    # 00Z day 2: sym 2 short receives 2.0 * |qty| before flipping
    settlements[2, 1, 2] = 1.0    # 08Z day 2: flipped sym 2 LONG pays 1.0 * new_qty (exited short does NOT)
    settlements[4, 0, 0] = 0.5    # 00Z final day: applies before liquidation
    settlements[4, 1:, :] = 999.0 # 08Z/16Z final day: MUST NEVER apply after liquidation

    path = runner.simulate_newi04(opens, closes, targets, is_rebal, settlements, k_in=1, fee=fee, lag=1)
    assert not path.failed
    # Sym 0 held untouched across day 2 rebal
    assert [(d, act) for d, i, act, _, _ in path.fills if i == 0] == [(1, "entry"), (4, "exit")]
    # Sym 2 directly flipped on day 2: short entry(1) -> exit(2) -> long entry(2) -> exit(4)
    assert [(d, act, int(np.sign(q))) for d, i, act, _, q in path.fills if i == 2] == [
        (1, "entry", -1), (2, "exit", -1), (2, "entry", 1), (4, "exit", 1),
    ]
    assert path.nav[-1] == pytest.approx(1.0 + sum(p for p, _, _ in path.trades), abs=1e-12)
    # Exact first sym 2 short leg PnL (funding stays unchanged between fee=6bp and cost_2x=12bp!)
    m2 = 0.5 / (1.0 + fee)
    q2 = -m2 / 100.0
    expected_pnl2 = q2 * (90.0 - 100.0) - (q2 * 2.0) - m2 * fee - abs(q2) * 90.0 * fee
    assert [p for p, _, idx in path.trades if idx == 2][0] == pytest.approx(expected_pnl2, abs=1e-12)


def test_negative_cash_and_dust_skip_guard():
    # Direct dust check on _allocate_entries: 0 < margin <= 1e-12 must return []
    assert runner._allocate_entries([(0, 1)], target_margin=0.25, cash=5e-13, fee=0.0006) == []
    assert runner._allocate_entries([(0, 1)], target_margin=0.25, cash=-0.1, fee=0.0006) == []
    # Never upscale above target_margin even when cash is huge
    alloc = runner._allocate_entries([(0, 1)], target_margin=0.125, cash=10.0, fee=0.0006)
    assert alloc == [(0, 1, pytest.approx(0.125))]

    # Simulator negative-cash check under heavy cross-margin funding
    opens = np.full((4, 4), 100.0)
    closes = opens.copy()
    targets = np.zeros((3, 4), dtype=int)
    is_rebal = np.zeros(3, dtype=bool)
    targets[0] = [1, 0, -1, 0]
    is_rebal[0] = True
    targets[1] = [1, 1, -1, 0]
    is_rebal[1] = True
    settlements = np.zeros((4, 3, 4))
    settlements[1, 1, 0] = 5.0
    path = runner.simulate_newi04(opens, closes, targets, is_rebal, settlements, k_in=1, fee=0.0006, lag=1)
    assert not path.failed
    assert all(f[1] != 1 for f in path.fills)
    assert path.nav[-1] == pytest.approx(1.0 + sum(p for p, _, _ in path.trades), abs=1e-12)


def test_newi38_delay_boundary_unheld_exit_and_conservation():
    opens = np.full((6, 8), 100.0)
    opens[3, 0] = 120.0
    closes = opens.copy()
    actions = np.zeros((5, 8), dtype=int)
    actions[0, 0] = 1   # lag=2 -> enters day 2
    actions[0, 1] = -1  # unheld EXIT -> no-op
    actions[1, 0] = -1  # lag=2 -> exits day 3 at 120
    actions[3, 2] = 1   # lag=2 -> exec day 5 == final -> MUST NOT ENTER
    path = runner.simulate_newi38(opens, closes, actions, fee=0.0006, lag=2)
    assert not path.failed
    assert [(d, idx, act) for d, idx, act, _, _ in path.fills] == [(2, 0, "entry"), (3, 0, "exit")]
    assert len(path.trades) == 1
    assert path.nav[-1] == pytest.approx(1.0 + path.trades[0][0], abs=1e-12)


def test_scoring_summaries_flatness_promotable_and_top3():
    trades = [(0.10, 0.2, 0), (0.08, 0.2, 1), (0.05, 0.2, 2), (0.04, 0.2, 3), (-0.02, 0.2, 4)]
    syms = ("A", "B", "C", "D", "E")
    ev, pf = runner._top3_excluded_metrics(trades, syms)
    assert ev == pytest.approx(500.0) and pf == pytest.approx(2.0)
    assert runner._top3_excluded_metrics(trades[:3], syms) == (None, None)

    # All-loss path -> positive_pnl_share must be None
    loss_path = runner.PathResult([0.95, 0.90], [(-0.10, 0.5, 0)], [], failed=False)
    dates = pd.to_datetime([runner.START_04, runner.START_04 + runner.DAY], unit="ms", utc=True)
    scored_loss = runner.score(loss_path, dates, syms, -0.5, None)
    assert scored_loss["positive_pnl_share"] is None

    # NAV_FAIL path
    failed = runner.PathResult([], [], [], failed=True)
    assert runner.score(failed, dates, syms, -0.5, None)["status"] == "NAV_FAIL"

    # Summaries: sharp center spike (flatness < 0.7) -> winner_promotable MUST be False
    def make_cell(fam, cid, x, y, net):
        scen = {"status": "NAV_FAIL" if net is None else "OK", "trades": 10 if net is not None else None,
                "pf": 1.5 if net is not None else None, "ev_bp": 50.0 if net is not None else None,
                "mdd": 0.1 if net is not None else None, "net_return": net}
        return {"id": cid, "family": fam, "axis_a": x, "axis_b": y, "x": x, "y": y,
                "base": scen, "cost_2x": scen, "delay_1bar": scen}

    # NEWI-04: center (1,1) wins (+1.0), only 2/8 neighbors >= 0.5 (1 neighbor NAV_FAIL) -> flatness 0.25 -> promotable False
    c04 = [make_cell("NEWI-04", f"I04-{3*x+y+1:02}", x, y,
                     1.0 if (x, y) == (1, 1) else (None if (x, y) == (0, 0) else (0.6 if (x, y) in ((0, 1), (1, 0)) else 0.1)))
           for x in range(3) for y in range(3)]
    # NEWI-38: center (1,1) wins (+1.0), 6/8 neighbors >= 0.5 -> flatness 0.75 -> promotable True
    c38 = [make_cell("NEWI-38", f"I38-{3*x+y+1:02}", x, y,
                     1.0 if (x, y) == (1, 1) else (0.1 if (x, y) in ((0, 0), (2, 2)) else 0.6))
           for x in range(3) for y in range(3)]
    fams = runner.summaries(c04 + c38)
    assert fams["NEWI-04"]["winner"] == "I04-05" and fams["NEWI-04"]["winner_promotable"] is False
    assert c04[4]["flatness"] == pytest.approx(2 / 8) and c04[4]["flatness_pass"] is False
    assert fams["NEWI-38"]["winner"] == "I38-05" and fams["NEWI-38"]["winner_promotable"] is True
    assert c38[4]["flatness"] == pytest.approx(6 / 8) and c38[4]["flatness_pass"] is True


def test_manifest_validation_exclusive_output_and_path_guard(fixture_root, monkeypatch):
    assert runner.digest(Path(runner.__file__).with_name(runner.FROZEN)) == runner.FROZEN_SHA256

    key = "crypto/binance/example.parquet"
    path = fixture_root / "example.parquet"
    path.write_bytes(b"synthetic")
    good_row = {"key": f"raw/{key}", "size_bytes": path.stat().st_size, "sha256": runner.digest(path)}
    specs = [(None, None, None, key, path)]

    def write_manifest(rows):
        with (fixture_root / "MANIFEST.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["key", "size_bytes", "sha256"])
            writer.writeheader()
            writer.writerows(rows)

    write_manifest([good_row])
    assert len(runner.verify_inputs(fixture_root, specs)) == 1

    # Duplicate manifest key -> fail
    write_manifest([good_row, good_row])
    with pytest.raises(ValueError, match="duplicate manifest key"):
        runner.verify_inputs(fixture_root, specs)

    # Missing manifest entry -> fail
    write_manifest([])
    with pytest.raises(ValueError, match="missing manifest entries"):
        runner.verify_inputs(fixture_root, specs)

    # Same size, wrong SHA -> fail
    write_manifest([good_row])
    path.write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="size/checksum mismatch"):
        runner.verify_inputs(fixture_root, specs)

    # Different size -> fail
    path.write_bytes(b"synthetic-longer-size")
    with pytest.raises(ValueError, match="size/checksum mismatch"):
        runner.verify_inputs(fixture_root, specs)

    # Non-regular file (directory) -> fail
    path.unlink()
    path.mkdir()
    with pytest.raises(ValueError, match="size/checksum mismatch"):
        runner.verify_inputs(fixture_root, specs)

    out = fixture_root / "result.json"
    runner.write_output(out, '{"ok":true}\n')
    with pytest.raises(FileExistsError):
        runner.write_output(out, '{"ok":false}\n')

    link = fixture_root / "link"
    link.symlink_to(fixture_root, target_is_directory=True)
    with pytest.raises((RuntimeError, ValueError), match="symlink"):
        runner.data_path(link / "x")
    with pytest.raises((RuntimeError, ValueError)):
        runner.data_path(fixture_root / ".." / "x")
    monkeypatch.setenv("TRADING_DATA_DIR", "/tmp/wrong")
    with pytest.raises(ValueError, match="TRADING_DATA_DIR"):
        runner.data_path(fixture_root)
    monkeypatch.delenv("TRADING_DATA_DIR")
    with pytest.raises(ValueError, match="TRADING_DATA_DIR"):
        runner.data_path(fixture_root)


def test_main_cli_guards_and_end_to_end_json(fixture_root, monkeypatch):
    raw = fixture_root / "raw"
    raw.mkdir()
    out = fixture_root / "out.json"

    # Bad extension (.csv) -> exit 2
    monkeypatch.setattr(sys, "argv", ["i_crypto_stage1.py", "--data-root", str(raw), "--out", str(fixture_root / "out.csv")])
    with pytest.raises(SystemExit) as exc:
        runner.main()
    assert exc.value.code == 2

    # Output inside raw/ -> exit 2
    monkeypatch.setattr(sys, "argv", ["i_crypto_stage1.py", "--data-root", str(raw), "--out", str(raw / "out.json")])
    with pytest.raises(SystemExit) as exc:
        runner.main()
    assert exc.value.code == 2

    # Frozen PREREG SHA mismatch -> exit 2
    monkeypatch.setattr(runner, "FROZEN_SHA256", "0" * 64)
    monkeypatch.setattr(sys, "argv", ["i_crypto_stage1.py", "--data-root", str(raw), "--out", str(out)])
    with pytest.raises(SystemExit) as exc:
        runner.main()
    assert exc.value.code == 2


def test_full_18_cell_synthetic_evaluation_and_main_output(fixture_root, monkeypatch):
    rng = np.random.default_rng(20261205)
    um_index = np.arange(runner.START_04, runner.LAST_OPEN + 1, runner.DAY)
    um_bars, um_cf = {}, {}
    for i, sym in enumerate(runner.UM_SYMBOLS):
        t = np.arange(len(um_index))
        drift = 0.0005 + 0.0003 * np.sin(2 * np.pi * t / 180.0 + i * 0.5)
        close = 100.0 * np.exp(np.cumsum(drift + rng.normal(0.0, 0.025, len(um_index))))
        um_bars[sym] = pd.DataFrame({
            "open": close * 0.995, "high": close * 1.02, "low": close * 0.98, "close": close,
        }, index=um_index)
        um_cf[sym] = pd.Series(dtype=float)

    spot_index = np.arange(runner.START_38, runner.LAST_OPEN + 1, runner.DAY)
    spot_bars = {}
    for i, sym in enumerate(runner.SPOT_SYMBOLS):
        t = np.arange(len(spot_index))
        wave = 0.4 * np.sin(2 * np.pi * t / 120.0 + i * 0.7)
        close = 100.0 * np.exp(wave + np.cumsum(rng.normal(0.0004, 0.022, len(spot_index))))
        spot_bars[sym] = pd.DataFrame({
            "open": close * 0.995, "high": close * 1.025, "low": close * 0.975, "close": close,
        }, index=spot_index)

    raw = fixture_root / "raw"
    raw.mkdir()
    out = fixture_root / "stage1_out.json"
    monkeypatch.setattr(runner, "verify_inputs", lambda _raw, _specs: {"raw/synthetic": {"bytes": 1, "sha256": "a" * 64}})
    monkeypatch.setattr(runner, "load_inputs", lambda _specs: (um_bars, um_cf, spot_bars))
    monkeypatch.setattr(sys, "argv", ["i_crypto_stage1.py", "--data-root", str(raw), "--out", str(out)])
    runner.main()

    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["scope"] == "TRAIN_ONLY_NOT_G"
    assert report["prereg_sha256"] == runner.FROZEN_SHA256
    assert report["code_sha256"] == runner.digest(Path(runner.__file__))
    cells = report["cells"]
    assert len({c["id"] for c in cells}) == 18
    assert [c["neighbors"] for c in cells[:9]] == [3, 5, 3, 5, 8, 5, 3, 5, 3]
    assert [c["neighbors"] for c in cells[9:]] == [3, 5, 3, 5, 8, 5, 3, 5, 3]
    assert all(c["base"]["2018_relative"] is None for c in cells[:9])
    assert all(c["base"]["2018_relative"] is not None for c in cells[9:])
    assert all(all(c[s]["trades"] > 0 for s in runner.SCENARIOS) for c in cells)
    assert set(report["families"].keys()) == {"NEWI-04", "NEWI-38"}
    assert "warmup_days_45_75_105" in report["benchmarks"]["newi38_btc_spot_2018_note"]
