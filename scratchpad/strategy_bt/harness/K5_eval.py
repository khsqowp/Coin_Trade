"""K5 TRAIN and synthetic holdout evaluation use identical comparisons."""
import numpy as np

from CR2_null import daily_ret
from K3_eval import beats, bootstrap
from K4_eval import regime_evidence
from K5_engine import (FEE, SEED, concentration, equal, measure, nulls, signals,
                       simulate, targets, validate)

FAMILY_N = 243 + 3
PROJECT_N_MIN = 6870 + 3


def schedule(start, stop, phase=0):
    return np.arange(max(0, start - 1) + phase, stop - 1, 2)


def summarize(run):
    ret = daily_ret(run.nav[:, 0])
    trade = np.asarray(run.trades, dtype=float).reshape(-1, 2)
    gains = trade[trade[:, 0] > 0, 0].sum()
    losses = -trade[trade[:, 0] < 0, 0].sum()
    return measure(ret) | {
        "fills": int(run.fills.sum()), "exits": int(run.exits.sum()),
        "unresolved": bool(run.unresolved[0]), "failed": bool(run.failed[0]),
        "trades": len(trade), "pf": float(gains / losses) if losses else None,
        "mean_trade_bp": float(np.mean(trade[:, 0] / trade[:, 1]) * 1e4) if len(trade) else None,
        "max_drawdown": float((1 - run.nav[:, 0] / np.maximum.accumulate(
            np.r_[1, run.nav[:, 0]])[1:]).max()),
        "carry": float(run.carry.sum()), "fee": float(run.fees.sum()),
    }


def pair(p, inp, start, stop, *, phase=0, **stress):
    days = schedule(start, stop, phase)
    s, b, a = (x[days] for x in inp)
    left = simulate(p, days, targets(s, b, a)[:, None], start, stop, **stress)
    right = simulate(p, days, equal(a)[:, None], start, stop, **stress)
    strategy, market = summarize(left), summarize(right)
    valid = not (left.bad[0] or right.bad[0])
    out = {"strategy": strategy, "market": market, "valid": bool(valid),
           "beat": bool(valid and beats(strategy, market)),
           "mean_names": float(a.sum(axis=1).mean()) if len(days) else 0.,
           "eligible_end_events": int((inp[2][:-1] & p.end_event[1:]).sum())}
    return out, daily_ret(left.nav[:, 0])


def evaluate(p, threshold, start=0, *, early=None, holdout=False):
    # I/O-free. Production holdout callers are deliberately unavailable.
    missing = validate(p, strict_funding=holdout)
    stop = len(p.dates)
    inp = signals(p, threshold)
    base, ret = pair(p, inp, start, stop)
    scenarios = {"base": base}
    for label, stress in (("cost2x", {"fee": 2 * FEE}), ("cost3x", {"fee": 3 * FEE}),
                          ("delay", {"lag": 2}), ("short", {"extra": .002}),
                          ("phase", {"phase": 1})):
        scenarios[label] = pair(p, inp, start, stop, **stress)[0]
    cut = start + (stop - start) // 2
    time_halves = [pair(p, inp, a, b)[0] for a, b in ((start, cut), (cut, stop))]
    alt = np.flatnonzero(np.asarray(p.symbols) != "BTCUSDT")
    # Sort before hashing the fixed seed assignment so column order is immaterial.
    alt = alt[np.argsort(np.asarray(p.symbols)[alt])]
    groups = np.array_split(np.random.default_rng(SEED).permutation(alt), 2)
    symbol_halves = [pair(p, signals(p, threshold, np.isin(np.arange(len(p.symbols)), group)),
                          start, stop)[0] | {"symbols": [p.symbols[i] for i in group]}
                     for group in groups]
    checks = nulls(p, inp, schedule(start, stop), start, stop, base["strategy"])
    years = concentration(ret, p.dates[start:])
    block = bootstrap(ret)
    regimes = regime_evidence(
        type("RegimePanel", (), {"symbols": p.symbols, "closes": p.closes, "funding": p.rate})(),
        inp[2], ret)
    early_result = early_checks(early, threshold) if early is not None else None
    gates = gates_for(scenarios, time_halves, symbol_halves, checks, years, block, regimes, early_result)
    if holdout:
        gates["2024_2025"] = all(years["years"].get(y, 0) > 0 for y in ("2024", "2025"))
    inputs = list(scenarios.values()) + time_halves + symbol_halves
    unresolved = any(x[k]["unresolved"] for x in inputs for k in ("strategy", "market"))
    status = "NOT_EVALUABLE" if unresolved else "DIAGNOSTIC_PASS" if all(gates.values()) else "FAIL"
    return {"status": status, "scenarios": scenarios, "time": time_halves, "symbols": symbol_halves,
            "null": checks, "concentration": years, "block_p": block, "regimes": regimes,
            "early": early_result, "gates": gates, "unresolved": unresolved,
            "unverified_funding_rows": missing}


def gates_for(scenarios, time, symbols, checks, years, block, regimes, early):
    base = scenarios["base"]["strategy"]
    gates = {name: report["beat"] and beats(report["strategy"], dict(net=0, sharpe=0))
             for name, report in scenarios.items()}
    gates.update(time_market=all(x["beat"] and x["strategy"]["fills"] >= 24 for x in time),
                 symbol_market=all(x["beat"] and x["strategy"]["fills"] >= 24 for x in symbols),
                 concentration=years["gate"], pf=bool(base["pf"] and base["pf"] >= 1.30),
                 trades=base["trades"] >= 60,
                 expectancy=bool(base["mean_trade_bp"] is not None and base["mean_trade_bp"] >= 15),
                 shift=max(checks["shift"]["p"].values()) <= .05,
                 random=max(checks["random"]["p"].values()) <= .05,
                 cumulative_block_family=block <= .05 / FAMILY_N,
                 cumulative_block_project_min=block <= .05 / PROJECT_N_MIN,
                 cumulative_shift_family=max(checks["shift"]["p"].values()) <= .05 / FAMILY_N,
                 cumulative_shift_project_min=max(checks["shift"]["p"].values()) <= .05 / PROJECT_N_MIN,
                 regime=regimes["strength"] == "consistent")
    if early is not None:
        gates["early_market"] = early["beat"] and early["strategy"]["fills"] >= 24
        for k in ("shift", "random"):
            gates[f"early_{k}"] = early["valid"] and max(early["null"][k]["p"].values()) <= .05
    return gates


def early_checks(p, threshold):
    validate(p, strict_funding=False)
    inp = signals(p, threshold)
    stop = len(p.dates)
    base, _ = pair(p, inp, 0, stop)
    return base | {"null": nulls(p, inp, schedule(0, stop), 0, stop, base["strategy"])}
