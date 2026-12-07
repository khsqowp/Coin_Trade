"""SP1 synthetic-only research spine. Strategy slots receive detached prefixes."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from itertools import product
import json
from typing import Callable, Iterator, Protocol

import numpy as np


CUTOFF = {"coin": date(2023, 11, 6), "us": date(2018, 10, 26), "kr": date(2018, 10, 26)}
SEALED = date(2026, 6, 1)
REQUIRED_GATES = (
    "time_oos", "symbol_oos", "event_exclusion", "static_benchmark", "double_cost",
    "extra_delay", "pit_delist", "bear_relative", "concentration", "g_research",
    "circular_null", "adjusted_null",
)


@dataclass(frozen=True)
class TrainPanel:
    market: str
    dates: tuple[date, ...]  # session close dates, in the market calendar
    symbols: tuple[str, ...]
    opens: np.ndarray
    closes: np.ndarray
    eligible: np.ndarray
    funding: np.ndarray  # signed rates, settled at open on existing quantity
    tradable: np.ndarray  # execution availability, independent of signal eligibility


class _BoundedPanel(TrainPanel):
    """Internal result of the TRAIN admission step."""


@dataclass(frozen=True)
class History:
    dates: tuple[date, ...]
    symbols: tuple[str, ...]
    closes: np.ndarray
    eligible: np.ndarray


@dataclass(frozen=True)
class Position:
    weights: tuple[float, ...]
    entry_prices: tuple[float, ...]


class SyntheticSource(Protocol):
    def __call__(self, through: date) -> TrainPanel: ...


class Universe(Protocol):
    def __call__(self, history: History) -> np.ndarray: ...


class Signal(Protocol):
    def __call__(self, history: History) -> np.ndarray: ...


class Entry(Protocol):
    def __call__(self, history: History, proposal: np.ndarray) -> np.ndarray: ...


class Exit(Protocol):
    def __call__(self, history: History, position: Position) -> np.ndarray: ...


class Sizing(Protocol):
    def __call__(self, proposal: np.ndarray) -> np.ndarray: ...


class Risk(Protocol):
    def __call__(self, target: np.ndarray) -> np.ndarray: ...


class Cost(Protocol):
    def __call__(self, market: str) -> tuple[float, float]: ...


class Validation(Protocol):
    def __call__(self, result: dict) -> dict[str, bool]: ...


class Correction(Protocol):
    def __call__(self, p: float, denominator: int) -> float: ...


class Reporting(Protocol):
    def __call__(self, report: dict) -> None: ...


class Infrastructure(Protocol):
    def __call__(self, cells: Iterator[dict], evaluate: Callable[[dict], dict]) -> Iterator[dict]: ...


def load_synthetic(market: str, through: date, source: SyntheticSource) -> TrainPanel:
    if type(through) is not date or through > CUTOFF[market] or through >= SEALED:
        raise ValueError("requested close date exceeds TRAIN boundary")
    panel = source(through)
    dates = panel.dates
    if (panel.market != market or len(dates) < 3 or
            any(type(day) is not date for day in dates) or
            any(a >= b for a, b in zip(dates, dates[1:])) or dates[-1] > through):
        raise ValueError("invalid panel close date axis")
    if not panel.symbols or len(set(panel.symbols)) != len(panel.symbols):
        raise ValueError("invalid symbol axis")
    shape = (len(dates), len(panel.symbols))
    fields = (panel.opens, panel.closes, panel.eligible, panel.funding, panel.tradable)
    if any(a.shape != shape for a in fields):
        raise ValueError("panel axis mismatch")
    if (panel.eligible.dtype != bool or panel.tradable.dtype != bool or
            not all(np.isfinite(a).all() for a in (panel.opens, panel.closes, panel.funding)) or
            (panel.opens <= 0).any() or (panel.closes <= 0).any() or
            (market != "coin" and panel.funding.any())):
        raise ValueError("invalid prices, masks or funding")
    return _BoundedPanel(market, tuple(dates), tuple(panel.symbols), *(a.copy() for a in fields))


def prefix(panel: TrainPanel, end: int) -> History:
    # At open t the newest close is t-1. Slices own their storage.
    return History(panel.dates[:end], panel.symbols,
                   panel.closes[:end].copy(), panel.eligible[:end].copy())


@dataclass(frozen=True)
class Clock:
    warmup: int
    step: int
    lag: int

    def __post_init__(self):
        if (any(type(x) is not int for x in (self.warmup, self.step, self.lag)) or
                self.warmup < 0 or self.step < 1 or self.lag not in (1, 2)):
            raise ValueError("invalid warmup, rebalancing step or next-open lag")

    def scheduled(self, next_open: int) -> bool:
        decision = next_open - 1
        return decision >= self.warmup and (decision - self.warmup) % self.step == 0

    def fill(self, next_open: int) -> int:
        return next_open + self.lag - 1


def standard_cost(market: str) -> tuple[float, float]:
    return {"coin": (.0006, .0006), "us": (.001, .001), "kr": (.00065, .00245)}[market]


def turnover_cost(delta: np.ndarray, fees: tuple[float, float]) -> float:
    return float(np.maximum(delta, 0).sum() * fees[0] - np.minimum(delta, 0).sum() * fees[1])


def funding_cash(notional: np.ndarray, rates: np.ndarray) -> float:
    return -float(notional @ rates)


def close_barriers(tp: float, sl: float) -> Exit:
    if not (np.isfinite([tp, sl]).all() and tp > 0 and sl > 0):
        raise ValueError("TP and SL must be positive")

    def exit_mask(history: History, position: Position) -> np.ndarray:
        entry = np.asarray(position.entry_prices)
        direction = np.sign(position.weights)
        change = np.divide(history.closes[-1], entry, out=np.ones_like(entry), where=entry > 0)
        move = direction * (change - 1)
        return (move >= tp) | (move <= -sl)

    return exit_mask


@dataclass(frozen=True)
class Strategy:
    universe: Universe
    signal: Signal
    entry: Entry
    exit: Exit
    sizing: Sizing
    risk: Risk

    def target(self, panel: TrainPanel, end: int) -> np.ndarray:
        eligible = self.universe(prefix(panel, end))
        raw = self.signal(prefix(panel, end))
        entered = self.entry(prefix(panel, end), raw)
        target = np.asarray(self.risk(self.sizing(entered)), dtype=float)
        if (target.shape != (len(panel.symbols),) or eligible.shape != target.shape or
                eligible.dtype != bool or not np.isfinite(target).all() or
                np.abs(target).sum() > 1.0 + 1e-10):
            raise ValueError("invalid target or universe")
        return np.where(eligible & panel.eligible[end - 1], target, 0.0)


def rebalance(cash, current, target, fees):
    equity = cash + float(current.sum())
    if not np.isfinite(equity) or equity <= 0:
        raise ValueError("insolvent before trade")
    remaining = equity
    for _ in range(64):
        desired = remaining * target
        updated = equity - turnover_cost(desired - current, fees)
        if abs(updated - remaining) <= 1e-13 * equity:
            desired = updated * target
            return equity - float(desired.sum()) - turnover_cost(desired - current, fees), desired
        remaining = updated
    raise ValueError("transaction cost iteration did not converge")


def simulate(panel: TrainPanel, strategy: Strategy, clock: Clock, cost: Cost,
             *, cost_multiplier: int = 1, shift: int | None = None) -> dict:
    if type(panel) is not _BoundedPanel:
        raise ValueError("execution requires loader-admitted TRAIN data")
    if type(cost_multiplier) is not int or cost_multiplier not in (1, 2):
        raise ValueError("expected integer baseline or double cost")
    fees = tuple(rate * cost_multiplier for rate in cost(panel.market))
    if len(fees) != 2 or not all(np.isfinite(f) and 0 <= f < 0.5 for f in fees):
        raise ValueError("invalid buy/sell fees")
    terminal = len(panel.dates) - 1
    schedule = {t: strategy.target(panel, t) for t in range(1, terminal)
                if clock.scheduled(t) and clock.fill(t) < terminal}
    decisions = len(schedule)
    if shift is not None:
        if type(shift) is not int or not 0 <= shift < terminal - clock.lag:
            raise ValueError("invalid circular offset")
        schedule = {1 + (t - 1 + shift) % (terminal - clock.lag): w
                    for t, w in schedule.items()}
    return execute(panel, strategy.exit, clock, fees, schedule, decisions)


def execute(panel, exit_slot, clock, fees, schedule, decisions):
    cash = 1.0
    qty = np.zeros(len(panel.symbols))
    entry_prices = qty.copy()
    nav = np.ones(len(panel.dates))
    orders, fills = {}, []
    terminal = len(nav) - 1
    for t, prices in enumerate(panel.opens):
        current = qty * prices
        cash += funding_cash(current, panel.funding[t])
        if t == terminal:
            if np.any((qty != 0) & ~panel.tradable[t]):
                raise ValueError("terminal position lacks a tradable open")
            nav[t] = cash + current.sum() - turnover_cost(-current, fees)
            break
        if t and clock.fill(t) < terminal:
            equity = cash + float(current.sum())
            if equity <= 0 or not np.isfinite(equity):
                raise ValueError("insolvent before decision")
            # Use the preceding close for position weights. Today's open/funding stays internal.
            prior_notional = qty * panel.closes[t - 1]
            position = Position(tuple(prior_notional / nav[t - 1]), tuple(entry_prices))
            mask = exit_slot(prefix(panel, t), position)
            if mask.shape != qty.shape or mask.dtype != bool:
                raise ValueError("invalid exit mask")
            if t in schedule or mask.any():
                orders[clock.fill(t)] = (schedule.get(t), mask.copy())
        if t in orders:
            target, mask = orders.pop(t)
            cash, qty, entry_prices = fill_order(
                cash, current, qty, entry_prices, prices, panel.tradable[t], target, mask, fees)
            fills.append(t)
        nav[t] = cash + float(qty @ panel.closes[t])
        if nav[t] <= 0 or not np.isfinite(nav[t]):
            raise ValueError("invalid close NAV")
    if nav[-1] <= 0 or not np.isfinite(nav[-1]):
        raise ValueError("invalid terminal NAV")
    return {"nav": nav, "fills": fills, "decisions": decisions,
            "terminal_open_liquidation": terminal}


def fill_order(cash, current, qty, entry_prices, prices, tradable, target, mask, fees):
    if target is None:  # Exit-only orders preserve the exact quantity in other positions.
        desired = np.where(mask, 0.0, current)
        delta = desired - current
        cash -= float(delta.sum()) + turnover_cost(delta, fees)
    else:
        cash, desired = rebalance(cash, current, np.where(mask, 0.0, target), fees)
        delta = desired - current
    if np.any((np.abs(delta) > 1e-12) & ~tradable):
        raise ValueError("order requires an unavailable open")
    new_qty = desired / prices
    entry_prices = np.where(new_qty == 0, 0, np.where(
        np.sign(new_qty) != np.sign(qty), prices, entry_prices))
    return cash, new_qty, entry_prices


def circular_null(panel, strategy, clock, cost, observed, *, seed: int) -> dict:
    """Rotate the decision clock, using the observed fill/accounting implementation."""
    support = len(panel.dates) - 2 - clock.lag
    if support < 1:
        raise ValueError("no nonzero circular offsets")
    shifts = np.random.default_rng(seed).choice(support, size=1000, replace=support < 1000) + 1
    exceed = sum(simulate(panel, strategy, clock, cost, shift=int(s))["nav"][-1] >= observed
                 for s in shifts)
    unique = len(set(shifts))
    return {"draws": 1000, "unique_offsets": unique, "exceedances": exceed,
            "p": max((1 + exceed) / 1001, 1 / (unique + 1))}


def canonical(payload) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def expand(config: dict) -> Iterator[dict]:
    axes = config["slots"]
    if "cell_id" in config:
        raise ValueError("cell_id is reserved")
    if not isinstance(axes, dict) or not axes:
        raise ValueError("expected slot axes")
    names = sorted(axes)
    for name in names:
        values = axes[name]
        if (not isinstance(values, list) or not values or
                len({canonical(value) for value in values}) != len(values)):
            raise ValueError(f"empty or duplicate slot axis: {name}")
    scope = {k: v for k, v in config.items() if k != "slots"}
    for combination in product(*(axes[name] for name in names)):
        payload = {**scope, "slots": dict(zip(names, combination, strict=True))}
        encoded = canonical(payload)
        yield {"cell_id": sha256(encoded.encode()).hexdigest(), **json.loads(encoded)}


def serial(cells: Iterator[dict], evaluate: Callable[[dict], dict]) -> Iterator[dict]:
    for cell in cells:
        yield evaluate(cell)


def approve(evidence: dict[str, bool], *, synthetic: bool) -> dict:
    missing = [key for key in REQUIRED_GATES if evidence.get(key) is not True]
    return {"approved": not synthetic and not missing, "missing_or_failed": missing}


def bonferroni(p: float, denominator: int) -> float:
    if type(denominator) is not int or denominator < 1 or not 0 <= p <= 1:
        raise ValueError("invalid probability or denominator")
    return min(1.0, p * denominator)


def run(config: dict, evaluate: Callable[[dict], dict], *,
        infrastructure: Infrastructure = serial) -> dict:
    """Count generated smoke cells before evaluation and reconcile all returned IDs."""
    cells = list(expand(config))
    ids = {cell["cell_id"] for cell in cells}

    def safe(cell: dict) -> dict:
        try:
            return {"cell_id": cell["cell_id"], "status": "ok", "result": evaluate(cell)}
        except Exception as exc:
            return {"cell_id": cell["cell_id"], "status": "error",
                    "error": type(exc).__name__, "detail": str(exc)}

    rows = list(infrastructure(iter(cells), safe))
    actual = {row["cell_id"] for row in rows}
    if len(rows) != len(ids) or actual != ids:
        raise ValueError("lost, duplicated or foreign cell IDs")
    return {"cells_counted_in_denominator": len(ids), "research_denominator_delta": 0,
            "rows": sorted(rows, key=lambda row: row["cell_id"])}


def bind_slots(choices: dict, catalog: dict[str, dict[str, Callable]]) -> dict:
    """Resolve JSON names through a local allowlist. Never import a path from JSON."""
    if choices.keys() != catalog.keys():
        raise ValueError("slot configuration does not match the catalog")
    bound = {}
    for slot, choice in choices.items():
        name, params = (choice, {}) if isinstance(choice, str) else (
            choice["implementation"], choice["params"])
        if name not in catalog[slot] or not isinstance(params, dict):
            raise ValueError(f"unregistered implementation for {slot}")
        bound[slot] = catalog[slot][name](**params)
    return bound


def assess(result: dict, validation: Validation, correction: Correction, *,
           denominator: int, synthetic: bool) -> dict:
    """Only this layer translates evidence into an approval decision."""
    evidence = validation(result).copy()
    null = result.get("null", {})
    p = null.get("p")
    unique = null.get("unique_offsets")
    draws = null.get("draws")
    exceed = null.get("exceedances")
    valid = (type(draws) is int and draws == 1000 and type(unique) is int and
             1 <= unique <= draws and type(exceed) is int and 0 <= exceed <= draws and
             type(p) is float and p == max((1 + exceed) / (draws + 1), 1 / (unique + 1)))
    adjusted = correction(p, denominator) if valid else None
    # A pluggable postprocessor may be stricter, but the mandatory floor still applies.
    evidence["circular_null"] = valid and p <= .05
    evidence["adjusted_null"] = valid and max(adjusted, bonferroni(p, denominator)) <= .05
    return {**approve(evidence, synthetic=synthetic), "evidence": evidence,
            "adjusted_p": adjusted}
