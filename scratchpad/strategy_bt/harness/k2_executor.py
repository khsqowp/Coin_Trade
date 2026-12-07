"""K2 module-tree executor: causal view and explicit position state to RM4 PositionTarget.

No accounting happens here. Fills, delay, fees, funding, cash and NAV belong to the kernel.
`to_weights` is the adapter for K1. Reference prices in `advance` are a research proxy
(last completed close), and the kernel should replace them with actual fill prices.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping, Sequence

import numpy as np

from k2_common import POSITION, PositionState, ScopedView, clean
from k2_compose import validate_tree
from rm0_contract import ModuleNode, Slot
from rm4_position import PositionTarget


@dataclass(frozen=True)
class ArrayView:
    """Test and tape view. History covers rows strictly before the cursor, as K1 does."""

    fields: Mapping[str, np.ndarray]
    symbols: tuple
    cursor: int

    def history(self, field: str, bars: int) -> np.ndarray:
        if field not in self.fields:
            raise ValueError(f"unknown field {field}")
        if type(bars) is not int or not 1 <= bars <= self.cursor:
            raise ValueError("insufficient completed history")
        return np.array(self.fields[field][self.cursor - bars:self.cursor], copy=True)


def required_bars(node: ModuleNode) -> int:
    """Stacked warmup: a node's warmup plus the deepest child's requirement."""
    return node.module.warmup + max((required_bars(child) for _, child in node.children), default=0)


def evaluate_node(node: ModuleNode, view, position: PositionState) -> np.ndarray:
    inputs = {port: evaluate_node(child, view, position) for port, child in node.children}
    inputs[POSITION] = position
    scoped = ScopedView(view, node.module.requires_fields)
    return node.module.implementation.evaluate(scoped, node.params, MappingProxyType(inputs))


def _check_root(tree: ModuleNode) -> None:
    if tree.module.slot is not Slot.SIZING:
        raise ValueError("tree root must be a Sizing module")
    validate_tree(tree)


def weights_vector(tree: ModuleNode, view, position: PositionState | None = None) -> np.ndarray:
    _check_root(tree)
    count = len(view.symbols)
    position = PositionState.flat(count) if position is None else position
    if position.held.shape != (count,):
        raise ValueError("position must align with the view symbols")
    vector = np.asarray(evaluate_node(tree, view, position), dtype=np.float64)
    if not np.isfinite(vector).all():
        raise ValueError("non-finite target weights")  # never hide NaN as flat
    return vector


def to_weights(tree: ModuleNode, view, position: PositionState | None = None) -> PositionTarget:
    """Adapter for K1: causal view and explicit holdings in, signed target weights out."""
    vector = weights_vector(tree, view, position)
    return PositionTarget({s: float(w) for s, w in zip(view.symbols, vector) if w})


def advance(position: PositionState, weights, last_close) -> PositionState:
    """Holdings implied by a target. Kept names age and keep their reference price."""
    held = np.asarray(weights, dtype=np.float64) > 0
    kept = held & position.held
    close = clean(last_close)
    entry = np.where(kept, position.entry_price, np.where(held, close, np.nan))
    bars = np.where(kept, position.held_bars + 1, 0)
    return PositionState(held, entry, bars)


def run_tape(tree: ModuleNode, fields: Mapping[str, np.ndarray], symbols: Sequence[str],
             days: Sequence[int]) -> np.ndarray:
    """Weights on each decision cursor in `days`, with holdings carried between decisions."""
    symbols = tuple(symbols)
    position = PositionState.flat(len(symbols))
    out = np.zeros((len(days), len(symbols)))
    for row, cursor in enumerate(days):
        view = ArrayView(fields, symbols, cursor)
        out[row] = weights_vector(tree, view, position)
        position = advance(position, out[row], view.history("close", 1)[0])
    return out


def ablate(node: ModuleNode, *, port: str | None = None,
           module_name: str | None = None) -> ModuleNode:
    """Remove matching child edges, recursively. The result is validated at run time."""
    if (port is None) == (module_name is None):
        raise ValueError("give exactly one of port or module_name")
    kept = tuple((p, ablate(child, port=port, module_name=module_name))
                 for p, child in node.children
                 if not (p == port or child.module.name == module_name))
    return ModuleNode(node.module, dict(node.params), kept)
