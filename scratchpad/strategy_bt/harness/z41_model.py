"""Z41 deterministic hourly signals and net return accounting."""
from math import erfc, sqrt

import numpy as np
import pandas as pd

from z41_data import HOUR, MINUTE

REFS = ("btc", "btc_cash", "equal")
GROUPS = {"full": (0, 1, 2, 3, 4), "a": (1, 3), "b": (2, 4)}


def family():
    return ([("hour", h) for h in range(0, 24, 4)]
            + [("weekday", d) for d in range(7)]
            + [("funding_clock", h) for h in (-2, -1, 0, 1)]
            + [("lag", direction, h) for direction in (1, -1) for h in range(1, 5)]
            + [("vol", h, threshold, high) for h in (6, 24)
               for threshold in (.75, 1.25) for high in (False, True)])


def calendar(axis):
    return pd.to_datetime(axis, unit="ms", utc=True)


def weights(mask):
    return mask / np.maximum(mask.sum(axis=1, keepdims=True), 1)


def targets(market, members, cell):
    dates = calendar(market.axis)
    series = pd.DataFrame(np.log(market.closes)).diff()
    kind, *params = cell
    if kind == "vol":
        fast, threshold, high = params
        square = series.iloc[:, list(members)].pow(2)
        ratio = np.sqrt(square.rolling(fast).mean() / square.rolling(168).mean())
        mask = ratio.gt(threshold) if high else ratio.lt(threshold)
        return weights(mask.to_numpy())
    if kind == "lag":
        direction, hours = params
        trigger = (direction * np.expm1(series[0]) >= .005).astype(float)
        active = trigger.rolling(hours, min_periods=1).max().to_numpy(dtype=bool)
        return weights(active[:, None] & (np.array(members) != 0))
    if kind == "hour":
        active = dates.hour // 4 == params[0] // 4
    elif kind == "weekday":
        active = dates.day_of_week == params[0]
    elif kind == "funding_clock":
        active = dates.hour % 8 == params[0] % 8
    else:
        raise ValueError("unknown strategy")
    return np.broadcast_to(np.asarray(active)[:, None] / len(members),
                           (len(dates), len(members))).copy()


def funding_by_interval(times, events, prices):
    out = np.zeros((len(times) - 1, len(events)))
    for j, (event_times, flows) in enumerate(events):
        index = np.searchsorted(times, event_times, side="left") - 1
        inside = (index >= 0) & (index < len(times) - 1)
        np.add.at(out[:, j], index[inside], flows[inside])
    return out / prices[:-1]


def execute(prices, flows, target, fee):
    gross = prices[1:] / prices[:-1]
    held = target[:-1]
    fund = (held * flows).sum(axis=1)
    drift = held * gross
    move = 1 + (held * (gross - 1)).sum(axis=1) - fund
    if np.any(move <= 0):
        raise ArithmeticError("nonpositive equity before rebalance")
    desired = np.vstack((target[:-1], np.zeros(target.shape[1])))
    before = np.vstack((np.zeros(target.shape[1]), drift / move[:, None]))
    after = np.ones(len(before))
    for _ in range(6):
        turnover = abs(desired * after[:, None] - before).sum(axis=1)
        after = 1 - fee * turnover
    returns = move * after[1:]
    returns[0] *= after[0]
    return np.log(returns), dict(turnover=float(turnover.sum()), funding=float(fund.sum()),
                                  rebalances=int((turnover > 1e-10).sum()))


def evaluate_path(market, members, cell, cost, delay):
    observed = np.isfinite(market.opens[:, members]).all(axis=1) & np.isfinite(market.spot)
    axis = market.axis[observed]
    if len(axis) < 2:
        raise ArithmeticError("missing common fills")
    prices = market.opens[:, members][observed]
    events = [market.funding[j] for j in members]
    if cell in ("btc", "btc_cash"):
        prices = market.spot[observed, None]
        desired = np.full_like(prices, 1. if cell == "btc" else .5)
        flows = np.zeros_like(prices[:-1])
    else:
        flows = funding_by_interval(axis + MINUTE, events, prices)
        if cell == "equal":
            desired = np.full_like(prices, 1 / len(members))
        else:
            target = targets(market, members, cell)
            if delay:
                target = np.vstack((np.zeros_like(target[:1]), target[:-1]))
            desired = target[observed]
    r, extra = execute(prices, flows, desired, cost / 10_000)
    return axis[1:], r, extra


def hac_p(axis, returns):
    daily = pd.Series(returns, index=calendar(axis).normalize()).resample("D").sum().to_numpy()
    n = len(daily)
    centered = daily - daily.mean()
    var = centered @ centered / n
    for lag in range(1, min(14, n - 1) + 1):
        var += 2 * (1 - lag / 15) * (centered[lag:] @ centered[:-lag]) / n
    return float(.5 * erfc(daily.mean() / sqrt(2 * var / n))) if var > 0 else 1.


def describe(axis, net, refs):
    diff = {key: net - ref for key, ref in refs.items()}
    years = calendar(axis).year.to_numpy()

    def period(index):
        return dict(net=float(np.expm1(net[index].sum())),
                    excess={key: float(np.expm1(values[index].sum())) for key, values in diff.items()})

    annual = {int(year): period(years == year) for year in sorted(set(years))}
    annual_btc = {int(year): diff["btc"][years == year].sum() for year in np.unique(years)}
    best = max(annual_btc, key=annual_btc.get)
    positive = sum(max(0., x) for x in annual_btc.values())
    nav = np.exp(np.r_[0., np.cumsum(net)])
    return dict(full=period(slice(None)), time=[period(i) for i in np.array_split(np.arange(len(net)), 2)],
                years=annual, concentration=float(annual_btc[best] / positive) if positive else None,
                top_year=best, without_top=period(years != best), hours=len(net),
                mdd=float(np.min(nav / np.maximum.accumulate(nav) - 1)),
                p=max(hac_p(axis, values) for values in diff.values()))


def diagnostics(market):
    opens = pd.DataFrame(market.opens)
    close = pd.DataFrame(np.log(market.closes)).diff()
    betas = {}
    for h in range(1, 5):
        forward = (opens.shift(-h) / opens - 1).iloc[:, 1:].mean(axis=1, skipna=False)
        pair = pd.concat([close[0], forward], axis=1).dropna()
        betas[h] = dict(n=len(pair), beta=float(pair.cov().iloc[0, 1] / pair.iloc[:, 0].var())
                        if len(pair) > 1 else None)
    return dict(lag=betas, squared_return_ac1=[float(x) for x in close.pow(2).corrwith(close.pow(2).shift())])


def excess_positive(metrics, need_net=True):
    row = metrics["full"]
    return (row["net"] > 0 or not need_net) and all(x > 0 for x in row["excess"].values())
