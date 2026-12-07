"""Blocked, unlevered daily threshold simulation for BA3."""
from dataclasses import dataclass, replace

import numpy as np


CUTOFF = {"coin": "2023-11-06", "us_etf": "2018-10-26", "kr": "2018-10-26"}
FEE = {"coin": .0006, "us_etf": .001, "kr": .0006}
AXES = ("entry", "exit", "tp", "sl")


def validate_dates(dates, market):
    dates = np.asarray(dates, dtype="datetime64[D]")
    if (dates.ndim != 1 or len(dates) < 3 or np.isnat(dates).any()
            or np.any(np.diff(dates).astype(int) <= 0)
            or dates[-1] > np.datetime64(CUTOFF[market])):
        raise ValueError("invalid or post-TRAIN calendar")
    return dates


@dataclass(frozen=True)
class Panel:
    market: str
    dates: np.ndarray
    symbols: tuple
    opens: np.ndarray          # positive marks through missing bars
    closes: np.ndarray
    settlements: np.ndarray    # quote currency per unit, 00/08/16 UTC
    tradable: np.ndarray       # current open is executable
    eligible: np.ndarray       # causal close eligibility
    retire: np.ndarray         # explicit forced settlement events at open
    survivors: np.ndarray
    haircut: float = 0.
    min_qvol_usd: float = 0.
    signal_fields: dict | None = None

    def validate(self):
        dates = validate_dates(self.dates, self.market)
        shape = (len(dates), len(self.symbols))
        if not self.symbols or len(set(self.symbols)) != shape[1]:
            raise ValueError("empty or duplicate symbols")
        if self.survivors.shape != (shape[1],) or not self.survivors.any():
            raise ValueError("invalid survivors")
        for a in (self.opens, self.closes, self.tradable, self.eligible, self.retire):
            if a.shape != shape:
                raise ValueError("inconsistent panel shape")
        if (not np.isfinite(self.opens).all() or not np.isfinite(self.closes).all()
                or (self.opens <= 0).any() or (self.closes <= 0).any()
                or self.settlements.shape != (shape[0], 3, shape[1])
                or not np.isfinite(self.settlements).all()
                or (self.market != "coin" and self.settlements.any())
                or np.any(self.eligible & (np.cumsum(self.retire, axis=0) > 0))
                or np.any(self.tradable & (np.cumsum(self.retire, axis=0) > 0))
                or ((self.retire.sum(axis=0) > 0) & self.survivors).any()
                or np.any(self.retire.sum(axis=0) > 1)
                or isinstance(self.haircut, bool) or not 0 <= self.haircut <= 1
                or isinstance(self.min_qvol_usd, bool) or not np.isfinite(self.min_qvol_usd) or self.min_qvol_usd < 0):
            raise ValueError("invalid marks, funding, or retirement events")
        if self.signal_fields is not None and any(
                field.shape != (shape[0] - 1, shape[1]) for field in self.signal_fields.values()):
            raise ValueError("invalid registered coin signal field shape")
        return replace(self, dates=dates)

    def slice(self, start, end, columns):
        idx = np.ix_(np.arange(start, end), columns)
        fields = None if self.signal_fields is None else {
            name: field[start:end - 1, columns] for name, field in self.signal_fields.items()
        }
        return replace(self, dates=self.dates[start:end], signal_fields=fields,
                       symbols=tuple(self.symbols[i] for i in columns),
                       opens=self.opens[idx], closes=self.closes[idx],
                       settlements=self.settlements[start:end][:, :, columns],
                       tradable=self.tradable[idx], eligible=self.eligible[idx],
                       retire=self.retire[idx], survivors=self.survivors[columns])


def thresholds(panel, score, rules, fee, lag, shifts=None):
    """Return NAV and per-day closed episode statistics for a block of cells.

    Score entry is >= entry, score exit is <= exit. Barriers use the close
    relative to the actual entry fill. Zero disables the corresponding barrier.
    """
    return _simulate(panel, np.asarray(rules), score, fee, lag, shifts, None)


def fixed_weights(panel, targets, fee, lag):
    """Dense target tape, including NaN rows for sessions with no order."""
    targets = np.asarray(targets)
    if np.any(targets < 0) or np.any(np.nansum(targets, axis=-1) > 1 + 1e-12):
        raise ValueError("fixed weights must be long-only and unlevered")
    return _simulate(panel, np.zeros((len(targets), 4)), None, fee, lag, None, targets)


def _trade(qty, cash, price, target, frozen, fee):
    current = qty * price
    nav = cash + current.sum(axis=1)
    locked = np.where(frozen, current, 0.)
    available = nav - locked.sum(axis=1)
    rem = np.maximum(available, 0.)
    for _ in range(32):
        proposed = locked + target * rem[:, None]
        updated = np.maximum(available - fee * np.abs(proposed - current).sum(axis=1), 0.)
        if np.all(np.abs(updated - rem) <= 1e-13 * np.maximum(1., np.abs(nav))):
            break
        rem = updated
    else:
        raise ArithmeticError("fee fixed point failed")
    delta = locked + target * updated[:, None] - current
    return np.where(nav[:, None] > 0, delta / price, 0.)


