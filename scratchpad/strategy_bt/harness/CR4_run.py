"""CR4 TRAIN-only funding study; all alternative rules share IR1 accounting."""
import json

import numpy as np
import pandas as pd

from CR4_diagnostics import attribution, monthly_rank, performance, regimes
from CR4_inputs import BASE, cells, fixed_orders, funding_inputs, load_panel, targets
from ir1_data import DAYS, data_path, write_new
from ir1_model import account
from ir1_run import stats

SEED = 20261206
OUT = "CR4_results_20261206.json"


def returns(nav):
    if not (np.isfinite(nav).all() and (nav > 0).all()):
        raise ValueError("Non-positive or invalid NAV")
    return nav[1:] / nav[:-1] - 1.


def schedule(shape, days, weights):
    orders = np.full((len(weights), *shape), np.nan)
    orders[:, days] = weights
    return orders


def evaluate(panel, days, weights, **kwargs):
    order = schedule(panel["close"].shape, days, weights[None])
    nav, audit = account(panel, order, details=True, **kwargs)
    return returns(nav[:, 0]), nav[:, 0], audit[:, 0], order[0]


def score_orders(inputs, days, case):
    score, beta, eligible = inputs
    if case[-1] == "static":
        return fixed_orders(score, eligible, days)
    return targets(score[days], beta[days], eligible[days], case[2])


def nulls(panel, inputs, days, case, actual, random):
    score, beta, eligible = inputs
    n = 200 if random else 1000
    if case[-1] == "static":
        return {"n": n, "p_net": 1., "p_sharpe": 1.,
                "identical": True, "note": "The same fixed basket has no rank timing to shift."} if not random else None
    rng = np.random.default_rng(SEED)
    choices = np.arange(1, len(score))
    unique = min(n, len(choices)) if not random else n
    offsets = rng.choice(choices, n, replace=False) if n <= len(choices) else np.resize(choices, n)
    null_stats = []
    failed = []
    for chunk in np.array_split(offsets, int(np.ceil(n / 50))):
        if random:
            sample = np.where(np.isfinite(score[days]), rng.random((len(chunk), len(days), score.shape[1])), np.nan)
        else:
            sample = score[(days[None, :] - chunk[:, None]) % len(score)]
        weights = targets(sample, beta[days], eligible[days], case[2])
        nav, _ = account(panel, schedule(score.shape, days, weights))
        good = (np.isfinite(nav) & (nav > 0)).all(axis=0)
        safe = np.where(good[None, :], nav, 1.)
        sample_stats = np.array(stats(returns(safe)))
        sample_stats[0, ~good] = -1.
        sample_stats[1, ~good] = -np.inf
        null_stats.append(sample_stats)
        failed.extend((~good).tolist())
    reference = np.concatenate(null_stats, axis=1)[:, :unique]
    actual_stats = np.asarray(stats(actual))
    p = (1 + (reference >= actual_stats[:, None]).sum(axis=1)) / (unique + 1)
    ruined = sum(failed[:unique])
    quantile = np.sort(reference, axis=1)[:, int(np.ceil(.95 * unique)) - 1]
    return {"n": n, "scored_draws": unique, "ruined": ruined,
            "p_net": float(p[0]), "p_sharpe": float(p[1]),
            "conservative_p": float(min(1., max(p) + ruined / (unique + 1))),
            "net_p95": float(quantile[0]),
            "sharpe_p95": float(quantile[1]) if np.isfinite(quantile[1]) else None}


def benchmark(panel, days, eligible):
    valid = eligible[days]
    n = valid.sum(axis=1, keepdims=True)
    weights = np.where(n >= 6, valid / np.maximum(n, 1), np.nan)
    return evaluate(panel, days, weights)[0]


def better(a, b):
    return all(a[key] > b[key] for key in ("net", "sharpe"))


def panel_slice(panel, sl):
    return {key: values[sl] for key, values in panel.items()}


def time_tests(panel, days, weights, eligible):
    boundary = int(np.searchsorted(DAYS, pd.Timestamp("2022-01-01")))
    segments = {}
    for name, start, stop in (("early", 0, boundary), ("late", boundary, len(DAYS))):
        keep = (days >= start) & (days < stop - 1)
        sub = panel_slice(panel, slice(start, stop))
        local = days[keep] - start
        r = evaluate(sub, local, weights[keep])[0]
        ref = benchmark(sub, local, eligible[start:stop])
        orders = int(np.isfinite(weights[keep]).any(axis=1).sum())
        segments[name] = {"strategy": performance(r), "market": performance(ref), "orders": orders}
    return segments


def split_tests(panel, btc, days, case, splits):
    result = []
    for subset in splits:
        members = np.isin(np.arange(panel["close"].shape[1]), subset)
        inputs = funding_inputs(panel, btc, case, members)
        weights = score_orders(inputs, days, case)
        ret = evaluate(panel, days, weights)[0]
        ref = benchmark(panel, days, inputs[2])
        result.append({"strategy": performance(ret), "market": performance(ref),
                       "orders": int(np.isfinite(weights).any(axis=1).sum())})
    return result


def read_comparison():
    old = json.loads(data_path("ir1_results_20261206.json").read_text())
    if old["date_end"] != "2023-10-31":
        raise ValueError("unexpected IR1 evaluation date")
    cr2 = json.loads(data_path("CR2_results_btcfix_20261206.json").read_text())
    cr3 = json.loads(data_path("CR3_results_20261206.json").read_text())
    return old, cr2, cr3


