"""Fixed K3 daily PIT simulation and one-shot gate evaluation."""
from datetime import date
from io import BytesIO
from types import SimpleNamespace

import numpy as np
import pandas as pd

from CR2_factors import factors, portfolio
from CR2_null import daily_ret, sharpe
from K3_access import CELLS, END, START, WARMUP, digest

FEE = .0006
SEED = 20261206
FACTORS = ("funding", "drawdown")
FIELDS = ("opens", "closes", "qvol_eff", "funding", "at_open", "intraday",
          "open_ok", "close_ok", "spot_open", "spot_close")
SPOT = ("spot_open", "spot_close")
FLAGS = ("open_ok", "close_ok")


def decode(raw, row, columns):
    if digest(raw) != row["sha256"]:
        raise ValueError("Partition SHA-256 mismatch")
    dates = np.arange(np.datetime64(row["start"]),
                      np.datetime64(row["end"]) + np.timedelta64(1, "D"))
    with np.load(BytesIO(raw), allow_pickle=False) as part:
        if sorted(part.files) != sorted((*FIELDS, "dates", "symbols")):
            raise ValueError("Unexpected panel fields")
        if (not np.array_equal(part["dates"], dates.astype(str))
                or not np.array_equal(part["symbols"], columns)):
            raise ValueError("Missing, duplicate, or misordered UTC date or contract")
        result = {k: part[k] for k in FIELDS}
    for k, arr in result.items():
        shape = (len(dates),) if k in SPOT else (len(dates), len(columns))
        if arr.shape != shape or arr.dtype.kind not in ("b" if k in FLAGS else "f"):
            raise ValueError(f"Invalid {k} shape or dtype")
        if arr.dtype.kind == "f" and np.isinf(arr).any():
            raise ValueError(f"Infinite values in {k}")
    for price, flag in (("opens", "open_ok"), ("closes", "close_ok")):
        arr = result[price]
        if np.any(arr[np.isfinite(arr)] <= 0) or np.any(result[flag] & ~np.isfinite(arr)):
            raise ValueError("Invalid or unpriced executable observation")
    for key in (*SPOT, "at_open", "intraday"):
        if not np.isfinite(result[key]).all() or (key in SPOT and np.any(result[key] <= 0)):
            raise ValueError("Incomplete BTC benchmark or funding settlement")
    qvol = result["qvol_eff"]
    if (np.any(qvol[np.isfinite(qvol)] < 0)
            or np.any((qvol > 0) & ~np.isfinite(result["closes"]))
            or np.any((qvol > 0) & ~np.isfinite(result["funding"]))):
        raise ValueError("Incomplete trade bar or funding signal")
    return result


def load_panel(manifest, snapshots):
    symbols = manifest["universe"]
    chunks = [decode(raw, row, symbols)
              for raw, row in zip(snapshots, manifest["partitions"], strict=True)]
    data = {k: np.concatenate([c[k] for c in chunks]) for k in FIELDS}
    dates = pd.date_range(WARMUP, END, freq="D")
    if len(data["opens"]) != len(dates):
        raise ValueError("Incomplete daily calendar")
    btc = symbols.index("BTCUSDT")
    if not (data["open_ok"][:, btc] & data["close_ok"][:, btc]
            & (data["qvol_eff"][:, btc] > 0)).all():
        raise ValueError("Missing BTC UM coverage")
    return SimpleNamespace(**data, symbols=tuple(symbols), dates=dates)


def retirement(qvol):
    seen = np.zeros(qvol.shape[1], bool)
    stopped = seen.copy()
    streak = np.zeros(qvol.shape[1], int)
    retired = np.empty_like(qvol, dtype=bool)
    for day, volume in enumerate(qvol):
        traded = volume > 0
        seen |= traded
        streak = np.where(traded, 0, streak + 1)
        stopped |= seen & (streak >= 3)
        retired[day] = stopped
    return retired


def signals(panel, retired, members=True):
    blank = pd.DataFrame(np.nan, index=range(len(panel.dates)), columns=panel.symbols)
    view = SimpleNamespace(symbols=panel.symbols, closes=np.vstack([panel.closes, panel.closes[-1]]),
                           qvol_eff=panel.qvol_eff, funding=panel.funding, highs=blank)
    scores, beta, available = factors(view, blank, blank, blank, members)
    return np.stack([scores[k] for k in FACTORS]), beta, available & ~retired


def costs(old, new, fee, extra):
    return (fee * abs(new - old) + extra * abs(new.clip(max=0) - old.clip(max=0))).sum(axis=1)


def settle(qty, px, fee, extra):
    value = qty * px
    zero = np.zeros_like(value)
    return value.sum(axis=1), costs(value, zero, fee, extra)


def at_open(panel, day, qty, cash, previous, retired, target, fee, extra, haircut):
    op = np.where(panel.open_ok[day], panel.opens[day], previous)
    old = qty * op
    cash_move = -(qty * panel.at_open[day]).sum(axis=1)
    cash = cash + cash_move
    forced = retired[day - 1] & panel.open_ok[day]
    exits = (qty != 0) & forced
    force_px = op * (1 - haircut * np.sign(qty))
    proceeds, charges = settle(np.where(forced, qty, 0), force_px, fee, extra)
    cash += proceeds - charges
    qty = np.where(forced, 0, qty)
    if target is not None:
        good = panel.open_ok[day] & ~retired[day - 1]
        current = qty[:, good] * op[good]
        equity = np.maximum(cash + (qty * op).sum(axis=1), 0)
        desired = equity[:, None] * target[:, good]
        for _ in range(8):
            after_fees = (equity - costs(current, desired, fee, extra)).clip(min=0)
            desired = after_fees[:, None] * target[:, good]
        charge = costs(current, desired, fee, extra)
        charges += charge
        cash += (current - desired).sum(axis=1) - charge
        qty[:, good] = desired / op[good]
    return qty, cash, cash_move, charges, exits


