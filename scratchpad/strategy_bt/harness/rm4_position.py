"""Portfolio intent and execution capability contract for RM4."""
from dataclasses import dataclass
from math import fsum, isfinite
from types import MappingProxyType
from typing import Mapping, Protocol


@dataclass(frozen=True)
class PositionTarget:
    """Signed notional fractions of equity. Hedge legs are included in weights."""

    weights: Mapping[str, float]
    hedge_symbols: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        weights = dict(self.weights)
        for symbol, weight in weights.items():
            if not isinstance(symbol, str) or not symbol.strip():
                raise ValueError("invalid symbol")
            if type(weight) not in (int, float) or not isfinite(weight):
                raise ValueError("weights must be finite numbers")
        active = {symbol: weight for symbol, weight in weights.items() if weight}
        hedges = frozenset(self.hedge_symbols)
        if not hedges <= active.keys():
            raise ValueError("each hedge must name an active leg")
        fsum(abs(weight) for weight in active.values())  # Reject nonrepresentable gross.
        object.__setattr__(self, "weights", MappingProxyType(active))
        object.__setattr__(self, "hedge_symbols", hedges)

    @property
    def gross(self) -> float:
        return fsum(abs(weight) for weight in self.weights.values())

    @property
    def net(self) -> float:
        return fsum(self.weights.values())

    @property
    def unallocated(self) -> float:
        """Unused unit gross budget. The accounting kernel determines actual cash."""
        return max(0.0, 1.0 - self.gross)


@dataclass(frozen=True)
class MarketTerms:
    shortable: bool
    borrow_rate_per_bar: float | None
    funding_model: str | None
    liquidation_model: str | None


class MarketAdapter(Protocol):
    """Point-in-time market terms supplied by the core at the execution clock."""

    @property
    def market(self) -> str: ...

    def terms(self, symbol: str) -> MarketTerms: ...


def require_supported(target: PositionTarget, adapter: MarketAdapter) -> None:
    """Reject unsupported accounting before handing a target to a kernel."""
    market = adapter.market
    if market not in ("us_equity", "coin_um"):
        raise NotImplementedError(f"unsupported market: {market}")
    if target.gross > 1.0:
        raise NotImplementedError("leveraged targets require margin and liquidation accounting")
    for symbol, weight in target.weights.items():
        if market == "us_equity" and weight < 0:
            raise NotImplementedError("US equity short and borrow accounting")
        terms = adapter.terms(symbol)
        if weight < 0 and not terms.shortable:
            raise ValueError(f"short unavailable: {symbol}")
        if terms.borrow_rate_per_bar is not None:
            raise NotImplementedError("borrow-cost accounting")
        if market == "coin_um" and terms.funding_model != "um_settlements":
            raise NotImplementedError("UM targets require settlement-event funding")
        if market == "us_equity" and terms.funding_model is not None:
            raise NotImplementedError("funding on US equity targets")
        if terms.liquidation_model is not None:
            raise NotImplementedError("explicit liquidation modeling")
