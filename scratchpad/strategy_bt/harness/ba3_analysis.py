"""Terrain, error control, and validation for BA3 threshold grids."""
from itertools import product

import numpy as np
from scipy.special import ndtr
from scipy.stats import kurtosis, norm, skew

from ba3_engine import FEE, fixed_weights, metrics, returns, thresholds


def neighbors(index, shape):
    for axis, size in enumerate(shape):
        for offset in (-1, 1):
            pos = index[axis] + offset
            if 0 <= pos < size:
                yield index[:axis] + (pos,) + index[axis + 1:]


def terrain(scores):
    """Identify positive plateaus using only the supplied selection surface."""
    medians = np.full(scores.shape, np.nan)
    plateaus = np.zeros(scores.shape, dtype=bool)
    for idx in np.ndindex(scores.shape):
        adjacent = np.array([scores[j] for j in neighbors(idx, scores.shape)])
        if not len(adjacent):
            continue
        adjacent = np.where(np.isfinite(adjacent), adjacent, -np.inf)
        med = np.median(adjacent)
        medians[idx] = med
        interior = all(size == 1 or 0 < pos < size - 1
                       for pos, size in zip(idx, scores.shape))
        plateaus[idx] = (interior and scores[idx] > 0 and med > 0
                         and np.mean(adjacent >= .5 * scores[idx]) >= .7)
    return medians, plateaus


def fine_rules(axes, centers, coarse_axes):
    """Union of the fine-grid boxes adjoining qualifying coarse centers."""
    if not len(centers):
        return
    coarse_positions = [{value: i for i, value in enumerate(axis)} for axis in coarse_axes]
    seen = set()
    for center in centers:
        local = []
        for axis, pos in enumerate(center):
            coarse = coarse_axes[axis]
            lo, hi = coarse[max(0, pos-1)], coarse[min(len(coarse)-1, pos+1)]
            local.append([v for v in axes[axis] if lo <= v <= hi])
        for rule in product(*local):
            if all(v in positions for v, positions in zip(rule, coarse_positions)) or rule in seen:
                continue
            seen.add(rule)
            yield rule


def estimate_trials(series, correlation=.70):
    """Connected components in absolute daily-return correlation on a bounded sample."""
    x = np.asarray(series)
    if len(x) < 2:
        return len(x)
    x = x - x.mean(axis=1, keepdims=True)
    norm_x = np.linalg.norm(x, axis=1, keepdims=True)
    x = np.divide(x, norm_x, out=np.zeros_like(x), where=norm_x > 1e-15)
    connected = np.abs(x @ x.T) >= correlation
    visited = set()
    count = 0
    for i in range(len(x)):
        if i in visited:
            continue
        count += 1
        frontier = {i}
        while frontier:
            visited.update(frontier)
            frontier = set(np.flatnonzero(connected[list(frontier)].any(axis=0))) - visited
    return count


def dsr(daily, trials, sharpe_sigma):
    if len(daily) < 4 or daily.std(ddof=1) <= 1e-15:
        return 0.
    sr = daily.mean() / daily.std(ddof=1)
    gamma = np.euler_gamma
    hurdle = 0. if trials < 2 else sharpe_sigma * (
        (1-gamma)*norm.ppf(1-1/trials) + gamma*norm.ppf(1-1/(trials*np.e)))
    variance = 1 - skew(daily, bias=False)*sr + (kurtosis(daily, fisher=True, bias=False)+2)*sr**2/4
    return float(ndtr((sr-hurdle) * np.sqrt((len(daily)-1)/variance))) if variance > 0 else 0.


def adjustments(p, total):
    p = np.asarray(p)
    order = np.argsort(p, kind="stable")
    holm = np.empty_like(p)
    holm[order] = np.minimum(1., np.maximum.accumulate(p[order]*(total-np.arange(len(p)))))
    return np.minimum(1., p*total), holm


def scalar_metrics(nav, ep, ann):
    return {k: v[0].item() for k, v in metrics(nav, ep, ann).items()}


def circular_null(panel, score, rule, fee, lag, observed, ann, seed):
    rng = np.random.default_rng(seed)
    offsets = rng.integers(1, len(score)-1, size=1000)
    exceed = np.zeros(2, dtype=int)
    keys = ("net_return", "sharpe")
    for start in range(0, len(offsets), 128):
        batch = offsets[start:start+128]
        nav, ep = thresholds(panel, score, np.tile(rule, (len(batch), 1)), fee, lag, batch)
        result = metrics(nav, ep, ann)
        exceed += [np.count_nonzero((result[k] >= observed[k]) | ~np.isfinite(result[k])) for k in keys]
    return dict(n_shifts=len(offsets), unique_shifts=len(np.unique(offsets)),
                emp_p_net=(1+exceed[0])/1001, emp_p_sharpe=(1+exceed[1])/1001)


def static_benchmarks(panel, fee, lag, ann):
    eligible = panel.eligible.astype(float)
    ew = eligible / np.maximum(eligible.sum(axis=1, keepdims=True), 1.)
    tapes = {"static_ew": ew}
    if {"SPY", "IEF"} <= set(panel.symbols):
        tapes["static_60_40"] = np.stack(
            [.6*eligible[:, i] if s == "SPY" else .4*eligible[:, i] if s == "IEF"
             else np.zeros(len(ew)) for i, s in enumerate(panel.symbols)], axis=1)
    result = {}
    for name, tape in tapes.items():
        nav, ep = fixed_weights(panel, tape[None, :, :], fee, lag)
        result[name] = scalar_metrics(nav, ep, ann)
    return result


def beats(result, reference):
    return all(result["net_return"] > r["net_return"] and result["sharpe"] > r["sharpe"]
               for r in reference.values())


def concentration(nav, dates):
    daily = np.log1p(returns(nav))
    years = dates.astype("datetime64[Y]")
    totals = np.stack([daily[:, years == y].sum(axis=1) for y in np.unique(years)], axis=1)
    positive = np.maximum(totals, 0.)
    total = positive.sum(axis=1)
    return np.divide(positive.max(axis=1), total, out=np.ones(len(nav)), where=total > 0)


def survivorship(surv, full):
    dn = surv["net_return"] - full["net_return"]
    ds = surv["sharpe"] - full["sharpe"]
    dm = full["mdd"] - surv["mdd"]
    return (bool(abs(dn) >= .05 or abs(ds) >= .15 or abs(dm) >= .05
                 or (full["forced_delist_exits"] > 0 and dn > .02)), dn, ds, dm)
