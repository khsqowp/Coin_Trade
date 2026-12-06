"""Single-cell K4 evaluation using the shared K3 PIT execution model."""
from datetime import date
from types import SimpleNamespace

import numpy as np
import pandas as pd

from CR2_factors import portfolio
from CR2_null import daily_ret
from K3_eval import (FEE, SEED, FIELDS, beats, bootstrap, btc_returns, decode, load_panel,
                     measure, null_p, retirement, signals as shared_signals, simulate, yearly)
from K4_access import CELLS, START


def signals(panel, retired, members=True):
    # Remove retired contracts before calculating cross-sectional ranks.
    scores, beta, eligible = shared_signals(panel, retired, members & ~retired)
    return scores[:1], beta, eligible


def targets(score, beta, eligible):
    return portfolio(score, beta, eligible, "neutral")


def benchmark_weights(eligible):
    equal = eligible / np.maximum(eligible.sum(axis=1, keepdims=True), 1)
    return equal[:, None, :]


def regime_evidence(panel, eligible, ret):
    btc = list(panel.symbols).index("BTCUSDT")
    close = pd.Series(panel.closes[:, btc])
    trend = close.pct_change(30, fill_method=None).shift()
    funding = pd.DataFrame(panel.funding).where(eligible).mean(axis=1).rolling(7).mean()
    cutoff = funding.expanding(min_periods=60).median().shift()
    funding_states = {"high": funding.gt(cutoff), "low": funding.le(cutoff)}
    trend_states = {"up": trend.gt(.10), "down": trend.lt(-.10), "flat": trend.abs().le(.10)}
    stats = {}
    for state, trend_mask in trend_states.items():
        for label, funding_mask in funding_states.items():
            sample = ret[(trend_mask & funding_mask.shift(fill_value=False)).to_numpy()[-len(ret):]]
            stats[f"{state}_{label}"] = {
                "days": len(sample), "mean_net_bp": float(sample.mean() * 1e4) if len(sample) else None,
                **(measure(sample) if len(sample) else {"net": None, "sharpe": None}),
            }

    def test(keys, predicate):
        if min(stats[k]["days"] for k in keys) < 30:
            return "insufficient"
        return "consistent" if predicate(*(stats[k]["mean_net_bp"] for k in keys)) else "miss"

    checks = {name: test((name,), lambda x: x > 0)
              for name in ("up_high", "up_low", "flat_high", "flat_low")}
    checks["down_low_near_zero"] = test(("down_low",), lambda x: abs(x) <= 5)
    for state in ("up", "flat"):
        checks[f"{state}_high_over_low"] = test((f"{state}_high", f"{state}_low"), lambda h, l: h > l)
    return {"states": stats, "predictions": checks,
            "unclassified_days": len(ret) - sum(state["days"] for state in stats.values()),
            "strength": "consistent" if all(x == "consistent" for x in checks.values()) else "weak"}


