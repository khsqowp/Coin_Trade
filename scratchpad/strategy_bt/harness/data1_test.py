"""Offline DATA1 safety, provenance and temporal regression checks."""
import io
import unittest
from unittest.mock import patch
import zipfile

import numpy as np
import pandas as pd

from data1_archive import archive_key, daily_jobs, daily_key, parse, paths
from data1_panel import MS_DAY, align_funding, panel_arrays, validate_daily


def z(body):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("BTCUSDT-1d-2020-10.csv", body)
    return buffer.getvalue()


class Data1Tests(unittest.TestCase):
    def setUp(self):
        self.start = pd.Timestamp("2020-10-01", tz="UTC").value // 1_000_000

    def raw(self, offset=0, high=3):
        t = self.start + offset * MS_DAY
        return f"{t},2,{high},1,2,4,{t + MS_DAY - 1},8,1,1,1,0\n"

    def test_paths_reject_wrong_environment(self):
        with patch.dict("os.environ", {"TRADING_DATA_DIR": ""}):
            with self.assertRaises(RuntimeError):
                paths()

    def test_month_and_symbol_allowlist(self):
        for month in ("2019-08", "2020-11", "2023-11", "2026-06"):
            with self.assertRaises(ValueError):
                archive_key("klines", "BTCUSDT", month)
        with self.assertRaises(ValueError):
            archive_key("klines", "../BTCUSDT", "2020-10")

    def test_wrong_month_bad_width_and_duplicate_rejected(self):
        for raw in (self.raw(31), self.raw().rstrip() + ",0", self.raw() * 2,
                    self.raw(1) + self.raw()):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse(z(raw), "klines", "BTCUSDT", "2020-10")

    def test_invalid_ohlc_rejected(self):
        daily = parse(z(self.raw(high=1)), "klines", "BTCUSDT", "2020-10")
        with self.assertRaises(ValueError):
            validate_daily(daily)

    def test_daily_fallback_jobs_have_fixed_endpoints(self):
        jobs = daily_jobs()
        self.assertEqual(len(jobs), 244)
        self.assertEqual(jobs[0], ("BTCUSDT", "2019-09-01"))
        self.assertEqual(jobs[-1], ("BCHUSDT", "2019-12-31"))
        self.assertTrue(all(daily_key(sym, day).endswith(f"{day}.zip") for sym, day in jobs))
        with self.assertRaises(ValueError):
            daily_key("BTCUSDT", "2020-11-01")

    def test_funding_reads_previous_minute_and_preserves_missing(self):
        t = self.start + 8 * 3_600_000
        f = pd.DataFrame({"calc_time": [t + 1], "funding_interval_hours": [8],
                          "last_funding_rate": [0.001]})
        m = pd.DataFrame({"open_time": [t - 60_000, t], "close": [10, 999]})
        self.assertEqual(align_funding(f, m).settlement_per_unit.iloc[0], 0.01)
        self.assertTrue(np.isnan(align_funding(f, m.tail(1)).settlement_per_unit.iloc[0]))

    def test_future_mutation_cannot_change_past_arrays_or_eligibility(self):
        daily = parse(z("".join(self.raw(i) for i in range(24))), "klines", "BTCUSDT", "2020-10")
        daily["symbol"] = "BTCUSDT"
        daily["date"] = pd.to_datetime(daily.open_time, unit="ms", utc=True)
        daily["tradable"], daily["qvol_eff"], daily["funding"] = True, 2_000_000.0, 0.001
        fund = pd.DataFrame(columns=["scheduled_ms", "symbol", "settlement_per_unit"])
        before = panel_arrays(daily, fund, "2020-10-01", "2020-10-24")
        daily.loc[15:, ["open", "close", "volume", "qvol_eff", "funding"]] = 0
        daily.loc[15:, "tradable"] = False
        after = panel_arrays(daily, fund, "2020-10-01", "2020-10-24")
        for key in ("opens", "closes", "funding", "eligible", "volume", "tradable", "qvol_eff"):
            np.testing.assert_array_equal(before[key][:15], after[key][:15])
        self.assertTrue(before["eligible"][14, 0])
        self.assertTrue(np.isnan(before["settlements"]).all())
        self.assertEqual(before["closes"][-1, 0], before["opens"][-1, 0])

    def test_daily_epoch_ms(self):
        daily = parse(z(self.raw()), "klines", "BTCUSDT", "2020-10")
        daily = daily.assign(symbol="BTCUSDT", date=pd.to_datetime(daily.open_time, unit="ms", utc=True),
                             tradable=True, qvol_eff=8.0, funding=np.nan)
        fund = pd.DataFrame(columns=["scheduled_ms", "symbol", "settlement_per_unit"])
        a = panel_arrays(daily, fund, "2020-10-01", "2020-10-02")
        np.testing.assert_array_equal(a["index_ms"], [self.start, self.start + MS_DAY])

    def test_delisted_carry_bar_cannot_create_final_open(self):
        daily = parse(z(self.raw(8) + self.raw(9)), "klines", "BTCUSDT", "2020-10")
        daily = daily.assign(symbol="LENDUSDT", date=pd.to_datetime(daily.open_time, unit="ms", utc=True),
                             tradable=[True, False], contract_live=[True, False],
                             utc_open_observed=1, qvol_eff=[8.0, np.nan], funding=np.nan)
        fund = pd.DataFrame(columns=["scheduled_ms", "symbol", "settlement_per_unit"])
        a = panel_arrays(daily, fund, "2020-10-09", "2020-10-10")
        self.assertTrue(a["open_available"][0, 0])
        self.assertFalse(a["open_available"][1, 0])
        self.assertFalse(a["tradable"][1, 0])
        self.assertEqual(a["delist_day"][0], 1)


if __name__ == "__main__":
    unittest.main()
