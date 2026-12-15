"""Unit tests for z71_run (no data read)."""
import numpy as np
import pandas as pd

import z71_run as z


def test_cost_round_trip():
    buy_cost, _ = z.trade_cost({}, {"A": 1.0}, "base")
    sell_cost, _ = z.trade_cost({"A": 1.0}, {}, "base")
    assert abs(buy_cost + sell_cost - 0.0048) < 1e-12
    b2, _ = z.trade_cost({}, {"A": 1.0}, "stress")
    s2, _ = z.trade_cost({"A": 1.0}, {}, "stress")
    assert abs(b2 + s2 - 0.0073) < 1e-12


def test_signals_use_trailing_data_only():
    rng = np.random.default_rng(1)
    idx = pd.RangeIndex(400)
    cdf = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.02, (400, 3)), axis=0)), index=idx)
    alt = cdf.copy()
    alt.iloc[300:] = alt.iloc[300:] * 5
    a, b = z.signals(cdf), z.signals(alt)
    for k in a:
        pd.testing.assert_frame_equal(a[k].iloc[:300], b[k].iloc[:300])


def test_mom_hand_example():
    closes = pd.DataFrame(np.arange(1.0, 401.0).reshape(-1, 1))
    mom = z.signals(closes)["MOM12_1"].iloc[300, 0]
    assert abs(mom - (closes.iloc[279, 0] / closes.iloc[48, 0] - 1)) < 1e-12


def test_scenario_adjust_only_distressed():
    assert abs(z.event_adjust(0.1, "distressed_or_unknown", "D1") - (1.1 * 0.5 - 1)) < 1e-12
    assert abs(z.event_adjust(0.1, "distressed_or_unknown", "D2") + 1.0) < 1e-12
    assert z.event_adjust(0.1, "merger", "D2") == 0.1
    assert z.event_adjust(0.1, "distressed_or_unknown", "D0") == 0.1


def test_holm_and_maxt_reproducible():
    assert np.allclose(z.holm([0.01, 0.04]), [0.02, 0.04])
    rng = np.random.default_rng(3)
    act = rng.normal(0.0, 0.02, (3, 92))
    se = np.array([z.nw_stats(a)[3] for a in act])
    t_obs = [z.nw_stats(a)[1] for a in act]
    a1 = z.maxT_fwer(act, t_obs, se, draws=2000)
    a2 = z.maxT_fwer(act, t_obs, se, draws=2000)
    assert a1 == a2


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
