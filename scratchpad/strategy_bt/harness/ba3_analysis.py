"""Terrain, error control, and validation for BA3 threshold grids."""
import numpy as np
from scipy.special import ndtr
from scipy.stats import kurtosis, norm, skew

from ba3_engine import fixed_weights, metrics, returns, thresholds


def neighbors(index, shape):
    for axis, size in enumerate(shape):
        for offset in (-1, 1):
            pos = index[axis] + offset
            if 0 <= pos < size:
                yield index[:axis] + (pos,) + index[axis + 1:]


def terrain(scores):
    """Identify positive plateaus using only the supplied selection surface."""
    medians = np.full(scores.size, np.nan, dtype=scores.dtype)
    plateaus = np.zeros(scores.size, dtype=bool)
    axes = [i for i, n in enumerate(scores.shape) if n > 1]
    if not axes:
        return medians.reshape(scores.shape), plateaus.reshape(scores.shape)
    for start in range(0, scores.size, 65536):
        stop = min(start+65536, scores.size)
        coords = np.unravel_index(np.arange(start, stop), scores.shape)
        values = scores[coords]
        adjacent = []
        inside = np.ones(stop-start, dtype=bool)
        for axis in axes:
            pos = coords[axis]
            inside &= (pos > 0) & (pos < scores.shape[axis]-1)
            for shift in (-1, 1):
                next_pos = pos + shift
                index = list(coords)
                index[axis] = next_pos.clip(0, scores.shape[axis]-1)
                v = scores[tuple(index)]
                v = np.where(np.isfinite(v), v, -np.inf)
                adjacent.append(np.where(next_pos == index[axis], v, np.nan))
        nearby = np.stack(adjacent)
        with np.errstate(invalid="ignore"):
            median = np.nanmedian(nearby, axis=0)
        medians[start:stop] = median
        plateaus[start:stop] = (inside & (values > 0) & (median > 0)
                                & ((nearby >= .5*values).mean(axis=0) >= .7))
    return medians.reshape(scores.shape), plateaus.reshape(scores.shape)


def fine_rules(axes, centers, coarse_axes):
    """Union of fine boxes using one byte per coordinate for overlap tracking."""
    positions = [{v: i for i, v in enumerate(axis)} for axis in axes]
    shape = tuple(map(len, axes))
    covered = np.zeros(shape, dtype=bool)
    for center in centers:
        box = []
        for axis, pos in enumerate(center):
            coarse = coarse_axes[axis]
            lo, hi = coarse[max(0, pos-1)], coarse[min(len(coarse)-1, pos+1)]
            box.append(slice(positions[axis][lo], positions[axis][hi]+1))
        covered[tuple(box)] = True
    covered[np.ix_(*[[positions[i][v] for v in a] for i, a in enumerate(coarse_axes)])] = False
    for idx in true_indices(covered):
        yield tuple(axis[i] for axis, i in zip(axes, idx))


def true_indices(mask):
    flat = mask.ravel()
    for start in range(0, flat.size, 65536):
        for idx in np.flatnonzero(flat[start:start+65536]):
            yield np.unravel_index(start+idx, mask.shape)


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
    sharpe_sigma = max(sharpe_sigma, 1 / np.sqrt(len(daily)-1))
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
    possible = len(score) - 2
    offsets = (rng.choice(possible, size=1000, replace=False) + 1 if possible >= 1000
               else rng.integers(1, possible + 1, size=1000))
    exceed = np.zeros(2, dtype=int)
    keys = ("net_return", "sharpe")
    for start in range(0, len(offsets), 128):
        batch = offsets[start:start+128]
        nav, ep = thresholds(panel, score, np.tile(rule, (len(batch), 1)), fee, lag, batch)
        result = metrics(nav, ep, ann)
        exceed += [np.count_nonzero((result[k] >= observed[k]) | ~np.isfinite(result[k])) for k in keys]
    unique = len(np.unique(offsets))
    floor = max(1 / (len(offsets) + 1), 1 / (possible + 1))
    p_net, p_sharpe = np.maximum(floor, (1 + exceed) / (len(offsets) + 1))
    return dict(n_shifts=len(offsets), unique_shifts=unique,
                null_resolution_warning=unique < len(offsets), possible_shifts=int(possible), min_achievable_p=float(floor),
                emp_p_net=float(p_net), emp_p_sharpe=float(p_sharpe))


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
        hold = np.full_like(tape, np.nan)
        actionable = np.flatnonzero(tape[:len(tape)-lag-1].sum(axis=1) > 0)
        if len(actionable):
            hold[actionable[0]] = tape[actionable[0]]
        nav, ep = fixed_weights(panel, hold[None, :, :], fee, lag)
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
