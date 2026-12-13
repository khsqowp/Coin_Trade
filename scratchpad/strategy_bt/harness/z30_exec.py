"""K3 closed-loop execution with periodic rebalancing, PIT liquidity mask, and per-asset weight cap."""
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pandas as pd

from ba5_common import digest
from k1_kernel import AccountingKernel, AccountingResult, _retirement_price, _trade
from k1_view import Panel
from k2_executor import required_bars, to_weights
from k3_exec import Book, Views, _fields, unlevered
from z21_cashweight import CashWeight

LIQUIDITY = "z30_liquidity.npz"
LIQUIDITY_CAP = 8 * 1024**2
COIN_TRAIN_CUTOFF_MS = 1_699_228_800_000  # 2023-11-06T00:00:00Z
LIQ_WINDOW = 21
LIQ_MIN_OBS = 6
LIQ_QUANTILES = (0, 20, 40, 50, 60, 75)
PERIODS = (1, 2, 3, 5, 7)


def load_liquidity(raw, pin, panel: Panel) -> np.ndarray:
    """Validate SHA-pinned PIT coin TRAIN quote-volume snapshot against the frozen Z8 panel."""
    if len(raw) > LIQUIDITY_CAP or digest(raw) != pin:
        raise ValueError("z30 liquidity SHA or size differs")
    n_complete = len(panel.dates) - 1
    n_syms = len(panel.symbols)
    expected = {
        "dates_ms.npy": n_complete * 8,
        "symbols.npy": n_syms * 24,
        "qvol_eff.npy": n_complete * n_syms * 8,
    }
    with ZipFile(BytesIO(raw)) as archive:
        members = archive.infolist()
        if (len(members) != len(expected)
                or {m.filename for m in members} != set(expected)
                or any(not expected[m.filename] <= m.file_size <= expected[m.filename] + 4096
                       for m in members)):
            raise ValueError("invalid expanded liquidity archive")
    with np.load(BytesIO(raw), allow_pickle=False) as arrays:
        dates_ms = np.asarray(arrays["dates_ms"], dtype=np.int64)
        symbols = tuple(bytes(s).rstrip(b"\x00").decode("ascii") for s in arrays["symbols"])
        qvol_eff = np.asarray(arrays["qvol_eff"], dtype=np.float64)
    panel_ms = panel.dates[:-1].as_unit("ms").asi8.astype(np.int64)
    if (dates_ms.shape != panel_ms.shape or not np.array_equal(dates_ms, panel_ms)
            or int(dates_ms.max()) > COIN_TRAIN_CUTOFF_MS):
        raise ValueError("liquidity date axis mismatch or exceeds TRAIN cutoff")
    if symbols != tuple(panel.symbols):
        raise ValueError("liquidity symbol axis mismatch")
    if qvol_eff.shape != (n_complete, n_syms):
        raise ValueError("liquidity qvol_eff shape mismatch")
    if np.any(panel.tradable[:-1] & (~np.isfinite(qvol_eff) | (qvol_eff <= 0.0))):
        raise ValueError("missing or nonpositive qvol_eff on tradable day")
    qvol_eff.setflags(write=False)
    return qvol_eff


def pit_liquidity_masks(
    qvol_eff: np.ndarray,
    full_eligible: np.ndarray,
    quantiles=LIQ_QUANTILES,
    *,
    window: int = LIQ_WINDOW,
    min_obs: int = LIQ_MIN_OBS,
) -> dict[int, np.ndarray]:
    """Build strictly causal PIT cross-sectional liquidity quantile masks.

    For each decision day d, rolling_liq[d, s] uses ONLY qvol_eff[max(0, d-window+1) .. d, s]
    (completed daily effective quote volume <= d). The quantile threshold on day d is computed
    exclusively over full_eligible[d] symbols, never reading rows > d.
    """
    qvol = np.asarray(qvol_eff, dtype=np.float64)
    elig_full = np.asarray(full_eligible, dtype=bool)
    n_days, n_syms = elig_full.shape
    if qvol.shape != (n_days - 1, n_syms):
        raise ValueError("qvol_eff and full_eligible shapes incompatible")
    q_clean = np.where(np.isfinite(qvol) & (qvol > 0.0), qvol, np.nan)
    rolling_liq = (
        pd.DataFrame(q_clean)
        .rolling(window, min_periods=min(min_obs, window))
        .median()
        .to_numpy(dtype=np.float64)
    )
    masks = {}
    for q in quantiles:
        if type(q) is not int or not 0 <= q < 100:
            raise ValueError(f"invalid liquidity quantile: {q}")
        if q == 0:
            mask = np.ones((n_days, n_syms), dtype=bool)
            mask[-1] = False
            masks[q] = mask
            continue
        mask = np.zeros((n_days, n_syms), dtype=bool)
        prob = q / 100.0
        for d in range(n_days - 1):
            row_elig = elig_full[d] & np.isfinite(rolling_liq[d]) & (rolling_liq[d] > 0.0)
            if row_elig.any():
                thr = float(np.quantile(rolling_liq[d, row_elig], prob))
                mask[d] = row_elig & (rolling_liq[d] >= thr)
        mask.setflags(write=False)
        masks[q] = mask
    return masks


