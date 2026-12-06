"""Causal regime labels, capacity and position-level P&L for IR1 account."""
import numpy as np
import pandas as pd

from ir1_run import measure


def performance(ret):
    return {"days": len(ret), **measure(np.r_[1., np.cumprod(1 + ret)])}


def attribution(panel, orders, nav, audit, btc):
    """Replay quantities and reconcile every aggregate cash-flow with IR1."""
    units = np.zeros(orders.shape[1])
    marks = np.zeros_like(units)
    liquidity = pd.DataFrame(panel["volume"]).where(lambda x: x > 0)
    adv = liquidity.rolling(7, min_periods=6).median().shift().to_numpy()
    rank = liquidity.rolling(21, min_periods=10).median().shift()
    rank.iloc[:, btc] = np.nan
    decile = np.ceil(10 * rank.rank(axis=1, pct=True)).fillna(0).to_numpy().astype(int)
    pnl = np.zeros((11, 4))
    short_flow = np.zeros_like(orders)
    legs = np.zeros((2, 4))
    market_log = np.log(pd.Series(panel["close"][:, btc])).diff()
    market_beta = pd.Series(nav[1:] / nav[:-1] - 1).cov(market_log) / market_log.var()
    for day, (opening, closing) in enumerate(zip(panel["open"], panel["close"])):
        op = np.where(np.isfinite(opening), opening, marks)
        cl = np.where(np.isfinite(closing), closing, op)
        overnight = units * (op - marks)
        midnight = -units * np.nan_to_num(panel["mid_cash"][day])
        previous = units.copy()
        if day:
            tradable = np.isfinite(opening) & (opening > 0)
            equity = nav[day] + (overnight + midnight).sum()
            desired = orders[day - 1] * max(equity, 0) / np.where(tradable, opening, 1.)
            units = np.where(tradable & np.isfinite(desired), desired, units)
        forced = panel["delist"][day].astype(bool) | (day == len(nav) - 2)
        intraday = units * (cl - op)
        carry = -units * np.nan_to_num(panel["day_cash"][day])
        charge = -.0006 * np.abs(units - previous) * op
        terminal = -.0006 * np.abs(units) * cl * forced
        separate = np.stack((overnight, intraday, midnight, carry, charge, terminal), axis=1)
        np.testing.assert_allclose(separate.sum(axis=0), audit[day, :6], atol=3e-12, rtol=1e-9)
        short_change = np.abs(np.minimum(units, 0) - np.minimum(previous, 0))
        short_flow[day] = short_change * op + np.abs(np.minimum(units, 0)) * cl * forced
        combined = np.stack((overnight + intraday, midnight + carry, charge + terminal,
                             separate.sum(axis=1)), axis=1)
        np.add.at(pnl, decile[day], combined)
        for i, sign in enumerate((1, -1)):
            old = previous * sign > 0
            new = units * sign > 0
            leg_fee = -.0006 * np.abs(np.maximum(units * sign, 0) -
                                       np.maximum(previous * sign, 0)) * op + terminal * new
            legs[i, :3] += [(overnight * old + intraday * new).sum(),
                            (midnight * old + carry * new).sum(), leg_fee.sum()]
        units[forced] = 0.
        marks = cl
    legs[:, 3] = legs[:, :3].sum(axis=1)
    capacity = {key: capacity_stats(short_flow, volume) for key, volume in
                (("realized", liquidity.to_numpy()), ("prior7", adv))}
    return dict(columns=["direction", "carry", "fees", "net"], liquidity_deciles=pnl.tolist(),
                legs=dict(zip(("long", "short"), legs.tolist())), short_capacity=capacity,
                realized_btc_beta=float(market_beta))


def capacity_stats(flow, volume):
    traded = flow > 1e-12
    valid = traded & (volume > 0)
    values = .01 * volume[valid] / flow[valid]
    return {"orders": int(traded.sum()), "unpriced": int((traded & ~valid).sum()),
            "min_usdt": float(values.min()), "p05_usdt": float(np.quantile(values, .05))}


def regimes(panel, btc, eligible, ret):
    close = pd.Series(panel["close"][:, btc])
    trend = close.pct_change(30, fill_method=None).shift()
    fm = pd.DataFrame(panel["rate"]).where(eligible).mean(axis=1).rolling(7).mean()
    cutoff = fm.expanding(min_periods=60).median().shift()
    high = (fm > cutoff).shift(fill_value=False)
    low = (fm <= cutoff).shift(fill_value=False)
    states = {"up": trend > .10, "down": trend < -.10, "flat": trend.abs() <= .10}
    masks = states | {"high": high, "low": low}
    masks.update({f"{key}_{label}": mask & condition for key, mask in states.items()
                  for label, condition in (("high", high), ("low", low))})
    return {key: performance(ret[mask.to_numpy()]) for key, mask in masks.items() if mask.any()}


def monthly_rank(days, score, eligible):
    ranks = pd.DataFrame(np.where(eligible, score, np.nan), index=days)
    ends = ranks.groupby(days.to_period("M")).tail(1)
    correlations = {}
    for a, b in zip(range(len(ends) - 1), range(1, len(ends))):
        pair = pd.concat([ends.iloc[a], ends.iloc[b]], axis=1).dropna()
        value = pair.corr(method="spearman").iloc[0, 1] if len(pair) >= 6 else np.nan
        if np.isfinite(value):
            correlations[str(ends.index[b].date())] = float(value)
    return {"pairs": correlations, "mean": float(np.mean(list(correlations.values())))}
