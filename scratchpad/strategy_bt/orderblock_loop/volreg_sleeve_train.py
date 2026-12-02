"""TRAIN runner for PREREG_VOLREG_R1_SLEEVE_V1_20261202.md (VOLREG-R1-SLV).

Base VOLREG-R1 rule is unchanged (entry -2.5 / exit 2.5 on VIX - RV20,
SPY 50 / QQQ 50 <-> SHY). Adds a fixed bond sleeve and optional vol target.
Not a G candidate: VOLREG-R1 TEST is spent; output selects a forward-paper
candidate only. Inputs: fixed derived TRAIN files verified by SHA-256 before
decoding. SHY and Cboe VIX derived files are not yet published -> refuse.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import isfinite, log, sqrt
from statistics import mean, stdev

ENTRY, EXIT = -2.5, 2.5
RV_DAYS = 20
ONE_WAY = 0.0010
VT_BAND = 0.10
SLEEVES = ("IEF", "TLT", "LQD")
WEIGHTS = (0.2, 0.4)
VT_TARGETS = (None, 12.0)
DOWNTURNS = ((date(2002, 7, 30), date(2002, 10, 9)), (date(2007, 10, 9), date(2009, 3, 9)),
             (date(2011, 4, 29), date(2011, 10, 3)), (date(2015, 5, 21), date(2016, 2, 11)),
             (date(2018, 1, 26), date(2018, 10, 26)))
# Placeholders until codex2 publishes and codex3 verifies the derived files.
SHY_VIX_INPUTS = None


@dataclass(frozen=True)
class Px:
    open: float      # raw open
    close: float     # raw close
    adj_close: float

    @property
    def adj_open(self):
        return self.open * self.adj_close / self.close


def _ok(value):
    return value is not None and isfinite(value) and value > 0


def fillable(today: Px | None, prior: Px | None) -> bool:
    return (today is not None and prior is not None and _ok(today.open) and _ok(prior.close)
            and 0.70 <= today.open / prior.close <= 1.30)


def config_ids():
    out = []
    for sleeve in SLEEVES:
        for weight in WEIGHTS:
            for vt in VT_TARGETS:
                out.append((f"VOLREG-R1-SLV-{len(out) + 1:02d}", sleeve, weight, vt))
    return out


def regime_and_rv(days, px, vix):
    """Close-of-day target state (1 risk / 0 defense) and RV20, causal."""
    states, rvs, state = [], [], 1
    logs = []
    for i, day in enumerate(days):
        if i:
            a, b = px["SPY"][days[i - 1]].adj_close, px["SPY"][day].adj_close
            logs.append(log(b / a) if _ok(a) and _ok(b) else None)
        window = logs[-RV_DAYS:]
        rv = (stdev(window) * sqrt(252) * 100
              if len(window) == RV_DAYS and None not in window else None)
        v = vix.get(day)
        if rv is not None and v is not None and isfinite(v):
            spread = v - rv
            if state == 1 and spread <= ENTRY:
                state = 0
            elif state == 0 and spread >= EXIT:
                state = 1
        states.append(state if rv is not None else None)
        rvs.append(rv)
    return states, rvs


def target_weights(state, rv, sleeve, weight, vt, held_e):
    core = 1 - weight
    e = 1.0
    if vt is not None and state == 1 and rv:
        e = min(1.0, vt / rv)
        if held_e is not None and abs(e - held_e) < VT_BAND:
            e = held_e
    w = {"SPY": 0.0, "QQQ": 0.0, "SHY": 0.0}
    if sleeve:
        w[sleeve] = weight
    if state == 1:
        w["SPY"] += core * e / 2
        w["QQQ"] += core * e / 2
        w["SHY"] += core * (1 - e)
    else:
        w["SHY"] += core
    return w, e


def simulate(days, px, vix, *, sleeve, weight, vt, delay=0, cost=ONE_WAY):
    """Daily NAV with next-open execution of the prior close's target (+delay)."""
    states, rvs = regime_and_rv(days, px, vix)
    nav, units, cash = 1.0, {}, 1.0
    held_state, held_e, held_month = None, None, None
    returns, turnover, trades, executed = [], 0.0, 0, []
    prev_value = None
    for i, day in enumerate(days):
        src = i - 1 - delay
        rebalance = False
        if src >= 0 and states[src] is not None:
            state, rv = states[src], rvs[src]
            month = (day.year, day.month)
            want, e = target_weights(state, rv, sleeve, weight, vt, held_e)
            if (state != held_state or month != held_month
                    or (vt is not None and state == 1 and e != held_e)):
                rebalance = True
        if rebalance:
            assets = set(want) | set(units)
            if all(fillable(px[a].get(day), px[a].get(days[i - 1])) for a in assets):
                value = cash + sum(u * px[a][day].adj_open for a, u in units.items())
                new_units = {a: value * wt / px[a][day].adj_open for a, wt in want.items() if wt}
                traded = sum(abs(new_units.get(a, 0) - units.get(a, 0)) * px[a][day].adj_open
                             for a in assets)
                fee = traded * cost
                scale = (value - fee) / value
                units = {a: u * scale for a, u in new_units.items()}
                cash = 0.0
                turnover += traded / value
                trades += 1
                if state != held_state:
                    executed.append((day, state))
                held_state, held_e, held_month = state, e, month
        value = cash + sum(u * px[a][day].adj_close for a, u in units.items())
        if prev_value is not None:
            returns.append((day, value / prev_value - 1))
        prev_value = value
    return returns, turnover, trades, executed


def summarize(returns, spy_returns):
    days = [d for d, _ in returns]
    r = [x for _, x in returns]
    nav, peak, mdd = 1.0, 1.0, 0.0
    for x in r:
        nav *= 1 + x
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak)
    years = len(r) / 252
    cagr = nav ** (1 / years) - 1 if years > 0 and nav > 0 else None
    sharpe = mean(r) / stdev(r) * sqrt(252) if len(r) > 1 and stdev(r) > 0 else None
    by_month, spy_month = {}, {}
    spy = dict(spy_returns)
    for d, x in returns:
        key = (d.year, d.month)
        by_month[key] = by_month.get(key, 1.0) * (1 + x)
        spy_month[key] = spy_month.get(key, 1.0) * (1 + spy.get(d, 0.0))
    down = [k for k, v in spy_month.items() if v < 1]
    capture = (mean(by_month[k] - 1 for k in down) / mean(spy_month[k] - 1 for k in down)
               if down else None)
    segments = []
    for start, end in DOWNTURNS:
        seg = 1.0
        for d, x in returns:
            if start < d <= end:
                seg *= 1 + x
        segments.append(seg - 1)
    return {"net_cumulative": nav - 1, "cagr": cagr, "max_drawdown": mdd, "sharpe": sharpe,
            "down_month_capture": capture, "downturn_returns": segments,
            "first_day": days[0].isoformat() if days else None,
            "last_day": days[-1].isoformat() if days else None}


def main():
    if SHY_VIX_INPUTS is None:
        raise SystemExit("SHY and Cboe VIX derived TRAIN files are not published; not running")


if __name__ == "__main__":
    main()
