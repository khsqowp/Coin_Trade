"""Composite K2 trees as RM0 registry nodes with fixed port children.

`register_composite` adds a named, versioned node built from an existing composite class. No
existing file changes: the caller passes the new node to the registry it builds. Cell identity
uses k3_hash.cell_identity, which replaces each module hash with a transitive source hash, so an
edit to a shared helper such as k2_common.py changes every dependent cell ID.
"""
from __future__ import annotations

from k2_common import Declared, validate_ports
from k2_compose import build_registry, make_node
from rm0_contract import ModuleNode, ModuleRegistry



def register_composite(registry: ModuleRegistry, *, name: str, version: str, base: type,
                       children: tuple[tuple[str, ModuleNode], ...]):
    """Register `base` under a new name with fixed children. Ports are checked against `base`."""
    if not (isinstance(base, type) and issubclass(base, Declared)):
        raise TypeError("composite base must be a Declared class")
    if base.min_children > len(children):
        raise ValueError("composite has too few children")
    validate_ports(base(), {}, [port for port, _ in children])
    # Keep the base module so RM0 and k3_hash hash the real composite source file.
    cls = type(base.__name__, (base,), {"name": name, "version": version,
                                        "__module__": base.__module__})
    return registry.register(cls(), children=tuple(children))


def sample_tree(handles, k=2):
    """Momentum score gated by an entry threshold, sized top-k. Used by tests and parity."""
    score = make_node(handles["k2_momentum"], {"lookback": 5, "sign": 1})
    entry = make_node(handles["k2_entry_threshold"], {"threshold": .5}, (("score", score),))
    return make_node(handles["k2_sizing_topk"], {"k": k, "mode": 0},
                     (("score", score), ("entry", entry)))


def fresh_registry(extra=()):
    return build_registry(extra=extra)
