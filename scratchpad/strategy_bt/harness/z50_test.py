"""Z50 tests: pre2020 panel layout vs z34, missing marks, and the 2020 date guard. In-memory only."""
import io, zipfile

import numpy as np
import pandas as pd
import pytest

import z50_panel as P


def _zip(rows):
    buf = io.BytesIO()
    text = "\n".join(",".join(map(str, r)) for r in rows) + "\n"
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("x.csv", text)
    buf.seek(0)
    return buf


def _row(day, o=1.0, c=2.0, v=5.0):
    ms = int(pd.Timestamp(day, tz="UTC").timestamp() * 1000)
    return [ms, o, 3.0, 0.5, c, v, ms + 86399999, v * c, 10, 0, 0, 0]


def _bars(days_closes, qvol=None):
    idx = pd.DatetimeIndex([pd.Timestamp(d, tz="UTC") for d, _ in days_closes])
    close = np.array([c for _, c in days_closes], float)
    return pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close,
                         "volume": np.ones(len(close)), "quote_volume": qvol or close * 5e5}, index=idx)


def test_layout_matches_z34():
    import z34_inputs as Z
    assert P.FIELDS == tuple(f for f in Z.FIELDS if f != "settlements")
    assert [v for v in P.VIEWS[:4]] == ["signal_close", "high", "low", "funding"]
    assert {n for n in P.FIELDS if n in Z.MASKS} == {"tradable", "eligible", "retire"}


def test_synthetic_missing_marks_and_shape():
    bars = {"AAAUSDT": _bars([("2019-12-29", 2.0), ("2019-12-31", 4.0)]),
            "BBBUSDT": _bars([("2019-12-30", 0.0)])}  # zero close is not a usable bar
    dates = pd.date_range("2019-12-29", "2019-12-31", freq="D", tz="UTC")
    arrays, _ = P.build_arrays(bars, ["AAAUSDT", "BBBUSDT", "CCCUSDT"], dates)
    assert arrays["closes"].shape == (3, 3)
    assert np.isnan(arrays["closes"][1, 0]) and arrays["closes"][2, 0] == 4.0
    assert not arrays["tradable"][:, 1].any() and not arrays["tradable"][:, 2].any()
    assert arrays["tradable"].dtype == bool and arrays["opens"].dtype == float
    assert np.isnan(arrays["view.funding"]).all()


def test_date_guard_axis_and_post2020_bar():
    with pytest.raises(ValueError):
        P.build_arrays({}, ["AAAUSDT"], pd.date_range("2019-12-31", "2020-01-02", freq="D", tz="UTC"))
    with pytest.raises(ValueError):
        P.read_daily(_zip([_row("2020-01-01")]))


def test_read_daily_parses_monthly_zip():
    df = P.read_daily(_zip([_row("2019-12-30"), _row("2019-12-31")]))
    assert list(df.index.strftime("%Y-%m-%d")) == ["2019-12-30", "2019-12-31"]
    assert df.close.tolist() == [2.0, 2.0]
