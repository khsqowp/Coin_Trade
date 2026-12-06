"""Run the IR1 diagnostics without opening any comparator outputs."""
import hashlib
import json
import os

import numpy as np

from ir1_data import DAYS, FIELDS, data_path, require_trading_data_dir, write_new
from ir1_model import account, features, residualize, targets

COMPONENTS = ["overnight", "intraday", "funding_midnight", "funding_intraday",
              "rebalance_fee", "exit_fee", "terminal_adjustment"]


def stats(returns):
    value = np.prod(1 + returns, axis=0) - 1
    std = np.std(returns, axis=0)
    mean = np.mean(returns, axis=0)
    sharpe = np.divide(mean, std, out=np.zeros_like(mean), where=std > 0) * np.sqrt(365.)
    return value, sharpe


def measure(nav):
    ret = nav[1:] / nav[:-1] - 1
    value, sharpe = stats(ret)
    return {"net": float(value), "sharpe": float(sharpe),
            "mdd": float(np.max(1 - nav / np.maximum.accumulate(nav)))}


def run_one(panel, scores, beta, eligible, *, phase=0, **options):
    sched = np.arange(phase, len(DAYS) - 1, 2)
    orders = np.full((1, *scores.shape), np.nan)
    weights = targets(scores[sched], beta[sched], eligible[sched],
                      all_names=options.pop("all_names", False),
                      round_up=options.pop("round_up", False))
    orders[0, sched] = weights
    nav, audit = account(panel, orders, details=True, **options)
    return nav[:, 0], audit[:, 0], int(np.isfinite(weights).any(axis=1).sum())


def null(panel, score, beta, eligible, observed, rng, *, random=False):
    n = 200 if random else 1000
    sched = np.arange(0, len(DAYS) - 1, 2)
    offsets = rng.choice(np.arange(1, len(DAYS)), n, replace=False)
    exceed = np.zeros(2, dtype=int)
    for start in range(0, n, 40):
        shift = offsets[start:start + 40]
        if random:
            sample = np.where(np.isfinite(score[sched]), rng.random((len(shift), len(sched), score.shape[1])), np.nan)
        else:
            sample = score[(sched[None, :] - shift[:, None]) % len(DAYS)]
        orders = np.full((len(shift), *score.shape), np.nan)
        orders[:, sched] = targets(sample, beta[sched], eligible[sched])
        nav, _ = account(panel, orders)
        result = stats(nav[1:] / nav[:-1] - 1)
        exceed += np.sum(np.asarray(result) >= np.asarray(observed)[:, None], axis=1)
    return dict(n=n, p_net=(int(exceed[0]) + 1) / (n + 1),
                p_sharpe=(int(exceed[1]) + 1) / (n + 1))


def baseline(panel, eligible, btc):
    orders = np.full((1, *eligible.shape), np.nan)
    for d in range(0, len(DAYS) - 1, 2):
        if eligible[d].sum() >= 6:
            orders[0, d] = eligible[d] / eligible[d].sum()
    nav, _ = account(panel, orders)
    price = panel["close"][:, btc]
    btc_ret = (price[-1] / panel["open"][0, btc]) * (1 - .0006)**2 - 1
    return {"cash": 0., "btc_um_proxy": float(btc_ret), "alt_equal_weight": measure(nav[:, 0])}


