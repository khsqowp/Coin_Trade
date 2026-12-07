"""X1: fixed-rule early-period (DATA1 2019-12-31..2020-10-31) check of the K3 representative and funding-2d.

Fixed rules only: no grid, no tuning. Every evaluation below is a documented check, so
cells_counted_in_denominator is 0. Frozen modules are imported and not modified.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent / "orderblock_loop")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ba2_eval as E  # frozen BA2 simulators
import CR2_factors
import ir1_model
import k3_pilot
import x1_panel as X
from h10_delisted_panel import simulate_weights_dynamic
from k1_kernel import AccountingKernel
from k3_evaluate import Evaluator, relative_by_regime, years
from k3_exec import Views
from research_paths import create_exclusive_data_file, require_trading_data_dir
from rm1_benchmark import _btc_paths, _metrics, _relative, validate_nav
from rm1_rescore import load_nav
from rm2_null import bootstrap_mean_null

OUTPUT = "x1_early_20261207.json"
K3_JSON = "k3_pilot_20261207.json"
IR1_NAV = "ir1_funding_nav_20261206.csv"
FEE = X.FEE
# (cost multiplier, K3 delay in bars: 1 = next open, 2 = one extra bar)
SCENARIOS = {"base": (1, 1), "cost2x": (2, 1), "delay_1bar": (1, 2)}
K3_PARAMS = {"lookback": 40, "threshold": -0.5}  # frozen representative in k3_pilot_20261207.json
NULL_PATHS, NULL_SEED = 10_000, 20261207


def paired_excess(nav, bench):
    """Daily log excess return on matched dates, as used by the stationary-bootstrap null."""
    data = pd.concat([nav.rename("s"), bench.rename("b")], axis=1).dropna()
    returns = data.pct_change().iloc[1:]
    return np.log1p(returns.s) - np.log1p(returns.b)


def score(nav, bench, labels):
    """Same statistics as k3_evaluate.Evaluator.score, for NAVs that are not K3 episodes."""
    validate_nav(nav, "coin")
    out = {}
    for name, b in bench.items():
        data = pd.concat([nav.rename("strategy"), b.rename("benchmark")], axis=1).dropna()
        paired = data.pct_change().iloc[1:]
        out[name] = {"relative": _relative(paired, 365),
                     "regime": relative_by_regime(paired, labels, 365),
                     "years": years(paired),
                     "dates": [str(data.index[0].date()), str(data.index[-1].date())]}
    return {"metrics": _metrics(nav.pct_change().iloc[1:], 365), "benchmarks": out}


def as_series(values, dates, start):
    """NAV over the evaluation window with the frozen K3 liquidation convention (last row is the liquidation)."""
    s = pd.Series(np.asarray(values, dtype=float)[start:len(dates)], index=dates[start:].tz_localize(None))
    s.iloc[-2] = s.iloc[-1]
    return s.iloc[:-1]


def cr3_scenario(dp, scores, beta, available, start, cost, lag):
    avail = available.copy()
    avail[:start] = False
    days = np.arange(start, len(scores) - 2, 2)
    targets = CR2_factors.portfolio(scores[days], beta[days], avail[days], "neutral")
    path, turn, _, exits = simulate_weights_dynamic(dp, days, targets, FEE * cost, lag, False)
    nav = np.zeros(len(dp.panel.opens))
    nav[:len(path.nav)] = path.nav
    return nav, {"rebalances": int(np.count_nonzero(np.abs(targets).sum(axis=1) > 0)),
                 "trades": len(path.trades), "failed": bool(path.failed),
                 "forced_exits": len(exits), "annual_turnover": float(turn)}


def ir1_scenario(p, raw_score, beta, eligible, start, cost, delay):
    elig = eligible.copy()
    elig[:start] = False
    sched = np.arange(0, len(p["close"]) - 1, 2)
    orders = np.full((1, *raw_score.shape), np.nan)
    orders[0, sched] = ir1_model.targets(raw_score[sched], beta[sched], elig[sched])
    nav, _ = ir1_model.account(p, orders, fee=FEE * cost, delay=delay - 1, funding="minute", details=True)
    return nav[1:, 0], {"rebalances": int(np.isfinite(orders[0]).any(axis=1).sum())}


def exact_circular(ev, cell):
    """Frozen K3 circular null over every nonzero offset (the 1,000-offset draw needs more than 1,000 days)."""
    nav, tape, _ = ev.run(cell)
    panel, _, _, end = ev.segment(cell)
    first, last = min(tape), max(tape)
    targets = np.stack([tape[d] for d in range(first, last + 1)])
    shifts = np.arange(1, len(targets))
    common = nav.index.intersection(ev.benchmarks[ev.primary].index)
    left = int(np.flatnonzero(panel.dates.strftime("%Y-%m-%d") == str(common[0].date()))[0])
    observed = float(np.log(nav.loc[common[-1]] / nav.loc[common[0]]))
    selector = np.arange(len(targets))[:, None]
    kernel = AccountingKernel(panel, ev.fees)
    outcomes = []
    for offset in range(0, len(shifts), 40):
        shifted = targets[(selector - shifts[offset:offset + 40]) % len(targets)]
        orders = {day + 1: list(enumerate(shifted[i] * panel.eligible[day]))
                  for i, day in enumerate(range(first, last + 1))}
        comparison = kernel._execute(orders, shifted.shape[1], ev.fees).nav
        outcomes.extend(np.log(comparison[:, end] / comparison[:, left]))
    valid = np.asarray(outcomes)
    return {"offsets": len(valid), "observed_log_return": observed,
            "p_return": float((1 + (valid >= observed).sum()) / (1 + len(valid))),
            "null_p95_log_return": float(np.quantile(valid, .95))}


def main_period_years(root):
    """Main-TRAIN per-year log excess vs BTC spot: K3 from its JSON, IR1 funding NAV from its CSV."""
    k3 = json.loads((root / K3_JSON).read_text())["markets"]["coin"]["candidate"]["base"]["year_metrics"]
    btc = _btc_paths(load_nav("hx_nav/coin_btc_spot.csv", "coin"))["BTC"]
    frame = pd.read_csv(root / IR1_NAV, parse_dates=["date"]).set_index("date")
    ir1 = pd.Series(frame["nav"].to_numpy(), index=frame.index.normalize())
    ir1_years = years(pd.concat([ir1.rename("strategy"), btc.rename("benchmark")], axis=1).dropna()
                      .pct_change().iloc[1:])
    return {"K3_base_excess_by_year_vs_BTC": k3["BTC"]["excess_by_year"],
            "IR1_funding_excess_by_year_vs_BTC": ir1_years["excess_by_year"]}


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    src = X.load_source()
    dates = src.dates
    start = int(np.flatnonzero(dates == pd.Timestamp(X.EVAL_START, tz="UTC"))[0])
    panel, fields = X.k3_objects(src)
    gross = X.btc_gross(src)
    labels = X.regime_labels(gross)

    alt = X.alt_panel(src, panel, src.eligible)
    alt_nav = E.simulate_coin_static_ew(alt, start)["nav"]
    bench = X.benchmarks(gross, alt_nav, dates)
    ev = Evaluator("coin", {"full": (panel, Views(panel, fields))}, bench, labels, "BTC",
                   k3_pilot.tree_factory("coin"), (FEE, FEE), start=start)

    results, navs, checks = {}, {}, {}
    for name, (cost, delay) in SCENARIOS.items():
        nav, _, res = ev.run({**K3_PARAMS, "cost": cost, "delay": delay})
        navs[("K3", name)] = nav
        results[("K3", name)] = ev.score(nav, res)
        if name == "base":
            mine = score(nav, bench, labels)["benchmarks"]["BTC"]["relative"]["excess_cagr"]
            checks["K3_base_mirror_minus_frozen_excess_cagr"] = mine - results[("K3", name)]["benchmarks"]["BTC"]["excess_cagr"]

    cr = X.cr3_objects(src, panel)
    blank = pd.DataFrame(np.full(src.closes[:-1].shape, np.nan), columns=src.symbols)
    factor_scores, beta, available = CR2_factors.factors(cr.panel, blank, blank, blank, members=True)
    cr3_info = {}
    for name, (cost, delay) in SCENARIOS.items():
        raw, info = cr3_scenario(cr, factor_scores["funding"], beta, available, start, cost, delay)
        navs[("CR3", name)] = as_series(raw, dates, start)
        cr3_info[name] = info
        results[("CR3", name)] = score(navs[("CR3", name)], bench, labels)

    p, btc = X.ir1_panel(src, panel)
    raw_score, controls, ir_beta, ir_elig = ir1_model.features(p, btc, "funding")
    ir_score = ir1_model.residualize(raw_score, controls, ir_beta, ir_elig)
    ir1_info = {}
    for name, (cost, delay) in SCENARIOS.items():
        raw, info = ir1_scenario(p, ir_score, ir_beta, ir_elig, start, cost, delay)
        navs[("IR1", name)] = as_series(raw, dates, start)
        ir1_info[name] = info
        results[("IR1", name)] = score(navs[("IR1", name)], bench, labels)

    nulls = {}
    for key in (("K3", "base"), ("CR3", "base"), ("IR1", "base")):
        tag = f"{key[0]}_{key[1]}"
        for bname in ("BTC", "ALT_EW"):
            nulls[f"{tag}_stationary_vs_{bname}"] = bootstrap_mean_null(
                paired_excess(navs[key], bench[bname]).to_numpy(), paths=NULL_PATHS, seed=NULL_SEED,
                method="stationary").__dict__
    nulls["K3_base_circular_vs_BTC"] = exact_circular(ev, {**K3_PARAMS, "cost": 1, "delay": 1})

    nav_k3 = navs[("K3", "base")]
    usable = {"eval_start": str(nav_k3.index[0].date()), "eval_last_nav": str(nav_k3.index[-1].date()),
              "regime_first_labeled": str(labels[labels != "warmup"].index[0].date()),
              "regime_warmup_rows": int((labels == "warmup").sum())}
    result = {
        "status": "EARLY_FIXED_RULE_CHECK_NOT_G", "cells_counted_in_denominator": 0,
        "fixed_evaluations": len(results), "usable_dates": usable,
        "panel": {"symbols": len(src.symbols), "rows": len(dates),
                  "tradable_cells": int(panel.tradable.sum()),
                  "settlement_slots_nan_filled": int(src.settlement_nan.sum()),
                  "settlement_slots_nan_on_tradable_symbol_days":
                      int((src.settlement_nan & panel.tradable[:, None, :]).sum())},
        "scenario_info": {"CR3": cr3_info, "IR1": ir1_info},
        "results": {f"{a}|{b}": v for (a, b), v in results.items()},
        "nulls": nulls, "checks": checks,
        "main_years": main_period_years(root),
        "data1_npz_sha256": src.quality["files"]["data1_daily_arrays.npz"]["sha256"],
    }
    raw = (json.dumps(result, indent=2, allow_nan=False,
                      default=lambda v: v.item() if hasattr(v, "item") else str(v)) + "\n").encode()
    with os.fdopen(create_exclusive_data_file(Path(OUTPUT)), "wb") as stream:
        stream.write(raw)
    print(OUTPUT, hashlib.sha256(raw).hexdigest(), flush=True)


if __name__ == "__main__":
    main()
