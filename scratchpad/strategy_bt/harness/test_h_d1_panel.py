"""Regression checks for D1 bounds, funding, and synchronous liquidation."""
import io
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

import h_d1_panel as d1
import h_d1_paired as paired
from h_d1_download import download
from test_h10_delisted_panel import _make_synthetic_dynamic_panel


class TestD1(unittest.TestCase):
    def test_reject_november_before_any_path_access(self):
        with self.assertRaisesRegex(ValueError, "month outside"):
            download(None, ("data/spot/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-2023-11.zip", 1))

    def test_frozen_baseline_no_delist_parity(self):
        dynamic = d1.H10.wrap_base_panel(d1.load_baselines()["um"])
        legacy = d1.evaluate("I37-05", dynamic)
        current = d1.evaluate("I37-05", dynamic, {})
        for name in d1.H.SCENARIOS:
            for metric in ("net_return", "mdd", "pf", "trades"):
                self.assertAlmostEqual(legacy[name][metric], current[name][metric], places=10)

    def test_assets_are_absent_before_listing_and_after_last_trade(self):
        base = d1.load_baselines()["spot"]
        sample = pd.DataFrame({
            "open": [5, np.nan, 8], "high": [6, np.nan, 9], "low": [3, np.nan, 7],
            "close": [4, np.nan, 7], "volume": [1, np.nan, 2], "quote": [5, np.nan, 16],
        }, index=base.index_ms[20:23]).reindex(base.index_ms[:-1])
        original = d1.H10.wrap_base_panel(base)
        tradable = original.tradable.copy()
        mark_opens, mark_closes = original.mark_opens.copy(), original.mark_closes.copy()
        mark_opens[:, -1] = np.nan
        mark_closes[:, -1] = np.nan
        end = d1.add_history(base, -1, sample, {}, tradable, mark_opens, mark_closes)
        self.assertEqual(end, 22)
        np.testing.assert_array_equal(np.flatnonzero(tradable[:, -1]), [20, 22])
        np.testing.assert_equal(mark_closes[19:24, -1], [np.nan, 4, 4, 7, np.nan])

    def test_actual_funding_prices_and_events_are_bounded(self):
        start = int(pd.Timestamp("2022-11-01", tz="UTC").timestamp() * 1000)
        times = [start + n * 3_600_000 for n in (0, 8, 12, 16, 20)]
        source = "calc_time,funding_interval_hours,last_funding_rate\n"
        source += "".join(f"{t},4,0.01\n" for t in times)
        zipfile = MagicMock()
        zipfile.__enter__.return_value = zipfile
        zipfile.namelist.return_value = ["sample.csv"]
        zipfile.open.return_value = io.BytesIO(source.encode())
        with patch.object(d1, "ZipFile", return_value=zipfile):
            by_day, sources = d1.cashflows(
                [Path("TEST-fundingRate-2022-11.zip")],
                pd.Series({times[0]: 100.0, times[1]: 120.0}),
                pd.Series({times[2]: 110.0}), start, times[3],
            )
        np.testing.assert_allclose(by_day[start][0], [1, 2.3, 0])
        self.assertEqual(sources, {"mark": 2, "trade": 1, "missing": 1})

    def test_delist_hedge_uses_same_minute_and_no_later_funding(self):
        original = _make_synthetic_dynamic_panel()
        panel = original.panel
        day, col = 95, 8
        panel.settlements[day, :, 0] = [0, 0.01, 999]
        panel.settlements[day, :, col] = [0, 0.02, 0]
        dyn = replace(original, coin_meta={panel.symbols[col]: {"last_active_utc": "2021-02-04T10:00:00Z"}})
        entries = np.zeros((panel.n_complete, 1), dtype=np.int8)
        entries[day - 1, 0] = 1
        exits = np.zeros_like(entries, dtype=bool)
        betas = np.ones_like(entries, dtype=float)
        result, events = paired.simulate(dyn, (exits, entries, betas, (col,), (panel.symbols[col],)),
                                         {col: (105.0, 1)}, 0.0006, 1)
        self.assertFalse(result.failed)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["btc_close_at_exit"], 105.0)
        self.assertAlmostEqual(events[0]["last_close"], panel.closes[day, col])
        self.assertAlmostEqual(sum(pnl for pnl, _, _ in result.trades), result.nav[-1] - 1, places=12)


if __name__ == "__main__":
    unittest.main()
