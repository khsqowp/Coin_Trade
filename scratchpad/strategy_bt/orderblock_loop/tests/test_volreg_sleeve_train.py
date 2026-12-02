from datetime import date, timedelta

import pytest

import volreg_sleeve_train as v

ASSETS = ("SPY", "QQQ", "SHY", "IEF", "TLT", "LQD")


def fixture(n=40, vix_low_at=None, vix_high_at=None):
    days = [date(2010, 1, 4) + timedelta(days=i) for i in range(n)]
    px = {a: {} for a in ASSETS}
    for i, d in enumerate(days):
        for a in ASSETS:
            c = 100 * (1 + 0.005 * ((i % 3) - 1)) if a in ("SPY", "QQQ") else 100.0
            px[a][d] = v.Px(c, c, c)
    vix = {}
    for i, d in enumerate(days):
        vix[d] = 15.0
    if vix_low_at is not None:
        vix[days[vix_low_at]] = 0.0
    if vix_high_at is not None:
        vix[days[vix_high_at]] = 99.0
    return days, px, vix


def test_twelve_ids_in_order():
    ids = v.config_ids()
    assert len(ids) == 12 and ids[0] == ("VOLREG-R1-SLV-01", "IEF", 0.2, None)
    assert ids[-1] == ("VOLREG-R1-SLV-12", "LQD", 0.4, 12.0)


def test_switch_executes_next_open_only():
    days, px, vix = fixture(vix_low_at=30)
    _, _, _, executed = v.simulate(days, px, vix, sleeve=None, weight=0.0, vt=None)
    assert (days[31], 0) in executed and all(d != days[30] for d, _ in executed if _ == 0)
    _, _, _, delayed = v.simulate(days, px, vix, sleeve=None, weight=0.0, vt=None, delay=1)
    assert (days[32], 0) in delayed


def test_future_change_does_not_alter_past_states():
    days, px, vix = fixture(vix_low_at=30)
    a, _ = v.regime_and_rv(days, px, vix)
    vix2 = dict(vix)
    vix2[days[35]] = 99.0
    b, _ = v.regime_and_rv(days, px, vix2)
    assert a[:35] == b[:35]


def test_base_weights_and_sleeve():
    w, e = v.target_weights(1, 20.0, None, 0.0, None, None)
    assert w == {"SPY": .5, "QQQ": .5, "SHY": 0.0} and e == 1.0
    w, _ = v.target_weights(0, 20.0, "TLT", 0.4, 12.0, None)
    assert w["TLT"] == .4 and w["SHY"] == pytest.approx(.6) and w["SPY"] == 0


def test_vol_target_and_band():
    w, e = v.target_weights(1, 24.0, "IEF", 0.2, 12.0, None)
    assert e == pytest.approx(.5) and w["SPY"] == pytest.approx(.2) and w["SHY"] == pytest.approx(.4)
    _, e2 = v.target_weights(1, 22.0, "IEF", 0.2, 12.0, 0.5)   # 0.545 within band
    assert e2 == 0.5


def test_initial_buy_cost_is_one_way_ten_bp():
    days, px, vix = fixture()
    for a in ("SPY", "QQQ"):
        for d in days:
            px[a][d] = v.Px(100.0, 100.0, 100.0)
    returns, turnover, trades, _ = v.simulate(days, px, vix, sleeve=None, weight=0.0, vt=None)
    first = [x for _, x in returns if x != 0][0]
    assert first == pytest.approx(-0.0010)


def test_main_refuses_without_inputs():
    with pytest.raises(SystemExit):
        v.main()