def _signal(panel, score, rules, day, shifts, intent, entry_px):
    source = day if shifts is None else (day - shifts) % (len(score) - 1)
    signal = score[source]
    change = np.where(np.isfinite(entry_px), panel.closes[day] / entry_px - 1., 0.)
    tp, sl = rules[:, 2, None], rules[:, 3, None]
    exit_now = ((signal <= rules[:, 1, None]) | ~np.isfinite(signal)
                | ((tp > 0) & (change >= tp)) | ((sl > 0) & (change <= -sl)))
    enter_now = np.isfinite(signal) & (signal >= rules[:, 0, None])
    return np.where(intent, ~exit_now, enter_now) & panel.eligible[day]


def _simulate(panel, rules, score, fee, lag, shifts, tape):
    if isinstance(fee, bool) or not np.isfinite(fee) or fee < 0:
        raise ValueError("invalid execution fee")
    t, n = panel.opens.shape
    b = len(rules)
    nav = np.ones((b, t))
    episodes = np.zeros((4, b, t))
    qty = np.zeros((b, n))
    pnl = qty.copy()
    entry_px = np.full_like(qty, np.inf)
    cash = np.ones(b)
    intent = np.zeros_like(qty, dtype=bool)
    pending = np.zeros((lag, b, n))
    insolvent = np.zeros(b, dtype=bool)
    for day in range(t):
        opening = panel.opens[day]
        pay = qty * panel.settlements[day, 0]
        cash -= pay.sum(axis=1)
        pnl -= pay
        insolvent |= cash + (qty * opening).sum(axis=1) <= 0
        qty[insolvent] = 0.
        forced = panel.retire[day]
        final = day == t - 1
        if forced.any() or final:
            close = np.ones(n, dtype=bool) if final else forced
            price = opening * np.where(forced, 1. - panel.haircut, 1.)
            _book(qty, pnl, cash, -qty * close, price, fee, episodes[:, :, day], forced)
            entry_px[:, close] = np.inf
        if not final:
            slot = day % lag
            failed_entry = np.zeros_like(intent)
            scheduled = day >= lag and (tape is None or np.isfinite(tape[:, day-lag]).all(axis=1))
            if np.any(scheduled):
                target = pending[slot] if tape is None else tape[:, day-lag]
                requested = target > 0
                target = np.where(panel.tradable[day] & np.asarray(scheduled)[..., None], target, 0.)
                if tape is None:
                    target = target / np.maximum(target.sum(axis=1, keepdims=True), 1.)
                delta = _trade(qty, cash, opening, target, ~panel.tradable[day], fee)
                delta = np.where(np.asarray(scheduled)[..., None], delta, 0.)
                entry_px = np.where((qty == 0) & (delta != 0), opening, entry_px)
                _book(qty, pnl, cash, delta, opening, fee, episodes[:, :, day], forced)
                entry_px[qty == 0] = np.inf
                failed_entry = requested & (qty == 0)
            if tape is None:
                pending[:, failed_entry] = 0.
                held = qty > 0
                exiting = held & ~intent
                intent = _signal(panel, score, rules, day, shifts, (held | intent) & ~failed_entry, entry_px)
                intent &= ~exiting & ~insolvent[:, None]
                pending[slot] = intent
            pay = qty * panel.settlements[day, 1:].sum(axis=0)
            cash -= pay.sum(axis=1)
            pnl -= pay
        nav[:, day] = cash + (qty * panel.closes[day]).sum(axis=1)
        insolvent |= nav[:, day] <= 0
        nav[insolvent, day] = np.nan
    return nav, episodes


def _book(qty, pnl, cash, delta, px, fee, episode, forced):
    notional = delta * px
    flow = -notional - np.abs(notional) * fee
    pnl += flow
    cash += flow.sum(axis=1)
    closed = (qty != 0.) & (np.abs(qty + delta) < 1e-14)
    qty += delta
    qty[closed] = 0.
    episode[0] += closed.sum(axis=1)
    episode[1] += np.where(closed, np.maximum(pnl, 0.), 0.).sum(axis=1)
    episode[2] += np.where(closed, np.maximum(-pnl, 0.), 0.).sum(axis=1)
    episode[3] += (closed & forced).sum(axis=1)
    pnl[closed] = 0.


def returns(nav):
    return nav / np.concatenate((np.ones_like(nav[:, :1]), nav[:, :-1]), axis=1) - 1.


def metrics(nav, episodes, ann):
    daily = returns(nav)
    sd = daily.std(axis=1, ddof=1) if daily.shape[1] > 1 else np.zeros(len(nav))
    sharpe = np.divide(daily.mean(axis=1) * np.sqrt(ann), sd,
                       out=np.zeros(len(nav)), where=sd > 1e-15)
    peak = np.maximum.accumulate(np.maximum(nav, 1.), axis=1)
    trades, gain, loss, forced = episodes.sum(axis=2)
    valid = np.isfinite(nav).all(axis=1) & (nav > 0).all(axis=1)
    pf = np.divide(gain, loss, out=np.full(len(nav), np.nan), where=loss > 0)
    return dict(net_return=np.where(valid, nav[:, -1] - 1., np.nan),
                sharpe=np.where(valid, sharpe, np.nan),
                mdd=np.where(valid, (1. - nav / peak).max(axis=1), np.nan),
                trades=trades.astype(int), profit_factor=pf, forced_delist_exits=forced.astype(int),
                gross_trade_profit=gain, gross_trade_loss=loss)
