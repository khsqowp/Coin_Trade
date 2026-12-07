"""Causal regime detection and explicit strategy assignment for RM4."""
from dataclasses import dataclass
from enum import Enum
from itertools import product
from math import isfinite
from statistics import fmean, pstdev
from types import MappingProxyType
from typing import Iterable, Iterator, Mapping, Protocol

from rm0_contract import CausalView, Module, ParamAxis, Scalar, Slot
from rm4_position import PositionTarget


class Regime(str, Enum):
    LOW = "low"
    HIGH = "high"


class RegimeDetector(Module, Protocol):
    def evaluate(self, view: CausalView, params: Mapping[str, Scalar],
                 inputs: Mapping[str, object]) -> Regime: ...


class StrategySelector(Protocol):
    def select(self, view: CausalView, regime: Regime) -> str: ...


@dataclass(frozen=True)
class SwitchDecision:
    strategy: str
    target: PositionTarget


class StrategySwitcher(Protocol):
    def switch(self, view: CausalView, strategy: str,
               targets: Mapping[str, PositionTarget]) -> SwitchDecision: ...


def _prices(view: CausalView, bars: int) -> tuple[float, ...]:
    prices = view.history("close", bars)
    if len(prices) != bars:
        raise ValueError("incomplete close history")
    if any(type(price) not in (int, float) or not isfinite(price) or price <= 0
           for price in prices):
        raise ValueError("expected positive finite closes")
    return prices


@dataclass(frozen=True)
class MovingAverage:
    name = "rm4_moving_average"
    version = "1"
    slot = Slot.INDICATOR
    param_axes = MappingProxyType({"window": ParamAxis(3, 7, 2, int)})
    requires_fields = ("close",)
    warmup = 7

    def evaluate(self, view: CausalView, params: Mapping[str, Scalar],
                 inputs: Mapping[str, object]) -> Regime:
        prices = _prices(view, params["window"])
        return Regime.HIGH if prices[-1] >= fmean(prices) else Regime.LOW


@dataclass(frozen=True)
class Volatility:
    name = "rm4_volatility"
    version = "1"
    slot = Slot.INDICATOR
    param_axes = MappingProxyType({
        "window": ParamAxis(3, 7, 2, int),
        "threshold": ParamAxis(0.005, 0.015, 0.005, float),
    })
    requires_fields = ("close",)
    warmup = 8

    def evaluate(self, view: CausalView, params: Mapping[str, Scalar],
                 inputs: Mapping[str, object]) -> Regime:
        prices = _prices(view, params["window"] + 1)
        returns = (end / start - 1 for start, end in zip(prices, prices[1:]))
        return Regime.HIGH if pstdev(returns) >= params["threshold"] else Regime.LOW


@dataclass(frozen=True)
class Drawdown:
    name = "rm4_drawdown"
    version = "1"
    slot = Slot.INDICATOR
    param_axes = MappingProxyType({
        "window": ParamAxis(3, 7, 2, int),
        "threshold": ParamAxis(0.01, 0.03, 0.01, float),
    })
    requires_fields = ("close",)
    warmup = 7

    def evaluate(self, view: CausalView, params: Mapping[str, Scalar],
                 inputs: Mapping[str, object]) -> Regime:
        prices = _prices(view, params["window"])
        drawdown = 1 - prices[-1] / max(prices)
        return Regime.HIGH if drawdown >= params["threshold"] else Regime.LOW


@dataclass(frozen=True)
class AssignmentSelector:
    low: str
    high: str

    def select(self, view: CausalView, regime: Regime) -> str:
        return {Regime.LOW: self.low, Regime.HIGH: self.high}[regime]


def assignment_grid(strategy_ids: Iterable[str]) -> Iterator[AssignmentSelector]:
    """Every LOW × HIGH assignment, including static and reversed pairings."""
    ids = tuple(strategy_ids)
    if not ids or any(not isinstance(key, str) or not key.strip() for key in ids):
        raise ValueError("expected nonempty strategy IDs")
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate strategy IDs")
    for low, high in product(sorted(ids), repeat=2):
        yield AssignmentSelector(low, high)


@dataclass(frozen=True)
class DirectSwitcher:
    def switch(self, view: CausalView, strategy: str,
               targets: Mapping[str, PositionTarget]) -> SwitchDecision:
        return SwitchDecision(strategy, targets[strategy])