def diagnostics(panel, btc, signal, splits):
    feature_variants = {
        "base": {}, "liquidity7": {"liquidity": 7}, "liquidity21": {"liquidity": 21},
        "prior_beta": {"prior_beta": True}, "beta27": {"beta_days": 27},
        "strict_days": {"strict_open": True},
    }
    if signal == "funding":
        feature_variants.update(event_mean={"funding_mean": "event"},
                                funding_zero_fill={"funding_mean": "zero"})
    else:
        feature_variants["close_peak"] = {"peak": "close"}
    variants = {}
    for name, opts in feature_variants.items():
        raw, controls, beta, eligible = features(panel, btc, signal, **opts)
        score = residualize(raw, controls, beta, eligible)
        nav, audit, orders = run_one(panel, score, beta, eligible,
                                     strict_open=opts.get("strict_open", False))
        variants[name] = summarize(nav, audit, orders)
    raw, controls, beta, eligible = features(panel, btc, signal)
    score = residualize(raw, controls, beta, eligible)
    play = {"cost2x": {"fee": .0012}, "no_cost": {"fee": 0.},
            "delay1": {"delay": 1}, "funding_open": {"funding": "open"},
            "funding_close": {"funding": "close"}, "no_funding": {"funding": "none"},
            "adverse_exit": {"settlement": "adverse"}, "phase1": {"phase": 1},
            "full_projection": {"all_names": True}, "ceil_third": {"round_up": True},
            "unadjusted_signal": {}, "daily_gross_refresh": {"fixed_weight": True}}
    for name, opts in play.items():
        nav, audit, orders = run_one(panel, raw if name == "unadjusted_signal" else score,
                                     beta, eligible, **opts)
        variants[name] = summarize(nav, audit, orders)
    without_exit = dict(panel, delist=np.zeros_like(panel["delist"]))
    variants["carry_terminal_mark"] = summarize(*run_one(without_exit, score, beta, eligible))
    halves = {}
    for i, subset in enumerate(splits):
        mask = np.zeros(score.shape[1], dtype=bool)
        mask[subset] = True
        partial = eligible & mask
        adjusted = residualize(raw, controls, beta, partial)
        halves[str(i + 1)] = summarize(*run_one(panel, adjusted, beta, partial))
    nav, audit, _ = run_one(panel, score, beta, eligible)
    variants["base"]["circular"] = null(panel, score, beta, eligible, stats(nav[1:] / nav[:-1] - 1),
                                       np.random.default_rng(20261206))
    variants["base"]["random"] = null(panel, score, beta, eligible, stats(nav[1:] / nav[:-1] - 1),
                                     np.random.default_rng(20261206), random=True)
    return {"variants": variants, "symbol_halves": halves}, nav, audit


def summarize(nav, audit, orders):
    result = measure(nav)
    ret = nav[1:] / nav[:-1] - 1
    result["component_sum_pct_initial"] = dict(zip(COMPONENTS, (100 * audit.sum(axis=0)).tolist()))
    result["accounting_max_error"] = float(np.max(np.abs(np.diff(nav) - audit.sum(axis=1))))
    result["orders"] = orders
    result["segments"] = {}
    masks = {"early": DAYS.year <= 2021, "late": DAYS.year >= 2022, "ex2021": DAYS.year != 2021}
    masks.update({str(y): DAYS.year == y for y in sorted(set(DAYS.year))})
    for key, mask in masks.items():
        result["segments"][key] = measure(np.r_[1., np.cumprod(1 + ret[mask])])
    return result


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = data_path("ir1_panel_full_20261206.npz")
    with np.load(path, allow_pickle=False) as f:
        if list(f["days"]) != list(DAYS.strftime("%Y-%m-%d")) or list(f["fields"]) != FIELDS:
            raise ValueError("unexpected panel axes")
        symbols = f["symbols"].tolist()
        p = dict(zip(FIELDS, np.moveaxis(f["values"], 1, 0)))
    p["delist"] = np.nan_to_num(p["delist"])
    btc = symbols.index("BTCUSDT")
    active = np.flatnonzero(np.isfinite(p["close"]).any(axis=0) & (np.arange(len(symbols)) != btc))
    splits = np.array_split(np.random.default_rng(20261206).permutation(active), 2)
    output = {"cells_counted_in_denominator": 0, "audited_cells": 2,
              "date_start": str(DAYS[0].date()), "date_end": str(DAYS[-1].date()),
              "panel_sha256": hashlib.file_digest(path.open("rb"), "sha256").hexdigest(),
              "symbols": symbols, "symbol_halves": [[symbols[i] for i in x] for x in splits],
              "terminal": {symbols[s]: str(DAYS[d].date()) for d, s in zip(*np.where(p["delist"]))},
              "funding_events": int(np.nansum(p["events"])), "off_eight_hour": int(np.nansum(p["off8"])),
              "missing_exact_funding_price": int(np.nansum(p["missing_price"])),
              "premium_2350_observations": int(np.isfinite(p["premium"]).sum()),
              "baseline": baseline(p, features(p, btc, "funding")[3], btc), "cells": {}}
    for signal in ("funding", "drawdown"):
        result, nav, audit = diagnostics(p, btc, signal, splits)
        print(signal, result["variants"]["base"]["net"], flush=True)
        output["cells"][signal] = result
        header = ",".join(["date", "nav", "return", *COMPONENTS])
        lines = [header]
        for i, day in enumerate(DAYS.strftime("%Y-%m-%d")):
            row = [nav[i + 1], nav[i + 1] / nav[i] - 1, *audit[i]]
            lines.append(",".join([day, *(format(x, ".16g") for x in row)]))
        write_new(f"ir1_{signal}_nav_20261206.csv", lambda f: f.write(("\n".join(lines) + "\n").encode()))
    write_new("ir1_results_20261206.json", lambda f: f.write(
        (json.dumps(output, indent=2, allow_nan=False) + "\n").encode()))


if __name__ == "__main__":
    main()
