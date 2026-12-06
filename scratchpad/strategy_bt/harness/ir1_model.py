"""Independent signal, neutrality and futures cash accounting."""
import numpy as np
import pandas as pd
from scipy.stats import rankdata


def features(p, btc, signal, *, liquidity=1, peak="high", beta_days=28,
             prior_beta=False, log_returns=False, median_volume=False, funding_mean="daily", strict_open=False):
    close = pd.DataFrame(p["close"])
    ret = close.pct_change(fill_method=None)
    if log_returns:
        ret = np.log(close).diff()
    market = ret[btc]
    # Pairwise complete covariance/variance, with a full contiguous trailing window.
    covariance = ret.rolling(beta_days).cov(market)
    paired_market = ret.notna().mul(market, axis=0).where(ret.notna())
    beta = covariance / paired_market.rolling(beta_days).var()
    if prior_beta:
        beta = beta.shift(1)
    volume = pd.DataFrame(p["volume"])
    eligible = volume.gt(0).rolling(7).sum().ge(6) & close.notna()
    if strict_open:
        eligible &= p["minutes"] == 1440
    window = volume.rolling(liquidity)
    liquidity_control = window.median() if median_volume else window.mean()
    controls = [ret.rolling(21).std(), liquidity_control]
    if signal == "funding":
        total = pd.DataFrame(p["rate"]).rolling(7, min_periods=6).sum()
        if funding_mean == "event":
            count = pd.DataFrame(p["events"]).rolling(7, min_periods=6).sum()
            score = -total / count
        elif funding_mean == "zero":
            score = -pd.DataFrame(p["rate"]).fillna(0).rolling(7).mean()
        else:
            score = -pd.DataFrame(p["rate"]).rolling(7, min_periods=6).mean()
    else:
        highest = pd.DataFrame(p[peak]).rolling(42).max()
        score = close / highest - 1
    eligible.iloc[:, btc] = False
    return score.to_numpy(), [c.to_numpy() for c in controls], beta.to_numpy(), eligible.to_numpy()


def residualize(score, controls, beta, eligible):
    valid = eligible & np.isfinite(score) & np.isfinite(beta)
    for control in controls:
        valid &= np.isfinite(control)
    residual = np.full_like(score, np.nan)
    for day in np.flatnonzero(valid.sum(axis=1) >= 6):
        mask = valid[day]
        ranks = [rankdata(x[day, mask]) for x in [score, *controls]]
        design = np.column_stack([np.ones(mask.sum()), *ranks[1:]])
        coef = np.linalg.lstsq(design, ranks[0], rcond=None)[0]
        residual[day, mask] = np.round(ranks[0] - design @ coef, 10)
    return residual


def targets(scores, beta, eligible, *, all_names=False, round_up=False):
    """Vectorized over simulations and days. Invalid rows mean no new order."""
    valid = np.isfinite(scores) & np.isfinite(beta) & eligible
    n = valid.sum(axis=-1, keepdims=True)
    k = (n + (2 if round_up else 0)) // 3
    # Stable ties by symbol, with a single ordering for disjoint tails.
    ordering = np.argsort(np.where(valid, scores, np.inf), axis=-1, kind="stable")
    ranks = np.argsort(ordering, axis=-1)
    lo = valid & (ranks < k)
    hi = valid & (ranks >= n - k)
    weights = hi.astype(float) - lo
    support = valid if all_names else (lo | hi)
    count = np.maximum(support.sum(axis=-1, keepdims=True), 1)
    exposure = np.where(support, beta, 0.)
    centered = np.where(support, exposure - exposure.sum(axis=-1, keepdims=True) / count, 0.)
    variance = (centered ** 2).sum(axis=-1, keepdims=True)
    slope = (centered * weights).sum(axis=-1, keepdims=True) / np.where(variance > 1e-20, variance, 1.)
    weights -= centered * slope
    gross = np.abs(weights).sum(axis=-1, keepdims=True)
    return np.where((n >= 6) & (gross > 1e-10), weights / np.maximum(gross, 1e-10), np.nan)


def account(p, orders, *, fee=.0006, delay=0, funding="minute",
            settlement="last", strict_open=False, details=False,
            fixed_weight=False):
    """orders[scenario, signal_day, symbol], settled in units of contracts."""
    batches, days, symbols = orders.shape
    units = np.zeros((batches, symbols))
    marks = np.zeros(symbols)
    nav = np.ones((days + 1, batches))
    audit = np.zeros((days, batches, 7)) if details else None
    for d in range(days):
        opening = p["open"][d]
        closing = p["close"][d]
        tradable = np.isfinite(opening) & (opening > 0)
        if strict_open:
            tradable &= p["first_minute"][d] == 0
        open_mark = np.where(np.isfinite(opening), opening, marks)
        close_mark = np.where(np.isfinite(closing), closing, open_mark)
        overnight = units @ (open_mark - marks)
        if funding == "minute":
            midnight = -(units @ np.nan_to_num(p["mid_cash"][d]))
            funding_mark = p["day_cash"][d]
        elif funding in ("open", "close"):
            midnight = -(units @ (np.nan_to_num(p["mid_rate"][d]) * open_mark))
            funding_mark = np.nan_to_num(p["day_rate"][d]) * (open_mark if funding == "open" else close_mark)
        else:
            midnight = np.zeros(batches)
            funding_mark = np.zeros(symbols)
        equity = nav[d] + overnight + midnight
        turnover = np.zeros(batches)
        index = d - 1 - delay
        if index >= 0:
            order = orders[:, index]
            update = np.isfinite(order) & tradable
            proposed = order * np.maximum(equity[:, None], 0) / np.where(tradable, opening, 1)
            new_units = np.where(update, proposed, units)
            turnover = np.abs(new_units - units) @ open_mark
            units = new_units
        intraday = units @ (close_mark - open_mark)
        day_funding = -(units @ np.nan_to_num(funding_mark))
        forced = p["delist"][d].astype(bool)
        if d == days - 1:
            forced = np.ones(symbols, dtype=bool)
        exit_mark = close_mark.copy()
        if settlement == "adverse" and d != days - 1:
            exit_mark = np.broadcast_to(exit_mark, units.shape) * np.where(units >= 0, .95, 1.05)
        terminal = (units * (exit_mark - close_mark) * forced).sum(axis=1)
        exit_charge = (np.abs(units) * exit_mark * forced).sum(axis=1) * fee
        nav[d + 1] = equity + intraday + day_funding - turnover * fee + terminal - exit_charge
        if details:
            audit[d] = np.stack([overnight, intraday, midnight, day_funding,
                                 -turnover * fee, -exit_charge, terminal], axis=1)
        units[:, forced] = 0
        if fixed_weight:
            # Cash-neutral refresh of drifting exposures, an optimistic convention.
            held = np.abs(units) > 0
            base = np.abs(units) @ close_mark
            scale = np.divide(nav[d + 1], base, out=np.ones_like(base), where=base > 0)
            units = np.where(held, units * scale[:, None], 0.)
        marks = close_mark
    return nav, audit
