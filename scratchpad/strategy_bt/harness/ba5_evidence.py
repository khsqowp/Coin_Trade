"""Attach BA6 evidence to a frozen BA1 evaluation before checkpoint serialization."""
import math
import sys

import numpy as np

from ba1_panel import Execution, build_evaluator, evidence, digest
from ba5_common import data, digest as checksum, encode


def static_nav(engine, start):
    """Mark BA1's existing equal-weight buy-and-hold sleeves daily."""
    sleeves = []
    for j in np.flatnonzero(engine.active[start] & engine.allowed):
        exits = np.flatnonzero(engine.exits[start:, j])
        stop = start + int(exits[0]) if len(exits) else engine.final
        settlements = engine.settlements[start:stop, :, j].copy()
        if len(settlements):
            settlements[0, 0] = 0.
        units = 1 / (engine.opens[start, j] * (1 + engine.fee))
        tape = np.ones(engine.final + 1)
        tape[start:stop] = units * (engine.closes[start:stop, j] - settlements.sum(axis=1).cumsum())
        tape[stop:] = units * (
            engine.opens[stop, j] * (1 - engine.haircut * bool(len(exits))) * (1 - engine.fee)
            - settlements.sum() - engine.settlements[stop, 0, j])
        sleeves.append(tape)
    if not sleeves:
        raise ValueError("static benchmark has no eligible sleeves")
    return np.maximum(np.mean(sleeves, axis=0), 0.)


def time_sharpes(engine, days, weights, middle, ann):
    panel = engine.panel
    allowed = np.asarray(panel.symbols)[engine.allowed]
    scores = []
    for start, stop in ((int(days[0]), middle), (middle, len(panel.dates))):
        keep = (days >= start) & (days + engine.lag < stop - 1)
        if not keep.any():
            raise ValueError("time split has no fill")
        sub = Execution(panel.select(panel.symbols, start, stop), engine.market,
                        engine.fee, engine.lag, allowed, engine.haircut)
        signals = days[keep] - start
        scores.append(sub.sharpe(sub.run(signals, weights[keep]), int(signals[0]) + sub.lag, ann))
    return scores


def symbol_checks(panel, cell, plugin, ann):
    from ba1_panel import BTC_REFERENCE_PLUGINS
    names = sorted(panel.symbols, key=lambda name: digest(["BA1-symbol-split", name]))
    if cell["market"] == "us":
        from hx_us import SYMBOLS

        refs = set(SYMBOLS) & set(names)
    else:
        refs = {"BTCUSDT"} & set(names) if getattr(plugin, "name", None) in BTC_REFERENCE_PLUGINS else set()
    result = {}
    for side, half in zip(("a", "b"), (names[::2], names[1::2])):
        prefix = f"symbol_half_{side}"
        if not half:
            return {}
        sub = panel.select(sorted(set(half) | refs))
        try:
            engine, days, targets = evidence(sub, cell, plugin, half)
            fill = int(days[0]) + engine.lag
            _, executable = engine.orders(days, targets)
            nav = engine.run(days, targets)
            excess = float(nav[-1] - 1) - engine.benchmark(fill)
        except (ValueError, KeyError, ArithmeticError):
            return {"symbol_oos_pass": False}
        result.update({f"{prefix}_symbols": half,
                       f"{prefix}_sharpe": engine.sharpe(nav, fill, ann) if executable.any() else 0.,
                       f"{prefix}_excess": excess})
    result["symbol_oos_pass"] = all(result[f"symbol_half_{side}_{key}"] > 0
                                    for side in ("a", "b") for key in ("sharpe", "excess"))
    return result


def event_checks(panel, metrics, fill, ann):
    year = 2021 if ann == 365 else 2008
    returns = np.asarray(metrics["returns"])
    years = panel.dates[fill:].year
    keep = years != year
    if keep.all() or keep.sum() < 2:
        return {}
    sample = returns[keep]
    sd = sample.std(ddof=1)
    sharpe = float(sample.mean()/sd*math.sqrt(ann)) if sd > 0 else 0.
    net = float(np.prod(1 + sample) - 1)
    return dict(ex_event_year=year, ex_event_year_in_panel=True, ex_event_net=net,
                ex_event_sharpe=sharpe, ex_event_pass=net > 0 and sharpe > 0
                and metrics["without_event_year"].get(str(year), 0.) > 0)


def benchmarks(engine, days, metrics, ann):
    fill = int(days[0]) + engine.lag
    static = static_nav(engine, fill)
    if not math.isclose(static[-1] - 1, metrics["benchmark"], abs_tol=1e-10):
        raise ValueError("static benchmark NAV disagrees with BA1 scalar")
    refs = dict(static_ew_net=metrics["benchmark"])
    if (static[fill-1:] > 0).all():
        refs["static_ew_sharpe"] = engine.sharpe(static, fill, ann)
    if metrics["benchmark_60_40"] is not None:
        weights = np.zeros((1, len(engine.panel.symbols)))
        for name, weight in (("SPY", .6), ("IEF", .4)):
            weights[0, engine.panel.symbols.index(name)] = weight
        nav = engine.run(days[:1], weights)
        refs.update(static_60_40_net=metrics["benchmark_60_40"],
                    static_60_40_sharpe=engine.sharpe(nav, fill, ann))
    return refs


def augment(evaluator, cell, metrics):
    panel = evaluator.mode_panel(cell["mode"])
    plugin = evaluator.plugins[cell["family"]]
    engine, days, targets = evidence(panel, cell, plugin, panel.symbols)
    ann = 365 if cell["market"] == "crypto" else 252
    fill = int(days[0]) + engine.lag
    middle = (int(days[0]) + len(panel.dates)) // 2
    checks = symbol_checks(panel, cell, plugin, ann)
    sharpes = time_sharpes(engine, days, targets, middle, ann)
    for side, sharpe, excess in zip(("first", "second"), sharpes, metrics["time"][:2], strict=True):
        checks[f"time_{side}_half_sharpe"] = sharpe
        checks[f"time_{side}_half_excess"] = excess
    checks["time_oos_pass"] = min(*sharpes, *metrics["time"][:2]) > 0
    checks.update(event_checks(panel, metrics, fill, ann))
    dates = panel.dates
    # BA1's optional earlier slice overlaps the primary range; it cannot certify BA6 OOS.
    earlier = {"status": "OVERLAPPING_TRAIN_DIAGNOSTIC"} if evaluator.config.get("earlier_end") else None
    return dict(version="ba5-ba6/v1", start=dates[0].date().isoformat(), end=dates[-1].date().isoformat(),
                benchmarks=benchmarks(engine, days, metrics, ann), oos_checks=checks,
                earlier_period=earlier, daily_returns=metrics["returns"],
                return_calendar_id=checksum(encode([d.date().isoformat() for d in dates[fill:]])))


def main(argv):
    from ba1_batch import read_config, run_shard
    from ba1_panel import batch_identity

    config_path, output, shard = argv
    config = read_config(data(config_path))
    output = data(output)
    index, count = map(int, shard.split("/"))
    evaluate = build_evaluator(config)

    def evaluate_with_evidence(cell):
        metrics = evaluate(cell)
        metrics["ba6"] = augment(evaluate.__self__, cell, metrics)
        return metrics

    run_shard(config, evaluate_with_evidence, output, index, count, batch_identity(config))


if __name__ == "__main__":
    main(sys.argv[1:])
