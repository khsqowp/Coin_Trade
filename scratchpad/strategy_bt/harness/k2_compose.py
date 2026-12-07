"""K2 composites, tree validation and the default registry.

Composites own named child edges and implement the same Module protocol. Registration gives
them only a parameter grid. The calling plan attaches children through `make_node`.
"""
from __future__ import annotations

from types import MappingProxyType

import numpy as np

from k2_atoms import ATOMS
from k2_common import Declared, crosssec_z, validate_ports
from k2_indicators import INDICATORS
from rm0_contract import ModuleNode, ModuleRegistry, ParamAxis, Slot

SLOTS = 4  # maximum children for a condition combiner


class ConditionCombiner(Declared):
    """AND (min), OR (max), or WEIGHTED (weighted mean) over standardized child scores.

    Missing data propagates as NaN, so a symbol with any NaN child stays out of the set.
    Weights `w0..w3` are active only in WEIGHTED mode and are over the present children.
    """

    name = "k2_condition_combiner"
    version = "1"
    slot = Slot.CONDITION
    requires_fields = ()
    warmup = 0
    min_children = 1
    input_ports = frozenset(f"c{i}" for i in range(SLOTS))
    param_axes = MappingProxyType({
        "mode": ParamAxis(0, 2, 1, int),
        **{f"w{i}": ParamAxis(0.0, 1.0, 0.5, float, (), (("mode", 2),)) for i in range(SLOTS)},
    })

    def evaluate(self, view, params, inputs):
        keys = [f"c{i}" for i in range(SLOTS) if f"c{i}" in inputs]
        z = np.stack([crosssec_z(inputs[key]) for key in keys])
        mode = params["mode"]
        if mode == 0:
            return np.minimum.reduce(z)
        if mode == 1:
            return np.maximum.reduce(z)
        weights = np.array([params[key.replace("c", "w")] for key in keys])
        if weights.sum() <= 0:
            raise ValueError("weighted combiner needs a positive weight")
        return (weights[:, None] * z).sum(axis=0) / weights.sum()


class ExitOr(Declared):
    """Exit when any present exit proposal fires. Ports are signal, stop, take_profit and hold."""

    name = "k2_exit_or"
    version = "1"
    slot = Slot.EXIT
    requires_fields = ()
    warmup = 0
    min_children = 1
    input_ports = frozenset({"signal", "stop", "take_profit", "hold"})
    param_axes = MappingProxyType({})

    def evaluate(self, view, params, inputs):
        masks = [np.asarray(inputs[key], dtype=bool) for key in sorted(self.input_ports)
                 if key in inputs]
        return np.logical_or.reduce(masks)


COMPOSITES = (ConditionCombiner, ExitOr)


def make_node(module, params, children=()):
    """Validate declared ports, then build a tree node. `module` is a RegisteredModule."""
    validate_ports(module.implementation, params, [port for port, _ in children])
    return ModuleNode(module, dict(params), tuple(children))


def validate_tree(node) -> None:
    """Recursively check every edge against the module's declared ports."""
    validate_ports(node.module.implementation, node.params, [port for port, _ in node.children])
    for _, child in node.children:
        validate_tree(child)


def build_registry(extra=()):
    registry = ModuleRegistry()
    handles = {}
    for cls in (*INDICATORS, *ATOMS, *COMPOSITES, *extra):
        module = cls() if isinstance(cls, type) else cls
        handles[module.name] = registry.register(module)
    return registry, handles
