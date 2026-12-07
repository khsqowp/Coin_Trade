"""K2 shared helpers: declared ports, position state, cross-sectional scores, causal scoping.

Conventions: history arrays are (bars, symbols) and cover rows strictly before the decision
cursor. Every module returns a per-symbol array, or a boolean mask for threshold-type slots.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np

POSITION = "position"


@dataclass(frozen=True)
class PositionState:
    """Explicit holdings implied by earlier targets. Reference prices are supplied by the caller."""

    held: np.ndarray         # bool (N,)
    entry_price: np.ndarray  # float (N,), NaN when flat
    held_bars: np.ndarray    # int (N,), decisions completed while held

    def __post_init__(self) -> None:
        if not (self.held.shape == self.entry_price.shape == self.held_bars.shape
                and self.held.ndim == 1 and self.held.dtype == bool):
            raise ValueError("position arrays must be aligned one-dimensional arrays")

    @classmethod
    def flat(cls, count: int) -> "PositionState":
        return cls(np.zeros(count, bool), np.full(count, np.nan), np.zeros(count, int))


def clean(values) -> np.ndarray:
    values = np.asarray(values, dtype=np.float64)
    return np.where(np.isfinite(values), values, np.nan)


def history_array(view, field: str, bars: int) -> np.ndarray:
    values = np.asarray(view.history(field, bars), dtype=np.float64)
    if values.ndim != 2 or values.shape[0] != bars:
        raise ValueError(f"expected ({bars}, symbols) history for {field}")
    return values


def safe_div(numerator, denominator) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.asarray(numerator, dtype=np.float64) / np.asarray(denominator, dtype=np.float64)
    return clean(np.where(np.asarray(denominator) == 0, np.nan, out))


def crosssec_z(values) -> np.ndarray:
    """Standardize across finite symbols at one instant. Constant scores map to 0."""
    x = clean(values)
    finite = np.isfinite(x)
    out = np.full(x.shape, np.nan)
    count = int(finite.sum())
    if count == 1:
        out[finite] = 0.0
    elif count > 1:
        mean, std = x[finite].mean(), x[finite].std()
        out[finite] = 0.0 if std == 0 else (x[finite] - mean) / std
    return out


class Declared:
    """Port declaration. A child edge may use only the declared input ports."""

    input_ports: frozenset = frozenset()
    required_ports: frozenset = frozenset()
    min_children = 0

    def port_rule(self, params) -> tuple[frozenset, frozenset]:
        return self.input_ports, self.required_ports


def validate_ports(module, params, ports) -> None:
    allowed, required = module.port_rule(params)
    names = set(ports)
    if POSITION in names or names - allowed:
        raise ValueError(f"{module.name}: undeclared ports {sorted(names - allowed)}")
    if required - names:
        raise ValueError(f"{module.name}: missing ports {sorted(required - names)}")
    if len(names) < module.min_children:
        raise ValueError(f"{module.name}: needs at least {module.min_children} child")


@dataclass(frozen=True)
class ScopedView:
    """Field-checked view handed to a module. Undeclared fields raise."""

    core: object
    fields: tuple

    def history(self, field: str, bars: int):
        if field not in self.fields:
            raise ValueError(f"undeclared field {field}")
        return self.core.history(field, bars)