def rebalance_mask(dates, period: int, offset: int) -> np.ndarray:
    """Calendar-anchored rebalance schedule mask; period=7 matches UTC weekday (0=Mon..6=Sun)."""
    if type(period) is not int or period not in PERIODS:
        raise ValueError("invalid rebalance period")
    if type(offset) is not int or not 0 <= offset < period:
        raise ValueError("invalid rebalance offset")
    ordinals = np.fromiter(
        (d.date().toordinal() - 1 for d in dates), dtype=np.int64, count=len(dates)
    )
    mask = (ordinals % period) == offset
    mask.setflags(write=False)
    return mask


def cap_weights(weights: np.ndarray, cap: float) -> np.ndarray:
    """Water-filling per-asset weight cap on long weights; unallocated excess stays in cash."""
    w = np.asarray(weights, dtype=np.float64)
    if not (0.0 < cap <= 1.0):
        raise ValueError("invalid per-asset weight cap")
    if (w < 0.0).any() or not np.isfinite(w).all():
        raise ValueError("weights must be finite and nonnegative")
    if cap >= 1.0 or not (w > cap).any():
        return w.copy()
    total = float(w.sum())
    if total <= 0.0:
        return np.zeros_like(w)
    active = w > 0.0
    count = int(active.sum())
    if count * cap <= total + 1e-15:
        out = np.zeros_like(w)
        out[active] = cap
        return out
    out = np.zeros_like(w)
    remaining_mask = active.copy()
    remaining_budget = total
    for _ in range(count):
        sub = w[remaining_mask]
        sub_sum = float(sub.sum())
        if sub_sum <= 0.0:
            break
        scaled = sub * (remaining_budget / sub_sum)
        over = scaled > cap
        if not over.any():
            out[remaining_mask] = scaled
            break
        idx = np.flatnonzero(remaining_mask)
        pinned = idx[over]
        out[pinned] = cap
        remaining_mask[pinned] = False
        remaining_budget -= cap * len(pinned)
        if remaining_budget <= 0.0:
            break
    gross = float(out.sum())
    if gross > 1.0:
        out *= (1.0 - 1e-15) / gross
    return out


def execute(
    tree,
    panel: Panel,
    views: Views,
    fees,
    *,
    delay: int = 1,
    cost: int = 1,
    start: int = 0,
    stop=None,
    exposure=None,
    rebalance=None,
    max_weight: float = 1.0,
):
    """Run one long-only K2 tree on K1's daily clock with periodic rebalancing & weight cap.

    Non-rebalance days submit no new target order (held shares drift without rebalancing trades),
    while daily funding, forced delisting retirement, and end-of-window liquidation run every day.
    """
    if views.panel is not panel:
        raise ValueError("views and execution panel must share an axis")
    kernel = AccountingKernel(panel, fees, delay, cost)
    if (panel.market not in ("coin_um", "us_equity") or type(delay) is not int or delay not in (1, 2)
            or type(cost) is not int or cost not in (1, 2) or len(fees) != 2
            or any(isinstance(f, (bool, np.bool_)) or not 0 <= f * cost < .5 for f in fees)):
        raise ValueError("invalid execution scenario")
    if not (0.0 < max_weight <= 1.0):
        raise ValueError("invalid max_weight")
    fees = tuple(f * cost for f in fees)
    end = len(panel.dates) - 1 if stop is None else stop
    warmup = required_bars(tree)
    if not 0 <= start < end < len(panel.dates) or views.max_bars < warmup:
        raise ValueError("invalid execution window or view depth")
    if rebalance is not None and len(rebalance) != len(panel.dates):
        raise ValueError("rebalance schedule length mismatch")
    fields = tuple(sorted(_fields(tree)))
    book = Book.flat(len(panel.symbols))
    nav = np.ones((1, len(panel.dates)))
    episodes = np.zeros((4, 1, len(panel.dates)))
    fills = np.zeros(nav.shape, dtype=bool)
    pending, tape = {}, {}
    for day in range(start, end + 1):
        opening = panel.opens[day]
        forced = panel.retire[day]
        daily = episodes[:, :, day]
        book.funding(panel.settlements[day, 0])
        if not book.equity(opening) > 0:
            raise ArithmeticError("nonpositive opening equity")
        if forced.any() or day == end:
            price = _retirement_price(opening, book.qty, forced, panel.haircut)
            book.trade(-book.qty * (forced | (day == end)), price, fees, daily, forced)
        if day < end:
            if day in pending:
                target = pending.pop(day)
                tradable = panel.tradable[day]
                delta = _trade(book.qty, book.cash, opening, target * tradable, ~tradable, fees)
                book.trade(delta, opening, fees, daily, forced)
                fills[0, day] = True
            book.funding(panel.settlements[day, 1:].sum(axis=0))
            book.age += book.qty[0] > 0
            if day + 1 >= warmup and day + delay < end and (rebalance is None or rebalance[day]):
                target = to_weights(tree, views.at(day, fields), book.position())
                if exposure is not None:
                    target = CashWeight.apply(target, exposure[day])
                if target.hedge_symbols or any(weight < 0 for weight in target.weights.values()):
                    raise ValueError("K3 supports long allocations and residual cash only")
                orders = kernel._orders([{day: unlevered(target)}])
                weights = orders[day + delay][0][1]
                weights *= panel.eligible[day]
                if max_weight < 1.0:
                    weights = cap_weights(weights, max_weight)
                pending[day + delay] = weights
                tape[day] = weights
        nav[0, day] = book.equity(panel.closes[day])
        if not nav[0, day] > 0:
            raise ArithmeticError("nonpositive closing equity")
    return AccountingResult(nav, episodes, fills), tape
