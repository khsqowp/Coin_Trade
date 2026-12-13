"""Z8 grid and K3 evaluator for r17 coin execution axes (rebalance, PIT liquidity, caps)."""
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from ba5_common import digest, encode
from k2_common import Declared
from k2_compose import build_registry, make_node
from k3_exec import Views
from k3_hash import source_hash
from rm0_contract import ParamAxis, Slot
from rm1b_nav import _naive_daily
from z8_k3_worker import ARMS, SAMPLES, Grid as BaseGrid, Run, ViewCache, k3
from z21_cashweight import CashWeight, exposure as btc_exposure
from z21_worker import FAMILIES as BTC_FAMILIES
from z22_breadth import Breadth, BreadthWeight
from z22_worker import FAMILIES as BREADTH_FAMILIES
from z24_tree import tree_factory
from z30_design import (
    ANCHORS, FIXED_REPRESENTATIVES, LIQ_QUANTILES, MAX_POSITIONS, MAX_WEIGHTS,
    PERIODS, RUN, coordinate, is_valid_point,
)
from z30_exec import execute, load_liquidity, pit_liquidity_masks, rebalance_mask

MAX_SETTINGS = 180_000


class ExecutionPolicy(Declared):
    """RM0 sizing wrapper encoding r17 rebalancing, PIT liquidity cut, and position/weight caps."""

    name = "z30_exec_policy"
    version = "1"
    slot = Slot.SIZING
    requires_fields = ()
    warmup = 0
    param_axes = {
        "period": ParamAxis(1, 7, 1, int),
        "offset": ParamAxis(0, 6, 1, int),
        "liq_q": ParamAxis(0, 75, 5, int),
        "max_pos": ParamAxis(1, 10, 1, int),
        "max_w": ParamAxis(10, 100, 5, int),
    }
    input_ports = required_ports = frozenset({"base"})

    def evaluate(self, view, params, inputs):
        raise RuntimeError("z30_exec_policy requires the r17 execution adapter")


class Plan:
    def __init__(self, points):
        if not isinstance(points, (list, tuple)) or not 1 <= len(points) <= MAX_SETTINGS:
            raise ValueError("invalid r17 settings count")
        self.name = RUN
        self.points = tuple(tuple(point) for point in points)
        seen = set()
        for point in self.points:
            if not is_valid_point(point):
                raise ValueError(f"r17 setting outside frozen grid: {point}")
            key = coordinate(point)
            if key in seen:
                raise ValueError("duplicate r17 economic coordinate")
            seen.add(key)

    def declaration(self):
        return dict(run_id=RUN, points=len(self.points), sha256=digest(encode(self.points)))


