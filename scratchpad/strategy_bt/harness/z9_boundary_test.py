"""Run boundary-safe portions of previously blocked regression suites."""
import importlib
import unittest

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from pyarrow import compute as pc

import h6_test
import h7_test
import x1_panel
import x2_test
from ba2_loaders import require_comment_free_npz
from research_paths import require_within_trading_data


def preflight_x1():
    base = x1_panel.early_dir()
    expected = pd.date_range("2019-12-31", "2020-10-31", tz="UTC")
    with require_within_trading_data(base / "data1_daily_arrays.npz").open("rb") as stream:
        require_comment_free_npz(stream)
        stream.seek(0)
        with np.load(stream, allow_pickle=False) as archive:
            dates = pd.DatetimeIndex(pd.to_datetime(archive["index_ms"], unit="ms", utc=True))
            if not dates.equals(expected):
                raise ValueError("unexpected X1 calendar")
    metadata = pq.read_metadata(require_within_trading_data(base / "data1_funding.parquet"))
    column = metadata.schema.names.index("scheduled_ms")
    start = expected[0].value // 10**6
    stop = expected[-1].value // 10**6 + x1_panel.DAY_MS
    for index in range(metadata.num_row_groups):
        stats = metadata.row_group(index).column(column).statistics
        if stats is None or not stats.has_min_max or not start <= stats.min <= stats.max < stop:
            raise ValueError("uncertified X1 funding row group")


class H6Safe(h6_test.H6Tests):
    @classmethod
    def setUpClass(cls):
        module = h6_test.H6
        root = module._td_root() / "aws_sprint/u/raw"
        for key in (module.lane_u.KEY, module.lane_u.CBOE):
            source = require_within_trading_data(root / key)
            metadata = pq.read_metadata(source)
            date_column = metadata.schema.names.index("date")
            for index in range(metadata.num_row_groups):
                stats = metadata.row_group(index).column(date_column).statistics
                if stats is None or not stats.has_min_max:
                    dates = pq.ParquetFile(source).read_row_group(index, columns=["date"])[0]
                    if dates.null_count or pc.max(dates).as_py() > pd.Timestamp("2018-10-26"):
                        raise ValueError("uncertified H6 TRAIN dates")
                elif pd.Timestamp(stats.max) > pd.Timestamp("2018-10-26"):
                    raise ValueError("uncertified H6 TRAIN row group")
        super().setUpClass()


class H7Safe(h7_test.TestH7CrossMarket):
    @classmethod
    def setUpClass(cls):
        cls.us_c = pd.DataFrame({"SPY": [100., 101., 102., 103.]},
                                index=pd.to_datetime(["2017-11-21", "2017-11-22",
                                                      "2017-11-24", "2017-11-27"]))
        cls.btc_cm = pd.DataFrame({"close": [100., 101.]},
                                  index=pd.date_range("2018-10-25", periods=2, tz="UTC"))

    test_calendar_btc_utc_to_us_excludes_same_day_and_captures_weekend = None
    test_group_a_causality_real_spot_and_synthetic_um = None
    test_group_b_causality_and_bounds_real_data = None


def load_tests(loader, tests, pattern):
    preflight_x1()
    x1 = importlib.import_module("x1_test")
    tests.addTests(loader.loadTestsFromModule(x1))
    tests.addTests(loader.loadTestsFromModule(x2_test))
    return tests


if __name__ == "__main__":
    unittest.main()
