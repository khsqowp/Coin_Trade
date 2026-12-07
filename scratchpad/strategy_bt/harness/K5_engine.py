"""Shared in-memory evaluation engine. No data access or holdout authorization."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from CR2_factors import portfolio, residual
from CR2_null import daily_ret
from K3_eval import measure, null_p

FEE = .0006
SEED = 20261206
THRESHOLDS = (1_000_000, 5_000_000, 20_000_000)


@dataclass(frozen=True)
class Panel:
    symbols: tuple
    dates: pd.DatetimeIndex
    opens: np.ndarray
    closes: np.ndarray
    open_ok: np.ndarray
    close_ok: np.ndarray
    mark_open: np.ndarray
    mark_close: np.ndarray
    quote: np.ndarray
    rate: np.ndarray
    midnight: np.ndarray
    intraday: np.ndarray
    end_event: np.ndarray
    settlement: np.ndarray


def validate(p, *, strict_funding):
    shape = (len(p.dates), len(p.symbols))
    if (not p.dates.equals(pd.date_range(p.dates[0], periods=shape[0], freq="D"))
            or len(set(p.symbols)) != shape[1] or "BTCUSDT" not in p.symbols):
        raise ValueError("Invalid UTC calendar or roster")
    for key, value in vars(p).items():
        if isinstance(value, np.ndarray) and (value.shape != shape or np.isinf(value).any()):
            raise ValueError(f"Invalid field: {key}")
    for prices, flags in ((p.opens, p.open_ok), (p.closes, p.close_ok)):
        if np.any(flags & (~np.isfinite(prices) | (prices <= 0) | ~(p.quote > 0))):
            raise ValueError("Executable bar requires a positive price and quote volume")
    if ((np.isfinite(p.quote) & (p.quote < 0)).any()
            or not (np.isfinite(p.midnight) & np.isfinite(p.intraday)).all()
            or np.any(np.isfinite(p.settlement) & (~p.end_event | (p.settlement <= 0)))
            or (p.end_event.sum(axis=0) > 1).any()):
        raise ValueError("Invalid volume, funding or settlement event")
    missing = (np.isfinite(p.rate) & (p.rate != 0) & (p.midnight == 0) & (p.intraday == 0))
    if strict_funding and missing.any():
        raise ValueError("Nonzero funding rate without settlement cash flow")
    return int(missing.sum())


def signals(p, threshold, members=True):
    """Row d is decided at d close. Rebalance at the next UTC open."""
    quote = pd.DataFrame(p.quote).where(p.quote > 0)
    close = pd.DataFrame(p.closes).where(p.close_ok)
    ret = np.log(close).diff()
    btc = ret[p.symbols.index("BTCUSDT")]
    beta = ret.rolling(28).cov(btc).div(btc.rolling(28).var(), axis=0)
    liquidity = quote.rolling(21).median()
    eligible = ((liquidity >= threshold).to_numpy() & p.close_ok
                & (quote.rolling(7).count().to_numpy() >= 6)
                & ~np.maximum.accumulate(p.end_event, axis=0) & members)
    eligible[:, p.symbols.index("BTCUSDT")] = False
    eligible &= np.isfinite(beta.to_numpy())
    vol = ret.rolling(21).std()
    value = -pd.DataFrame(p.rate).where(p.close_ok).rolling(7).mean()
    eligible &= np.isfinite(value.to_numpy()) & np.isfinite(vol.to_numpy())
    score = residual(value.where(eligible), (vol.where(eligible), np.log(liquidity).where(eligible)))
    return score, beta.to_numpy(), eligible


def targets(score, beta, eligible):
    return portfolio(score, beta, eligible, "neutral")


def equal(eligible):
    return eligible / np.maximum(eligible.sum(axis=-1, keepdims=True), 1)


def trade_cost(old, new, fee, extra):
    return fee * abs(new - old) + extra * abs(new.clip(max=0) - old.clip(max=0))


@dataclass
class Run:
    nav: np.ndarray
    fills: np.ndarray
    exits: np.ndarray
    unresolved: np.ndarray
    failed: np.ndarray
    trades: list
    carry: np.ndarray
    fees: np.ndarray

    @property
    def bad(self):
        return self.unresolved | self.failed


def _rebalance(qty, cash, op, good, target, fee, extra):
    old = qty * op
    equity = (cash + old.sum(axis=1)).clip(min=0)
    locked = abs(old[:, ~good]).sum(axis=1)
    wanted = old.copy()
    for _ in range(8):
        after = equity - trade_cost(old, wanted, fee, extra).sum(axis=1)
        wanted[:, good] = (after - locked).clip(min=0)[:, None] * target[:, good]
    new = qty.copy()
    new[:, good] = wanted[:, good] / op[good]
    return new, wanted


def simulate(p, days, weights, start, stop, *, fee=FEE, lag=1, extra=0, haircut=.30):
    """Run [start, stop) from cash, with a final close liquidation."""
    if not 0 <= start < stop <= len(p.dates) or weights.shape[0] != len(days):
        raise ValueError("Invalid execution window")
    schedule = dict(zip(days + lag, weights, strict=True))
    paths, names = weights.shape[1:]
    qty = np.zeros((paths, names))
    cash = np.ones(paths)
    previous = np.zeros(names)
    blocked = p.end_event[:start].any(axis=0)
    nav, fills, exits, carry, fees = (np.zeros((stop - start, paths)) for _ in range(5))
    unresolved = np.zeros(paths, bool)
    failed = unresolved.copy()
    track = paths == 1
    episode = np.zeros(names)
    peak = np.zeros(names)
    trades = []

    for i, day in enumerate(range(start, stop)):
        op = np.where(p.open_ok[day], p.opens[day], p.mark_open[day])
        op = np.where(np.isfinite(op) & (op > 0), op, previous)
        old = qty * op
        funding = -qty * p.midnight[day]
        cash += funding.sum(axis=1)
        failed |= (cash + old.sum(axis=1) <= 0)
        qty[failed], cash[failed] = 0, 0
        old[failed] = 0
        last = day == stop - 1
        new, wanted = qty, old
        if day in schedule and not last:
            good = p.open_ok[day] & ~blocked
            new, wanted = _rebalance(qty, cash, op, good, schedule[day], fee, extra)
        charge = trade_cost(old, wanted, fee, extra)
        if track:
            episode += (qty * (op - previous) + funding)[0]
            change = (qty[0] != 0) & (np.sign(new[0]) != np.sign(qty[0]))
            close_fee = trade_cost(old, np.zeros_like(old), fee, extra)[0]
            episode[change] -= close_fee[change]
            for j in np.flatnonzero(change):
                trades.append((float(episode[j]), float(peak[j])))
            episode[change] = close_fee[change]
            peak[change] = 0
            episode -= charge[0]
            # On a sign change, only the entry fee belongs to the new episode.
            episode[change & (new[0] == 0)] = 0
            peak = np.maximum(peak, abs(wanted[0]))
        fills[i] = ((abs(wanted - old) > 1e-12).any(axis=1)
                    & ((abs(wanted) > 1e-12).any(axis=1)))
        cash += (old - wanted - charge).sum(axis=1)
        qty = new
        intra = -qty * p.intraday[day]
        cash += intra.sum(axis=1)
        mark = np.where(p.close_ok[day], p.closes[day], p.mark_close[day])
        mark = np.where(np.isfinite(mark) & (mark > 0), mark, op)
        event = p.end_event[day]
        forced = (event | last) & (qty != 0)
        official = np.isfinite(p.settlement[day])
        stressed = forced & ~official & (event | ~p.close_ok[day])
        px = np.where(official, p.settlement[day], mark * (1 - haircut * np.sign(qty) * stressed))
        unresolved |= (forced & ~(px > 0)).any(axis=1) | (forced & ~event & ~p.close_ok[day]).any(axis=1)
        proceeds = np.where(forced, qty * px, 0)
        exit_fee = trade_cost(proceeds, np.zeros_like(proceeds), fee, extra)
        cash += (proceeds - exit_fee).sum(axis=1)
        if track:
            episode += (qty * (mark - op) + intra + proceeds
                        - np.where(forced, qty * mark, 0) - exit_fee)[0]
            for j in np.flatnonzero(forced[0]):
                trades.append((float(episode[j]), float(peak[j])))
            episode[forced[0]], peak[forced[0]] = 0, 0
        qty = np.where(forced, 0, qty)
        blocked |= event
        value = cash + (qty * mark).sum(axis=1)
        failed |= ~np.isfinite(value) | (value <= 0)
        nav[i] = np.where(failed, 0, value)
        qty[failed], cash[failed] = 0, 0
        previous = mark
        exits[i] = (forced & event).sum(axis=1)
        fees[i] = (charge + exit_fee).sum(axis=1)
        carry[i] = (funding + intra).sum(axis=1)
    return Run(nav, fills, exits, unresolved, failed, trades, carry, fees)


def nulls(p, inp, days, start, stop, actual):
    score, beta, eligible = inp
    first = max(start - 1, 0)
    width = stop - 1 - first  # Last close can never originate an executable order.
    rng = np.random.default_rng(SEED)
    unique = rng.permutation(np.arange(1, width))[:1000]
    offsets = np.r_[unique, rng.choice(unique, 1000 - len(unique))]
    result = {}
    for name, indices, distinct in (("shift", offsets, len(unique)),
                                     ("random", np.arange(200), 200)):
        nav, bad = [], []
        for batch in np.array_split(indices, (len(indices) + 63) // 64):
            if name == "shift":
                moved = score[first + (days[:, None] - first - batch) % width]
            else:
                moved = rng.random((len(days), len(batch), score.shape[1]))
            w = targets(moved, beta[days, None], eligible[days, None])
            run = simulate(p, days, w, start, stop)
            nav.append(run.nav)
            bad.extend(run.bad.tolist())
        ret = daily_ret(np.concatenate(nav, axis=1))
        bad = np.array(bad)
        # Invalid pathways count as at least as strong as the observed path.
        bounded = ret.copy()
        bounded[:, bad] = 0
        def assess(count):
            vals = bounded[:, :count]
            failed = bad[:count]
            raw = null_p(vals[:, ~failed], actual) if (~failed).any() else dict(net=1., sharpe=1.)
            return {k: (v * (1 + int((~failed).sum())) + int(failed.sum())) / (count + 1)
                    for k, v in raw.items()}
        result[name] = {"p": assess(distinct), "all_draws_p": assess(len(indices)),
                        "draws": len(indices), "distinct": distinct, "invalid": int(bad.sum()),
                        "distinct_invalid": int(bad[:distinct].sum())}
    return result


def concentration(ret, dates):
    years = {str(y): measure(ret[dates.year == y])["net"] for y in np.unique(dates.year)}
    pos = {y: np.log1p(r) for y, r in years.items() if r > 0}
    largest = max(pos, key=pos.get, default=None)
    share = float(pos[largest] / sum(pos.values())) if largest else None
    other = dates.year != int(largest) if largest else np.zeros(len(ret), dtype=bool)
    ex = measure(ret[other])["net"] if other.any() else 0.
    net = measure(ret)["net"]
    total = np.log1p(net) if net > 0 else 0.
    share2021 = float(np.log1p(years["2021"]) / total) if "2021" in years and total > 0 else None
    return {"years": years, "max_positive_log_share": share, "2021_net_log_share": share2021,
            "without_max_year": ex, "gate": share is not None and share <= .70 and ex > 0}
