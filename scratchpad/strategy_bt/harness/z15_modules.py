"""Frozen r3 candidate catalog using the existing K2 calculations."""
from dataclasses import replace
from functools import lru_cache
from itertools import product
from math import gcd

from k2_compose import build_registry, make_node
from k2_indicators import INDICATORS
from rm0_contract import ParamAxis
from rm3_registry import Space

FINE = {"lookback": ParamAxis(10, 30, 1, int),
        "threshold": ParamAxis(-1.5, 1.5, .05, float),
        "top_k": ParamAxis(1, 3, 1, int)}
BROAD = {"threshold": ParamAxis(-2., 2., .05, float), "top_k": ParamAxis(1, 10, 1, int)}
FIELDS = {"coin": {"close", "high", "low", "funding"}, "us": {"close"}}
WINDOWS = {"k2_momentum": {"lookback": 20}, "k2_ma_cross": {"fast": 8, "gap": 20},
           "k2_funding_level": {}, "k2_funding_change": {"window": 9}}
REFINED = {"k2_momentum": ("lookback", 1), "k2_entry_threshold": ("threshold", .05)}


def catalog(market):
    indicators = [cls.name for cls in INDICATORS if set(cls.requires_fields) <= FIELDS[market]]
    stops = ("none", "fixed", "atr") if market == "coin" else ("none", "fixed")
    return tuple((score, sign, signal, stop, take, hold, mode)
                 for score, sign, signal, stop, take, hold, mode in product(
                     indicators, (-1, 1), (False, True), stops, (False, True),
                     (False, True), (0, 1))
                 if signal or take or hold or stop != "none")


def permute(index, size):
    # Stable permutation spreads a truncated prefix across every declared axis.
    stride = max(1, size * 61 // 100)
    while gcd(stride, size) != 1:
        stride += 1
    return (index * stride + size // 3) % size


class Plan:
    def __init__(self, market, precision_cells, expansion_cells, arms):
        self.precision = Space(FINE)
        self.broad = Space(BROAD)
        self.combos = catalog(market)
        self.fine_cells, self.broad_cells = precision_cells, expansion_cells
        self.arms = len(arms)
        if (type(precision_cells) is not int or type(expansion_cells) is not int
                or not 0 <= precision_cells <= self.precision.total * 4 * self.arms
                or not 1 <= expansion_cells <= self.broad.total * len(self.combos) * self.arms
                or market == "us" and precision_cells):
            raise ValueError("invalid r3 cell allocation")

    def cell(self, ordinal, modules):
        # Allocate complete scenario blocks, including at most one partial block per family.
        # Interleave individual cells via cumulative counts, then decode each family locally.
        before = ordinal * self.fine_cells // (self.fine_cells + self.broad_cells)
        after = (ordinal + 1) * self.fine_cells // (self.fine_cells + self.broad_cells)
        if after > before:
            point, arm = divmod(before, self.arms)
            axis, module = divmod(point, len(modules))
            params = self.precision.params_at(permute(axis, self.precision.total))
            return dict(params, modules=list(modules[module])), arm
        point, arm = divmod(ordinal - before, self.arms)
        axis, combo = divmod(point, len(self.combos))
        params = self.broad.params_at(permute((axis + combo) % self.broad.total, self.broad.total))
        return dict(params, combination=list(self.combos[permute(combo, len(self.combos))])), arm

    def declaration(self):
        return dict(precise=self.precision.declaration(), expanded=self.broad.declaration(),
                    combinations=self.combos, precision_cells=self.fine_cells,
                    expansion_cells=self.broad_cells)


def refined_handles():
    _, handles = build_registry()
    for name, (key, step) in REFINED.items():
        module = handles[name]
        axes = dict(module.param_axes)
        axes[key] = replace(axes[key], step=step)
        handles[name] = replace(module, param_axes=axes)
    return handles


def tree_factory(market):
    handles = refined_handles()
    supported = frozenset(catalog(market))

    def node(name, params, **children):
        return make_node(handles[name], params, tuple(sorted(children.items())))

    def tree(cell):
        return build(cell.get("lookback"), cell["threshold"], cell.get("top_k", 3),
                     tuple(cell.get("modules", ())), tuple(cell.get("combination", ())))

    @lru_cache(maxsize=32)
    def build(lookback, threshold, top_k, modules, combo):
        if combo:
            if combo not in supported:
                raise ValueError("unsupported K2 combination")
            name, sign, signal, stop, take, hold, mode = combo
            score = node(name, dict(WINDOWS.get(name, {"window": 20}), sign=sign))
            exits = {}
            if signal:
                exits["signal"] = node("k2_exit_threshold", {"threshold": 0.}, score=score)
            if stop == "fixed":
                exits["stop"] = node("k2_stop_fixed", {"pct": .06})
            elif stop == "atr":
                exits["stop"] = atr_stop()
            if take:
                exits["take_profit"] = node("k2_take_profit_fixed", {"pct": .12})
            if hold:
                exits["hold"] = node("k2_holding_period", {"max_bars": 10})
            edges = {"exit": node("k2_exit_or", {}, **exits)}
        else:
            score = node("k2_momentum", {"lookback": lookback, "sign": 1})
            if "funding" in modules:
                score = node("k2_condition_combiner", {"mode": 0}, c0=score,
                             c1=node("k2_funding_level", {"sign": -1}))
            if "ma_ratio" in modules:
                score = node("k2_condition_combiner", {"mode": 0}, c0=score,
                             c1=node("k2_ma_ratio", {"window": 50, "sign": 1}))
            edges = {"exit": atr_stop()} if "atr_stop" in modules else {}
            mode = int("inverse_vol" in modules)
        if mode:
            edges["vol"] = node("k2_volatility", {"window": 20, "sign": 1})
        entry = node("k2_entry_threshold", {"threshold": threshold}, score=score)
        return node("k2_sizing_topk", {"k": top_k, "mode": mode},
                    score=score, entry=entry, **edges)

    def atr_stop():
        return node("k2_stop_atr", {"mult": 2.},
                    atr=node("k2_atr_pct", {"window": 15, "sign": 1}))

    return tree
