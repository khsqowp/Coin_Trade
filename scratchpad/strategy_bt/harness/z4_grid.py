"""Z1's trees with a finer declared entry-threshold lattice."""
from types import MappingProxyType

from k2_atoms import EntryThreshold
from k2_compose import make_node
from k3_pilot import MODULES, tree_factory
from rm0_contract import ModuleRegistry, ParamAxis


class FineEntry(EntryThreshold):
    name = "z4_entry_threshold"
    version = "1"
    param_axes = MappingProxyType({"threshold": ParamAxis(-1., 1., .01, float)})


def axes(market):
    return {"lookback": ParamAxis(10, 60, 5, int),
            "threshold": ParamAxis(-1., 1., .01 if market == "coin" else .1, float)}


def module_sets(market):
    first, second = sorted(MODULES[market])
    return (), (first,), (second,), (first, second)


def tree_builder(market):
    k3_tree = tree_factory(market)
    entry = ModuleRegistry().register(FineEntry())

    def tree(cell):
        original = k3_tree({**cell, "threshold": 0.})
        children = tuple(
            (port, make_node(entry, {"threshold": cell["threshold"]}, node.children)
             if port == "entry" else node)
            for port, node in original.children
        )
        return make_node(original.module, original.params, children)
    return tree
