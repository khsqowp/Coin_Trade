"""Synthetic-only tests for the fixed TRAIN runner."""

import csv
import json
import os
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import f_stage1 as runner


@pytest.fixture
def fixture_root():
    root = runner.data_path(Path(os.environ["TRADING_DATA_DIR"]))
    with tempfile.TemporaryDirectory(prefix="f-stage1-test-", dir=root) as directory:
        yield Path(directory)


def write_prices(path, times, prices):
    pq.write_table(pa.table({"open_time": times, **{field: prices for field in runner.OHLC}}), path)


def test_mixed_november_price_and_funding_rows_are_excluded(fixture_root):
    month = pd.Period("2023-11", freq="M")
    start, _ = runner.month_range(month)
    times = np.r_[np.arange(start, runner.LAST_OPEN + runner.MINUTE, runner.MINUTE),
                  runner.LAST_OPEN + runner.MINUTE, runner.TRAIN_CUTOFF]
    path = fixture_root / "mixed.parquet"
    prices = np.full(len(times), 100.0)
    write_prices(path, times, prices)
    before = runner.read_month(path, month, runner.PRICE)
    prices[-2:] = [-500.0, np.nan]
    write_prices(path, times, prices)
    pd.testing.assert_frame_equal(runner.read_month(path, month, runner.PRICE), before)
    assert before.index[-1] == runner.LAST_OPEN
    assert len(runner.reduce_prices(before)[0]) == 5

    funding = fixture_root / "funding.parquet"
    times = [runner.LAST_OPEN + 1000, runner.LAST_OPEN + runner.FUNDING_STEP, runner.TRAIN_CUTOFF]
    pq.write_table(pa.table({"calc_time": times, "funding_interval_hours": [8, 4, 2],
                             "last_funding_rate": [0.001, np.nan, 20.0]}), funding)
    result = runner.read_month(funding, month, runner.FUNDING)
    assert result.index.tolist() == times[:1]


def test_only_frozen_months_are_opened(fixture_root, monkeypatch):
    specs = list(runner.input_specs(fixture_root))
    assert len(specs) == 188
    assert {str(month) for _, _, month, _, _ in specs} == {str(month) for month in runner.MONTHS}
    assert all(path.is_relative_to(fixture_root) for _, _, _, _, path in specs)

    def unexpected_read(*args, **kwargs):
        pytest.fail("post-TRAIN file was opened")

    monkeypatch.setattr(runner.pq, "read_table", unexpected_read)
    with pytest.raises(ValueError, match="outside TRAIN"):
        runner.read_month(fixture_root / "2026-06.parquet", pd.Period("2026-06"), runner.PRICE)


def test_incomplete_day_fails_closed(fixture_root):
    month = pd.Period("2023-11", freq="M")
    start, _ = runner.month_range(month)
    times = np.arange(start, runner.LAST_OPEN, runner.MINUTE)
    path = fixture_root / "missing.parquet"
    write_prices(path, times, np.ones(len(times)))
    with pytest.raises(ValueError, match="missing, disordered"):
        runner.read_month(path, month, runner.PRICE)


def test_funding_requires_complete_settlements_and_prior_close():
    expected = np.arange(runner.START + runner.FUNDING_STEP, runner.LAST_OPEN + 1, runner.FUNDING_STEP)
    marks = pd.Series(100.0, index=expected)
    funding = pd.DataFrame({"last_funding_rate": 0.001, "funding_interval_hours": 8}, index=expected + 500)
    cashflows = runner.funding_cashflow(funding, marks)
    assert cashflows.index[-1] == runner.LAST_OPEN
    assert cashflows.iloc[-1] == pytest.approx(0.1)
    with pytest.raises(ValueError, match="invalid 8-hour"):
        runner.funding_cashflow(funding.iloc[:-1], marks)
    with pytest.raises(ValueError, match="pre-settlement"):
        runner.funding_cashflow(funding, marks.iloc[:-1])


@pytest.mark.parametrize("family,a,b", [(76, 70, 200), (77, 0.5, 4)])
@pytest.mark.parametrize("lag", [1, 2])
def test_signal_fill_and_nav_prefix_invariance(family, a, b, lag):
    size, prefix = 330, 272
    dates = runner.START + np.arange(size) * runner.DAY
    rng = np.random.default_rng(850)
    close = 100 * np.exp(np.cumsum(rng.uniform(0.001, 0.013, size)))
    frame = pd.DataFrame({"open": close * 0.98, "high": close * 1.0001,
                          "low": close * 0.979, "close": close}, index=dates)
    bars = {symbol: frame.copy() for symbol in runner.SYMBOLS}
    future = {symbol: daily.copy() for symbol, daily in bars.items()}
    for daily in future.values():
        daily.iloc[prefix:] *= 1.6

    def run(inputs, settlements):
        directions, vols = runner.signals(inputs, family, a, b)
        opens, closes = (np.column_stack([daily[field] for daily in inputs.values()])
                         for field in ("open", "close"))
        replay = runner.simulate(family, opens, closes, directions, vols, settlements, 0.0006, lag)
        return directions, replay

    settlements = np.zeros((size, 3, 2))
    directions, original = run(bars, settlements)
    settlements[prefix:] = 0.02
    changed_directions, changed = run(future, settlements)
    np.testing.assert_array_equal(directions[:prefix], changed_directions[:prefix])
    assert original.nav[:prefix] == changed.nav[:prefix]
    original_fills = [fill for fill in original.fills if fill[0] < prefix]
    assert original_fills
    assert original_fills == [fill for fill in changed.fills if fill[0] < prefix]


