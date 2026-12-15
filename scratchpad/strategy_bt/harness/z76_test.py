"""Unit tests for z76_run (synthetic data only, no parquet read)."""
import numpy as np
import pandas as pd

import z71_run as z
import z76_run as w


def test_dq2_threshold_bar_level():
    ok = np.ones((60, 2), bool)
    ok[:6, 0] = False
    ok[:7, 1] = False
    ex = w.dq2_excluded(ok)
    assert not ex[59, 0]
    assert ex[59, 1]


def test_dq2_is_trailing_only():
    rng = np.random.default_rng(7)
    ok = rng.random((120, 3)) > 0.2
    ok2 = ok.copy()
    ok2[70:] = ~ok2[70:]
    a, b = w.dq2_excluded(ok), w.dq2_excluded(ok2)
    assert (a[:70] == b[:70]).all()


def test_dq1_trading_day_run_rule():
    assert w.longest_true_run([False, True, True, False]) == 2
    cal = pd.bdate_range("2015-01-01", periods=300)
    ks_ok = cal.delete([5, 6])
    assert w.dq1_check(cal, ks_ok)["pass_ok"] is True
    assert w.dq1_check(cal, cal.delete([5, 6, 7]))["pass_ok"] is False


def test_dq4_share_counts_bars():
    recs = pd.DataFrame({"Symbol": ["A", "B", "C"]})
    share, n = w.dq4_share(recs, {"A": 25, "B": 19})
    assert n == 1 and abs(share - 1 / 3) < 1e-12


def test_cost_round_trip_reused():
    buy, _ = z.trade_cost({}, {"A": 1.0}, "base")
    sell, _ = z.trade_cost({"A": 1.0}, {}, "base")
    assert abs(buy + sell - 0.0048) < 1e-12


def test_skipped_month_leaves_all_series_and_keeps_book():
    n = 5
    b = dict(dpos=[0, 1, 2], E=np.ones((3, n), bool), tvmean=np.ones((3, n)))
    sig = np.ones((3, n))
    cache = [(np.full(n, 0.01), np.zeros(n, bool)) for _ in range(3)]
    res = w.sim(b, [True, False, True], sig, 0.4, cache)
    assert len(res["net"]) == 2
    assert abs(res["net"][1] - 0.01) < 1e-12


def test_benchmark_b_is_charged_costs():
    n = 5
    b = dict(dpos=[0], E=np.ones((1, n), bool), tvmean=np.ones((1, n)))
    cache = [(np.full(n, 0.01), np.zeros(n, bool))]
    res = w.sim(b, [True], None, 1.0, cache, use_all=True)
    assert res["net"][0] < 0.01


def test_maxt_reproducible():
    act = np.random.default_rng(3).normal(0.0, 0.02, (2, 50))
    se = np.array([z.nw_stats(a)[3] for a in act])
    t_obs = [z.nw_stats(a)[1] for a in act]
    assert z.maxT_fwer(act, t_obs, se, draws=500) == z.maxT_fwer(act, t_obs, se, draws=500)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