class Grid(BaseGrid):
    def __init__(self, points):
        super().__init__("coin", 1, group_size=14)
        self.plan = Plan(points)
        self.total = len(self.plan.points) * len(ARMS)
        self.groups = -(-self.total // self.group_size)
        self.representatives = frozenset(FIXED_REPRESENTATIVES)

    def groups_for(self, index, workers):
        for start in range(0, self.groups, 256):
            yield from range(start + index, min(start + 256, self.groups), workers)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside r17")
        index, arm = divmod(ordinal, len(ARMS))
        point = self.plan.points[index]
        anchor, period, offset, liq_q, max_pos, max_w = point
        source_id, lane, run_id, (n, tick320, _, combo), overlay = ANCHORS[anchor]
        sample, cost, delay = ARMS[arm]
        return dict(
            anchor=anchor,
            anchor_id=source_id,
            anchor_source=lane,
            anchor_run=run_id,
            lookback=n,
            threshold=tick320 / 320,
            top_k=max_pos,
            **{"combination" if len(combo) >= 7 else "modules": combo},
            overlay=overlay,
            z30_exec=(period, offset, liq_q, max_pos, max_w),
            sample=sample,
            cost=cost,
            delay=delay,
            representative=point in self.representatives,
        )


class Evaluator(k3.Evaluator):
    def __init__(self, inputs, liquidity_bytes, liquidity_sha):
        panels, benches, labels, primary = inputs
        super().__init__("coin", panels, benches, labels, primary, self.tree_for, k3.FEES["coin"])
        full_panel, full_views = panels["full"]
        self.qvol_eff = load_liquidity(liquidity_bytes, liquidity_sha, full_panel)
        self.liq_masks = pit_liquidity_masks(self.qvol_eff, full_panel.eligible, LIQ_QUANTILES)
        self.schedules = {
            (p, o): rebalance_mask(full_panel.dates, p, o)
            for p in PERIODS for o in range(p)
        }
        # Pre-build cached (panel, Views) per (base_sample, liq_q) so K2 history slices are shared.
        self.filtered = {}
        for key in ("full", "symbol_0", "symbol_1"):
            base_panel, base_views = panels[key]
            raw_fields = {
                "signal_close": base_views.values["close"],
                **{k: v for k, v in base_views.values.items() if k != "close"},
            }
            for q in LIQ_QUANTILES:
                if q == 0:
                    base_views.cache = ViewCache(len(base_panel.dates))
                    self.filtered[(key, q)] = (base_panel, base_views)
                else:
                    sub_panel = replace(base_panel, eligible=base_panel.eligible & self.liq_masks[q])
                    sub_views = Views(sub_panel, raw_fields)
                    sub_views.cache = ViewCache(len(sub_panel.dates))
                    self.filtered[(key, q)] = (sub_panel, sub_views)

        self.btc_prices = full_views.values["close"][:, full_panel.symbols.index("BTCUSDT")]
        self.breadth = Breadth(
            full_panel.closes,
            full_panel.eligible & full_panel.tradable & ~full_panel.retire,
            full_panel.symbols,
        )
        self.bare_tree = tree_factory("coin")
        _, handles = build_registry((CashWeight, BreadthWeight, ExecutionPolicy))
        ov_axes = dict(
            family=ParamAxis(0, 5, 1, int),
            window=ParamAxis(0, 180, 1, int),
            tick=ParamAxis(-22.0, 80.0, 0.25, float),
            smooth=ParamAxis(0, 34, 1, int),
            steps=ParamAxis(0, 4, 1, int),
        )
        self.overlay_handles = {
            "btc": (BTC_FAMILIES, replace(handles[CashWeight.name], param_axes=ov_axes)),
            "breadth": (BREADTH_FAMILIES, replace(handles[BreadthWeight.name], param_axes=ov_axes)),
        }
        self.policy_handle = handles[ExecutionPolicy.name]
        self._overlay_exposure = lru_cache(maxsize=64)(self._compute_exposure)
        self._build_bare = lru_cache(maxsize=128)(self._make_bare_tree)
        self._build_identity = lru_cache(maxsize=128)(self._make_identity_tree)
        self.segments_bounds = {}
        for sample in SAMPLES:
            _, _, start, stop = self.segment({"sample": sample})
            panel_key = sample if sample.startswith("symbol_") else "full"
            self.segments_bounds[sample] = (panel_key, start, stop)

    def _compute_exposure(self, overlay):
        if overlay is None:
            return None
        source, family, window, tick_x2, smooth, steps = overlay
        point = (family, window, tick_x2 / 2.0, smooth, steps)
        if source == "btc":
            return btc_exposure(self.btc_prices, point)
        if source == "breadth":
            return self.breadth.exposure(point)
        raise ValueError(f"unknown overlay source: {source}")

    def _make_bare_tree(self, lookback, threshold, top_k, combo):
        return self.bare_tree(dict(
            lookback=lookback,
            threshold=threshold,
            top_k=top_k,
            **{"combination" if len(combo) >= 7 else "modules": combo},
        ))

    def _make_identity_tree(self, lookback, threshold, top_k, combo, overlay, exec_spec):
        node = self._build_bare(lookback, threshold, top_k, combo)
        if overlay is not None:
            source, family, window, tick_x2, smooth, steps = overlay
            families, handle = self.overlay_handles[source]
            node = make_node(
                handle,
                dict(family=families.index(family), window=window, tick=tick_x2 / 2.0,
                     smooth=smooth, steps=steps),
                (("base", node),),
            )
        period, offset, liq_q, max_pos, max_w = exec_spec
        return make_node(
            self.policy_handle,
            dict(period=period, offset=offset, liq_q=liq_q, max_pos=max_pos, max_w=max_w),
            (("base", node),),
        )

    def tree_for(self, cell):
        combo = tuple(cell.get("combination") or cell.get("modules", ()))
        overlay = tuple(cell["overlay"]) if cell.get("overlay") is not None else None
        return self._build_identity(
            cell["lookback"], cell["threshold"], cell["top_k"], combo,
            overlay, tuple(cell["z30_exec"]),
        )

    def run(self, cell):
        period, offset, liq_q, max_pos, max_w = tuple(cell["z30_exec"])
        panel_key, start, end = self.segments_bounds[cell["sample"]]
        panel, views = self.filtered[(panel_key, liq_q)]
        combo = tuple(cell.get("combination") or cell.get("modules", ()))
        bare = self._build_bare(cell["lookback"], cell["threshold"], max_pos, combo)
        overlay = tuple(cell["overlay"]) if cell.get("overlay") is not None else None
        exp = self._overlay_exposure(overlay)
        sched = self.schedules[(period, offset)]
        result, tape = execute(
            bare, panel, views, self.fees,
            delay=cell["delay"], cost=cell["cost"],
            start=start, stop=end,
            exposure=exp, rebalance=sched, max_weight=max_w / 100.0,
        )
        nav = pd.Series(
            result.nav[0, start:end + 1].copy(),
            index=_naive_daily(panel.dates[start:end + 1]),
        )
        if end == len(panel.dates) - 1:
            nav.iloc[-2] = nav.iloc[-1]
            nav = nav.iloc[:-1]
        return nav, tape, result

    def __call__(self, cell):
        nav, tape, result = self.run(cell)
        score = self.score(nav, result)
        score["rebalance_decisions"] = len(tape)
        score["mean_target_exposure"] = (
            float(np.mean([float(w.sum()) for w in tape.values()])) if tape else 0.0
        )
        if cell["representative"] and cell["sample"] == "full" and cell["cost"] == cell["delay"] == 1:
            pair = pd.concat([nav, self.benchmarks["BTC"]], axis=1).dropna().pct_change().iloc[1:]
            score["paired_btc_daily"] = ((1 + pair.iloc[:, 0]) / (1 + pair.iloc[:, 1]) - 1).tolist()
        return score


def load_run(grid, budget, *, inputs, liquidity_bytes, liquidity_sha):
    evaluator = Evaluator(inputs, liquidity_bytes, liquidity_sha)
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        base_fp = k3.fingerprint(panel, views, evaluator.benchmarks, start, stop)
        fingerprints[sample] = digest(encode([base_fp, liquidity_sha]))
    versions = k3.versions_for("coin")
    paths = (Path(__file__), Path(__file__).with_name("z30_exec.py"))
    version = digest(encode([source_hash(path, k3.ROOT) for path in paths]))
    versions = replace(versions, validation=replace(versions.validation, name="z30/r17", version=version))
    return Run(grid, evaluator, versions, fingerprints, budget)