def nulls(panel, retired, days, score, beta, eligible, actual):
    rng = np.random.default_rng(SEED)
    first = panel.dates.get_loc(pd.Timestamp(START)) - 1
    width = len(score[0]) - first
    offsets = rng.permutation(np.arange(1, width))[:1000]
    fills = rng.choice(offsets, 1000 - len(offsets), replace=True)
    shifts = np.r_[offsets, fills]
    results = {}
    for kind, samples in (("shift", shifts), ("random", np.arange(200))):
        paths = []
        for batch in np.array_split(samples, (len(samples) + 31) // 32):
            scheduled = score[:, days, None, :]
            if kind == "shift":
                index = first + (days[:, None] - first - batch[None, :]) % width
                moved = score[:, index]
            else:
                moved = np.where(np.isfinite(scheduled),
                                 rng.random((*scheduled.shape[:2], len(batch), scheduled.shape[-1])), np.nan)
            w = targets(moved, beta[days, None], eligible[days, None])
            w = w.transpose(1, 2, 0, 3).reshape(len(days), -1, w.shape[-1])
            nav = simulate(panel, retired, days, w).nav
            paths.append(daily_ret(nav).reshape(len(nav), len(batch), len(CELLS)))
        paths = np.concatenate(paths, axis=1)
        distinct = len(offsets) if kind == "shift" else len(samples)
        results[kind] = [null_p(paths[:, :distinct, i], actual[i]) for i in range(len(CELLS))]
    return results | {"shift_paths": len(shifts), "distinct_shift_offsets": len(offsets)}


def evaluate(panel):
    retired = retirement(panel.qvol_eff)
    score, beta, eligible = signals(panel, retired)
    first = panel.dates.get_loc(pd.Timestamp(START)) - 1
    days = np.arange(first, len(panel.dates) - 1, 2)
    w = targets(score[:, days], beta[days], eligible[days]).transpose(1, 0, 2)
    scenarios = {"base": {}, "cost2x": {"fee": 2 * FEE}, "cost3x": {"fee": 3 * FEE},
                 "delay": {"lag": 2}, "short": {"extra": .002}, "retirement": {"haircut": .30}}
    runs = {k: simulate(panel, retired, days, w, **kwargs) for k, kwargs in scenarios.items()}
    no_carry = SimpleNamespace(**(vars(panel) | {
        "at_open": np.zeros_like(panel.at_open), "intraday": np.zeros_like(panel.intraday)}))
    runs["no_carry"] = simulate(no_carry, retired, days, w)
    ew = benchmark_weights(eligible[days])
    market = {k: simulate(panel, retired, days, ew, **scenarios[k])
              for k in ("base", "cost2x", "delay")}
    market_stats = {k: measure(daily_ret(run.nav[:, 0])) for k, run in market.items()}
    dates = panel.dates[first + 1:]
    btc = measure(btc_returns(panel, date(2024, 1, 1)))
    base = daily_ret(runs["base"].nav)
    random = nulls(panel, retired, days, score, beta, eligible, [measure(r) for r in base.T])
    symbols = np.asarray(panel.symbols)
    alt = np.flatnonzero(symbols != "BTCUSDT")
    halves = []
    for ix in np.array_split(np.random.default_rng(SEED).permutation(alt), 2):
        subset = np.isin(np.arange(len(symbols)), ix)
        s, b, a = signals(panel, retired, subset)
        view = targets(s[:, days], b[days], a[days]).transpose(1, 0, 2)
        benchmark = simulate(panel, retired, days, benchmark_weights(a[days]))
        counts = np.count_nonzero(abs(view).sum(axis=2), axis=0)
        halves.append((simulate(panel, retired, days, view), counts, benchmark))
    rows = {}
    zero = {"net": 0, "sharpe": 0}
    for i, cell in enumerate(CELLS):
        ret = base[:, i]
        perf = {k: measure(daily_ret(v.nav[:, i])) for k, v in runs.items()}
        year = yearly(ret, dates)
        split = [measure(r) for r in np.array_split(ret, 2)]
        half_stats = [measure(daily_ret(run.nav[:, i])) for run, _, _ in halves]
        time_market = [measure(r) for r in np.array_split(daily_ret(market["base"].nav[:, 0]), 2)]
        symbol_market = [measure(daily_ret(run.nav[:, 0])) for _, _, run in halves]
        boot = bootstrap(ret)
        post24 = measure(ret[dates.year >= 2024])
        gates = {k: beats(x, zero) and not bool(runs[k].bad[i]) for k, x in perf.items()}
        rebalance_count = [np.count_nonzero(abs(w[d, i]).sum(axis=1)) for d in
                           (days + 1 < first + 1 + (len(ret) + 1) // 2,
                            days + 1 >= first + 1 + (len(ret) + 1) // 2)]
        for k, benchmark in market.items():
            gates[f"market_{k}"] = not bool(benchmark.bad[0]) and beats(perf[k], market_stats[k])
        gates.update(btc_2024_onward=post24["net"] > btc["net"], years=year["pass"],
                     time=min(rebalance_count) >= 24 and all(beats(x, zero) for x in split),
                     symbols=all(beats(x, zero) and count[i] >= 24 and not run.bad[i]
                                 for x, (run, count, _) in zip(half_stats, halves, strict=True)),
                     time_market=not market["base"].bad[0] and all(
                         beats(x, b) for x, b in zip(split, time_market, strict=True)),
                     symbol_market=all(
                         not run.bad[0] and beats(x, b)
                         for x, b, (_, _, run) in zip(half_stats, symbol_market, halves, strict=True)),
                     shift=max(random["shift"][i].values()) <= .05,
                     random=max(random["random"][i].values()) <= .05, block=boot <= .05 / len(CELLS))
        rows[cell] = {"status": ("NOT_EVALUABLE" if any(v.unresolved[i] for v in runs.values())
                                 else "PASS" if all(gates.values()) else "FAIL"), "gates": gates,
                      "scenarios": perf, "years": year, "from_2024": post24, "time_halves": split,
                      "symbol_halves": half_stats, "block_p": boot,
                      "split_equal_weight": {"time": time_market, "symbol": symbol_market},
                      "regimes": regime_evidence(panel, eligible, ret),
                      "shift_p": random["shift"][i], "random_p": random["random"][i],
                      "attribution": {k: {"direction": float(v.direction[:, i].sum()),
                                          "carry": float(v.carry[:, i].sum()),
                                          "cost": float(v.fees[:, i].sum()),
                                          "forced_exits": int(v.exits[:, i].sum()),
                                          "unresolved": bool(v.unresolved[i])} for k, v in runs.items()},
                      "net_daily_returns": ret.tolist()}
    return {"status": "HOLDOUT_EVALUATED", "cells_counted_in_denominator": len(CELLS),
            "dates": dates.strftime("%Y-%m-%d").tolist(), "equal_weight": market_stats,
            "btc_2024_onward": btc, "shift_paths": random["shift_paths"],
            "distinct_shift_offsets": random["distinct_shift_offsets"], "rows": rows}