def evaluate_cell(panel, btc, splits, case):
    days = np.arange(0, len(DAYS) - 1, case[1])
    inputs = funding_inputs(panel, btc, case)
    weights = score_orders(inputs, days, case)
    ret, nav, audit, order = evaluate(panel, days, weights)
    ref = benchmark(panel, days, inputs[2])
    result = {"spec": case, "base": performance(ret), "market": performance(ref),
              "orders": int(np.isfinite(weights).any(axis=1).sum())}
    for name, kwargs in (("cost2x", {"fee": .0012}), ("delay1", {"delay": 1})):
        result[name] = performance(evaluate(panel, days, weights, **kwargs)[0])
    result["time"] = time_tests(panel, days, weights, inputs[2])
    result["symbols"] = split_tests(panel, btc, days, case, splits)
    result["circular"] = nulls(panel, inputs, days, case, ret, False)
    result["random"] = nulls(panel, inputs, days, case, ret, True)
    result["gates"] = {
        "market": better(result["base"], result["market"]),
        "time_cash": all(part["orders"] >= 12 and better(part["strategy"], {"net": 0., "sharpe": 0.})
                         for part in result["time"].values()),
        "symbol_cash": all(part["orders"] >= 12 and better(part["strategy"], {"net": 0., "sharpe": 0.})
                           for part in result["symbols"]),
        "time_market": all(better(part["strategy"], part["market"]) for part in result["time"].values()),
        "symbol_market": all(better(part["strategy"], part["market"]) for part in result["symbols"]),
        "cost_delay_cash": all(better(result[key], {"net": 0., "sharpe": 0.}) for key in ("cost2x", "delay1")),
        "cost_delay_market": all(better(result[key], result["market"]) for key in ("cost2x", "delay1")),
        "circular": max(result["circular"]["p_net"], result["circular"]["p_sharpe"]) <= .05,
        "random": result["random"] is not None and max(result["random"]["p_net"], result["random"]["p_sharpe"]) <= .05,
    }
    return result, (ret, nav, audit, order, inputs, days, weights)


def describe(panel, btc, detail):
    ret, nav, audit, order, inputs, days, weights = detail
    annual = {str(y): performance(ret[DAYS.year == y]) for y in sorted(set(DAYS.year))}
    years = annual | {"ex2021": performance(ret[DAYS.year != 2021])}
    months = pd.Series(ret, index=DAYS).groupby(DAYS.to_period("M")).apply(lambda r: np.prod(1 + r) - 1)
    worst = {str(k): float(v) for k, v in months.nsmallest(3).items()}
    ex21 = months[months.index.year != 2021].nsmallest(3)
    stresses = {f"slippage_{bps}bp": performance(evaluate(panel, days, weights, fee=(4 + bps) / 1e4)[0])
                for bps in (5, 10, 20, 50)}
    stresses["no_funding"] = performance(evaluate(panel, days, weights, funding="none")[0])
    stresses["phase1"] = performance(evaluate(panel, days + 1, score_orders(inputs, days + 1, BASE))[0])
    return dict(annual=years, worst_months=worst, worst_ex2021_months={str(k): float(v) for k, v in ex21.items()},
                log_share_2021=float(np.log1p(annual["2021"]["net"]) / np.log(nav[-1])),
                regimes=regimes(panel, btc, inputs[2], ret), attribution=attribution(panel, order, nav, audit, btc),
                monthly_rank=monthly_rank(DAYS, inputs[0], inputs[2]), stress=stresses)


def main():
    panel, names, sha = load_panel()
    btc = names.index("BTCUSDT")
    active = np.flatnonzero(np.isfinite(panel["close"]).any(axis=0) & (np.arange(len(names)) != btc))
    splits = np.array_split(np.random.default_rng(SEED).permutation(active), 2)
    old, cr2, cr3 = read_comparison()
    result = dict(panel_sha256=sha, dates=[str(DAYS[0].date()), str(DAYS[-1].date())],
                  symbols=names, terminal_exits=int(panel["delist"].sum()),
                  splits=[[names[i] for i in part] for part in splits], cells={})
    cases = dict(cells())
    for name, case in cases.items():
        row, detail = evaluate_cell(panel, btc, splits, case)
        result["cells"][name] = row
        if name == "base":
            reference = old["cells"]["funding"]["variants"]["base"]
            np.testing.assert_allclose(row["base"]["net"], reference["net"], atol=1e-12)
            result["diagnostics"] = describe(panel, btc, detail)
            result["base_daily_returns"] = detail[0].tolist()
        if name in {"base", "step_7", "signal_static"}:
            result[f"{name}_total_returns"] = detail[0].tolist()
        print(name, row["base"]["net"], flush=True)
    # Extra slippage assumptions, no-carry and phase each count as a separate perturbation.
    n = len(cases) + len(result["diagnostics"]["stress"])
    result["cells_counted_in_denominator"] = n
    result["multiplicity"] = {"lane_n": n, "minimum_known_round_n": n + 144 + 73}
    for row in result["cells"].values():
        p = max(row["circular"]["p_net"], row["circular"]["p_sharpe"])
        row["gates"]["round_bonferroni"] = p <= .05 / result["multiplicity"]["minimum_known_round_n"]
    result["comparison"] = comparison(cr2, cr3)
    write_new(OUT, lambda fh: fh.write((json.dumps(result, allow_nan=False, indent=2) + "\n").encode()))


def comparison(cr2, cr3):
    """Use published comparators only, with no dependence on their simulators."""
    if cr2["dates"][-1] != "2023-10-31" or cr3["dates"][-1] != "2023-10-31":
        raise ValueError("Unexpected shared comparator dates")
    return {str(row["days"]): {"CR2": row["base"], "CR2_shift": row["null"]["shift"],
                              "CR3_early": cr3["rows"]["funding-%sd" % row["days"]]["runs"]["early"]}
            for row in cr2["rows"] if row["factor"] == "funding" and row["mode"] == "neutral"}


if __name__ == "__main__":
    main()
