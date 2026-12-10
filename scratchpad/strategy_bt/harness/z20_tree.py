"""Reuse r3 K2 calculations with .0125 threshold coordinates enabled."""
from dataclasses import replace
from functools import lru_cache

from k2_compose import make_node
from z15_modules import WINDOWS, catalog, refined_handles
from z20_plan import valid_family


def tree_factory(market):
    handles = refined_handles()
    name = "k2_entry_threshold"
    handle = handles[name]
    axis = replace(handle.param_axes["threshold"], step=.0125)
    handles[name] = replace(handle, param_axes={**handle.param_axes, "threshold": axis})
    supported = frozenset(catalog(market))

    def node(name, params, **children):
        return make_node(handles[name], params, tuple(sorted(children.items())))

    def tree(cell):
        return build(cell.get("lookback"), cell["threshold"], cell.get("top_k", 3),
                     tuple(cell.get("modules", ())), tuple(cell.get("combination", ())))

    @lru_cache(maxsize=32)
    def build(lookback, threshold, top_k, modules, combo):
        if combo:
            if not valid_family(combo, supported):
                raise ValueError("unsupported K2 combination")
            name, sign, signal, stop, take, hold, mode = combo[:7]
            axis, value = combo[7:] if len(combo) == 9 else (None, None)
            score = node(name, dict(WINDOWS.get(name, {"window": 20}), sign=sign))
            if name == "k2_momentum" and lookback:
                score = node(name, dict(lookback=lookback, sign=sign))
            exits = {}
            if signal:
                exits["signal"] = node("k2_exit_threshold", {"threshold": 0.}, score=score)
            if stop == "fixed":
                exits["stop"] = node("k2_stop_fixed", {"pct": .06})
            elif stop == "atr" or axis == "atr":
                exits["stop"] = atr_stop(float(value) if axis == "atr" else 2.)
            if take:
                exits["take_profit"] = node("k2_take_profit_fixed", {"pct": .12})
            if hold or axis == "hold":
                exits["hold"] = node("k2_holding_period", {"max_bars": value if axis == "hold" else 10})
            edges = {"exit": node("k2_exit_or", {}, **exits)} if exits else {}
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

    def atr_stop(mult=2.):
        return node("k2_stop_atr", {"mult": mult},
                    atr=node("k2_atr_pct", {"window": 15, "sign": 1}))

    return tree