def simulate(panel, retired, days, weights, fee=FEE, lag=1, extra=0, haircut=0):
    """Vectorize independent portfolios while advancing chronological daily state."""
    first = panel.dates.get_loc(pd.Timestamp(START))
    orders = dict(zip(days + lag, weights, strict=True))
    qty = np.zeros(weights.shape[1:])
    cash = np.ones(len(qty))
    marks = pd.DataFrame(panel.closes).ffill().fillna(0).to_numpy()
    nav, carry, fees, force_counts = [], [], [], []
    failures = np.zeros(len(qty), bool)
    unresolved = failures.copy()
    for day in range(first, len(panel.dates)):
        qty, cash, funding, charge, exits = at_open(
            panel, day, qty, cash, marks[day - 1], retired, orders.get(day), fee, extra, haircut)
        funding -= (qty * panel.intraday[day]).sum(axis=1)
        # at_open already booked the midnight funding.
        cash -= (qty * panel.intraday[day]).sum(axis=1)
        close = marks[day]
        held = (qty * close).sum(axis=1)
        if day == len(panel.dates) - 1:
            unavailable = ~panel.close_ok[day] | retired[day - 1]
            unresolved = ((qty != 0) & unavailable).any(axis=1)
            price = close * (1 - .30 * np.sign(qty) * unavailable)
            held, terminal_cost = settle(qty, price, fee, extra)
            charge += terminal_cost
            cash -= terminal_cost
        value = cash + held
        failures |= ~np.isfinite(value) | (value <= 0)
        nav.append(np.where(failures, 0, value))
        carry.append(funding)
        fees.append(charge)
        force_counts.append(exits.sum(axis=1))
        qty[failures] = 0
        cash[failures] = 0
    nav, carry, fees = map(np.asarray, (nav, carry, fees))
    direction = np.diff(np.vstack([np.ones(len(qty)), nav]), axis=0) - carry + fees
    return SimpleNamespace(nav=nav, direction=direction, carry=carry, fees=fees,
                           exits=np.asarray(force_counts), bad=failures | unresolved,
                           unresolved=unresolved)


def targets(score, beta, eligible):
    legs = portfolio(score, beta, eligible, "neutral")
    return np.concatenate((legs, legs.mean(axis=0, keepdims=True)), axis=0)


def measure(ret):
    return {"net": float(np.prod(1 + ret) - 1), "sharpe": float(sharpe(ret))}


def beats(a, b):
    return all(a[k] > b[k] for k in ("net", "sharpe"))


def yearly(ret, dates):
    by_year = {int(y): float(np.prod(1 + ret[dates.year == y]) - 1) for y in dates.year.unique()}
    positive = {y: float(np.log1p(r)) for y, r in by_year.items() if r > 0}
    best = max(positive, key=positive.get, default=None)
    share = positive[best] / sum(positive.values()) if best is not None else None
    without = measure(ret[dates.year != best])["net"]
    return {"returns": by_year, "max_positive_log_share": share, "excluded_year": best,
            "without_best_year": without,
            "pass": bool(share is not None and share <= .70 and without > 0
                         and min(by_year[2024], by_year[2025]) > 0)}


def null_p(sample, actual):
    scores = [np.prod(1 + sample, axis=0) - 1, sharpe(sample)]
    return {k: float((1 + np.count_nonzero(value >= actual[k])) / (len(value) + 1))
            for k, value in zip(("net", "sharpe"), scores, strict=True)}


def bootstrap(ret):
    rng = np.random.default_rng(SEED)
    n = len(ret)
    centered = ret - ret.mean()
    count = 0
    for _ in range(100):
        starts = rng.integers(n, size=(200, (n + 13) // 14))
        spans = ((starts[:, :, None] + np.arange(14)) % n).reshape(200, -1)[:, :n]
        count += np.count_nonzero(centered[spans].mean(axis=1) >= ret.mean())
    return float((1 + count) / 20_001)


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


def btc_returns(panel, start):
    entry = panel.dates.get_loc(pd.Timestamp(start))
    marks = panel.spot_close[entry:].copy()
    marks[-1] *= 1 - FEE
    return daily_ret(marks / (panel.spot_open[entry] * (1 + FEE)))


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
    ew = eligible[days].astype(float)
    ew /= np.maximum(ew.sum(axis=1, keepdims=True), 1)
    market = {k: simulate(panel, retired, days, ew[:, None], **scenarios[k])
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
        halves.append((simulate(panel, retired, days, view), np.count_nonzero(abs(view).sum(axis=2), axis=0)))
    rows = {}
    zero = {"net": 0, "sharpe": 0}
    for i, cell in enumerate(CELLS):
        ret = base[:, i]
        perf = {k: measure(daily_ret(v.nav[:, i])) for k, v in runs.items()}
        year = yearly(ret, dates)
        split = [measure(r) for r in np.array_split(ret, 2)]
        half_stats = [measure(daily_ret(run.nav[:, i])) for run, _ in halves]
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
                                 for x, (run, count) in zip(half_stats, halves, strict=True)),
                     shift=max(random["shift"][i].values()) <= .05,
                     random=max(random["random"][i].values()) <= .05, block=boot <= .05 / len(CELLS))
        rows[cell] = {"status": ("NOT_EVALUABLE" if any(v.unresolved[i] for v in runs.values())
                                 else "PASS" if all(gates.values()) else "FAIL"), "gates": gates,
                      "scenarios": perf, "years": year, "from_2024": post24, "time_halves": split,
                      "symbol_halves": half_stats, "block_p": boot,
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