@pytest.mark.parametrize("lag,commission", [(1, 0.0006), (1, 0.0012), (2, 0.0006)])
def test_expiry_next_open_fee_and_signed_funding(lag, commission):
    opens = np.full((25, 2), 100.0)
    closes = opens.copy()
    signals = np.zeros_like(opens, dtype=int)
    signals[0] = [1, -1]
    expiry = lag + 20
    opens[expiry] = [120.0, 80.0]
    settlements = np.zeros((25, 3, 2))
    settlements[lag, 0] = 100.0  # New trades do not pay at entry.
    settlements[expiry, 0] = [2.0, 3.0]  # Closing quantity still pays at expiry.
    path = runner.simulate(77, opens, closes, signals, np.ones_like(opens), settlements, commission, lag)
    assert [(day, action) for day, _, action, _, _ in path.fills] == [
        (lag, "entry"), (lag, "entry"), (expiry, "exit"), (expiry, "exit"),
    ]
    margin, qty = 0.125, 0.00125
    expected = [qty * 18 - (margin + qty * 120) * commission,
                qty * 23 - (margin + qty * 80) * commission]
    assert [pnl for pnl, _ in path.trades] == pytest.approx(expected)
    assert path.nav[-1] == pytest.approx(1 + sum(expected))


def test_manifest_mismatch_and_exclusive_output(fixture_root):
    key = "crypto/binance/example.parquet"
    path = fixture_root / "example.parquet"
    path.write_bytes(b"synthetic")
    row = {"key": f"raw/{key}", "size_bytes": path.stat().st_size, "sha256": runner.digest(path)}
    specs = [(None, None, None, key, path)]
    with (fixture_root / "MANIFEST.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row)
        writer.writeheader()
        writer.writerow(row)
    assert len(runner.verify_inputs(fixture_root, specs)) == 1
    path.write_bytes(b"synthetic-corrupt")
    with pytest.raises(ValueError, match="checksum mismatch"):
        runner.verify_inputs(fixture_root, specs)
    out = fixture_root / "result.json"
    runner.write_output(out, '{"ok":true}')
    with pytest.raises(FileExistsError):
        runner.write_output(out, '{"ok":false}')
    assert json.loads(out.read_text()) == {"ok": True}


def test_path_guard(fixture_root, monkeypatch):
    link = fixture_root / "link"
    link.symlink_to(fixture_root, target_is_directory=True)
    with pytest.raises((RuntimeError, ValueError), match="symlink"):
        runner.data_path(link / "x")
    with pytest.raises((RuntimeError, ValueError)):
        runner.data_path(fixture_root / ".." / "x")
    monkeypatch.delenv("TRADING_DATA_DIR")
    with pytest.raises(ValueError, match="TRADING_DATA_DIR"):
        runner.data_path(fixture_root)


def test_evaluation_reports_all_cells_and_formats():
    index = np.arange(runner.START, runner.LAST_OPEN + 1, runner.DAY)
    rng = np.random.default_rng(55)
    close = 100 * np.exp(np.cumsum(rng.normal(0.002, 0.025, len(index))))
    frame = pd.DataFrame({"open": close * 0.94, "high": close * 1.001,
                          "low": close * 0.939, "close": close}, index=index)
    bars = {symbol: frame.copy() for symbol in runner.SYMBOLS}
    funding = {symbol: pd.Series(dtype=float) for symbol in runner.SYMBOLS}
    cells, _ = runner.evaluate(bars, funding)
    families = runner.summaries(cells)
    assert len({cell["id"] for cell in cells}) == 18
    assert [cell["neighbors"] for cell in cells[:9]] == [3, 5, 3, 5, 8, 5, 3, 5, 3]
    assert all(all(cell[name]["trades"] > 0 for name in runner.SCENARIOS) for cell in cells)
    report = {"scope": "TRAIN_ONLY_NOT_G", "cells": cells, "families": families}
    assert len(json.loads(runner.output_text(report, ".json"))["cells"]) == 18
    assert len(list(csv.DictReader(runner.output_text(report, ".csv").splitlines()))) == 18
