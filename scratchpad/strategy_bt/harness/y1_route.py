"""Y1 routed entry: `evaluate_cell_v2` for legacy plugin cells and K2 module-tree cells.

Both routes report NAV from K1's AccountingKernel.run. Plugin weights come from the frozen
BA2/BA4 plugins through ba1_panel.get_targets. A K2 tree needs a closed loop, so k3_exec.execute
produces the decision tape and the kernel replays it; the two NAVs must agree or the call raises.
Legacy engines stay frozen and are never used for the reported NAV. Anything the kernel path does
not cover raises NotImplementedError (see NOT_COVERED and y1_MIGRATION.md).
"""
from __future__ import annotations

from dataclasses import dataclass
from math import fsum, nextafter
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
for _path in (HERE, HERE.parent / "aws_sprint"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from ba2_registry import CellSpec  # noqa: E402
from k1_kernel import AccountingKernel  # noqa: E402
from k1_view import Panel  # noqa: E402
from rm0_contract import ModuleNode  # noqa: E402
from rm4_position import PositionTarget  # noqa: E402

TOLERANCE = 2e-12
LEGACY_MARKET = {"coin": "crypto", "us_etf": "us"}  # BA1 execution names
FEE = {"crypto": .0006, "us": .001}                  # BA1 base fee per side
ANNUAL = {"crypto": 365, "us": 252}
CORE = ("net", "sharpe", "mdd", "forced_delist_exits", "closed_episodes", "profit_factor",
        "returns", "fills", "nav")
# Legacy evidence keys the kernel path does not compute. Requesting one raises.
NOT_COVERED = ("benchmark", "excess", "benchmark_60_40", "annual_relative", "without_event_year",
               "time", "time_windows", "symbols", "symbol_split_valid", "concentration",
               "null", "null_min_p", "null_unique_shifts", "null_resolution_warning",
               "null_sharpe_exceed")


@dataclass(frozen=True)
class TreeCell:
    """A K2 module tree on the K1 panel in `Context`. Full-sample only."""

    tree: ModuleNode
    delay: int = 1
    cost: int = 1


@dataclass(frozen=True)
class Context:
    ba1: object = None        # prepared BA1 TRAIN panel for plugin cells
    k1_panel: object = None   # K1 Panel for tree cells
    views: object = None      # k3_exec.Views over k1_panel
    fees: tuple = (0., 0.)    # per-side base fee for tree cells
    evaluator: object = None  # optional k3_evaluate.Evaluator, adds its K3 evaluate fields


def _target(symbols, row):
    weights = {s: float(w) for s, w in zip(symbols, row, strict=True) if w}
    gross = fsum(map(abs, weights.values()))
    if 1 < gross <= 1 + 1e-14:
        weights = {s: w * (nextafter(1., 0.) / gross) for s, w in weights.items()}
    return PositionTarget(weights)


def _package(nav, result, start, lag, market, path):
    first = start + lag
    nav = np.asarray(nav[0], dtype=float)
    if not np.isfinite(nav).all():
        raise ArithmeticError("NAV failed; the legacy engine raises on this path")
    ret = nav[1:] / nav[:-1] - 1.
    daily = nav[first:] / nav[first - 1:-1] - 1.
    std = daily.std(ddof=1) if len(daily) > 1 else 0.
    sharpe = float(daily.mean() / std * np.sqrt(ANNUAL[market])) if std > 0 else 0.
    closed, gains, losses, forced = result.episodes.sum(axis=2)[:, 0]
    return dict(path=path, nav=nav, net=float(nav[-1] - 1.), sharpe=sharpe,
                mdd=float(np.max(1 - nav / np.maximum.accumulate(nav))),
                forced_delist_exits=int(forced), closed_episodes=int(closed),
                profit_factor=float(gains / losses) if losses else None,
                returns=ret[start + lag - 1:].tolist(), fills=int(result.fills.sum()),
                not_covered=NOT_COVERED)


def _route_plugin(spec, ctx):
    import ba1_panel
    from ba2_registry import get_plugin

    if not isinstance(spec, CellSpec):
        raise TypeError("plugin route takes a ba2_registry.CellSpec")
    if spec.market not in LEGACY_MARKET:
        raise NotImplementedError(f"no kernel route for market {spec.market!r}")
    if ctx.ba1 is None:
        raise ValueError("plugin cells need a prepared BA1 panel")
    market = LEGACY_MARKET[spec.market]
    base = ctx.ba1
    panel = base if spec.universe_mode == "with_delisted" else base.select(
        [s for s in base.symbols if s not in base.delisted])
    fee = FEE[market] * spec.cost_mult
    engine = ba1_panel.Execution(panel, market, fee, spec.lag, panel.symbols, spec.delist_haircut)
    days, weights = ba1_panel.get_targets(panel, get_plugin(spec.plugin), dict(spec.params),
                                          spec.min_qvol_usd, panel.symbols)
    kernel = AccountingKernel(Panel.from_ba1(engine), (fee, fee), spec.lag, 1)
    tape = {int(d): _target(panel.symbols, row) for d, row in zip(days, weights, strict=True)}
    result = kernel.run([tape])
    return _package(result.nav, result, int(days[0]), spec.lag, market, "k1_plugin")


def _route_tree(cell, ctx):
    from k3_exec import execute

    if not isinstance(cell, TreeCell):
        raise TypeError("tree route takes a TreeCell")
    if ctx.k1_panel is None or ctx.views is None:
        raise ValueError("tree cells need a K1 panel and views")
    if cell.delay not in (1, 2) or cell.cost not in (1, 2):
        raise ValueError("delay and cost must be 1 or 2")
    panel = ctx.k1_panel
    loop, tape = execute(cell.tree, panel, ctx.views, ctx.fees, delay=cell.delay, cost=cell.cost)
    targets = {day: _target(panel.symbols, row) for day, row in tape.items()}
    result = AccountingKernel(panel, ctx.fees, cell.delay, cell.cost).run([targets])
    gap = float(np.nanmax(np.abs(result.nav[0] - loop.nav[0]), initial=0.))
    if not (np.isnan(result.nav[0]) == np.isnan(loop.nav[0])).all() or gap > TOLERANCE:
        raise ArithmeticError(f"closed loop and kernel disagree by {gap:.3e}")
    market = "us" if panel.market == "us_equity" else "crypto"
    out = _package(result.nav, result, 0, cell.delay, market, "k1_tree")
    out["loop_max_nav_error"] = gap
    out["k3"] = None
    if ctx.evaluator is not None:
        import pandas as pd

        from rm1b_nav import _naive_daily

        series = pd.Series(result.nav[0], index=_naive_daily(panel.dates))
        out["k3"] = ctx.evaluator.score(series, result)
    return out


def evaluate_cell_v2(cell, context, *, features=CORE):
    """Route one cell to the K1 kernel. Unsupported legacy features raise, never differ silently."""
    missing = sorted(set(features) & set(NOT_COVERED))
    if missing:
        raise NotImplementedError(f"kernel path does not cover legacy features: {missing}")
    if isinstance(cell, CellSpec):
        return _route_plugin(cell, context)
    if isinstance(cell, TreeCell):
        return _route_tree(cell, context)
    raise NotImplementedError(f"no kernel route for {type(cell).__name__}; "
                              "ba3 threshold cells stay on the frozen ba3 engine")
