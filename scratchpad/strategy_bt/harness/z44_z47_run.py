"""Z47 defensive portfolio. One exclusive ledger per preregistration."""
import argparse
from dataclasses import asdict
from itertools import product
from math import erfc, sqrt
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa

from ba2_eval import holm_adjust
from ba5_common import atomic, data, digest, encode
from rm0_contract import TrialLedger
from z39_data import load
from z39_model import execute
from z44_run import Journal

PIN = "837889cca2d304ed04f4c6d3a2095e4ec9818a42ec441f328397dd462dff820a"
ROOT = "cache/z47_20261214_v11"
TARGETS = (20, 30, 40)
FAMILY = list(product(("ma", "dc", "mom"), TARGETS, ("cash", "btc")))
REFS = ("spot", "half", "daily", *TARGETS)
MODES = ("base", "double", "delay", "BTC", "ETH")


def plan():
    for phase in ("train", "early"):
        for ref in (REFS if phase == "train" else (*REFS, "equal")):
            yield phase, ref, "ref"
        for cell in FAMILY:
            for mode in MODES if phase == "train" else MODES[:1]:
                yield phase, cell, mode


class Log(Journal):
    def __init__(self, root):
        self.path = root / "trial_ledger.json"
        self.ledger = TrialLedger()
        self.rows = {k: asdict(self.ledger.admit(digest(encode((PIN, k))))) for k in plan()}
        self.audit = {}
        root.mkdir(exist_ok=False)
        self.save()

    def save(self):
        atomic(self.path, encode(dict(prereg=PIN, audit=self.audit, **self.ledger.summary(),
                                      rows=[dict(key=k, **v) for k, v in self.rows.items()])))


def signals(c):
    frame = pd.DataFrame(c)
    prior = frame.shift().rolling(40)
    dc = frame.where(frame > prior.max(), np.nan)
    dc = dc.mask(frame < prior.min(), 0).ffill().fillna(0)
    return {"ma": (frame.rolling(10).mean() > frame.rolling(40).mean()).values,
            "dc": dc.values > 0, "mom": (frame > frame.shift(40)).values}


def orders(c, start, cell, mode):
    if cell == "daily":
        return {day: np.array([.5, .5, 0.]) for day in range(start + 1, len(c))}
    if cell in ("spot", "half", "equal"):
        return {start + 1: np.array({"spot": [0., 0., 1.], "half": [0., 0., .5],
                                     "equal": [.5, .5, 0.]}[cell])}
    reference = mode == "ref"
    if reference:
        target = cell
    else:
        name, target, fallback = cell
        sig = signals(c[:, :2])[name]
    r = c[1:] / c[:-1] - 1
    out = {}
    lag = 1 + (mode == "delay")
    for i in range(start + 40, len(c) - lag, 7):
        w = np.array([0., 0., 1.])
        if not reference:
            w[:] = [sig[i, 0] and mode != "ETH", sig[i, 1] and mode != "BTC", 0]
            if not w.any():
                w[2] = fallback == "btc"
                out[i + lag] = w
                continue
            w /= w.sum()
        vol = np.std(r[i-20:i] @ w, ddof=1) * sqrt(365)
        out[i + lag] = w * min(1., target / 100 / max(vol, 1e-12))
    return out


def sharp(x):
    r = np.expm1(x)
    return float(sqrt(365) * r.mean() / r.std()) if r.std() else 0.


def influence(x):
    r = np.expm1(x)
    z = (r - r.mean()) / r.std()
    return sqrt(365) * z - .5 * sharp(x) * (z*z - 1)


def test_p(x, y):
    if not np.expm1(x).std() or not np.expm1(y).std():
        return 1.
    d = influence(x) - influence(y)
    v = d @ d + 2 * sum((1-k/15) * (d[k:] @ d[:-k]) for k in range(1, 15))
    return .5 * erfc((sharp(x)-sharp(y))*len(d)/sqrt(2*v)) if v > 0 else 1.


def stats(x):
    curve = np.r_[0., x.cumsum()]
    return [float(np.expm1(x.sum())), sharp(x),
            float(-np.expm1((curve - np.maximum.accumulate(curve)).min()))]


def masks(p, start):
    dates = p.dates[start+1:]
    price = pd.Series(p.closes[:, -1])
    q = (price / price.rolling(200).mean()).values[start:-1]
    result = {"all": np.ones(len(q), bool), "up": q > 1.05, "down": q < .95,
              "cold": np.isnan(q)}
    result["flat"] = (q >= .95) & (q <= 1.05)
    result.update({str(year): dates.year == year for year in dates.year.unique()})
    result["first"] = np.arange(len(q)) < len(q)//2
    result["second"] = ~result["first"]
    return result


def evaluate(m, cell, mode, groups):
    p = m.panel
    idx = [p.symbols.index(s) for s in ("BTCUSDT", "ETHUSDT", "BTCUSDT_SPOT")]
    schedule = {}
    for day, weights in orders(p.closes[:, idx], m.start, cell, mode).items():
        schedule[day] = np.zeros(len(p.symbols))
        schedule[day][idx] = weights
    x, funding, count = execute(p, m.high, m.low, schedule, m.start,
                                12 if mode == "double" else 6, False)
    return x, dict(funding=funding, episodes=count, **{
        key: stats(x[mask]) for key, mask in groups.items() if mask.any()})


def phase(log, name):
    m = load(name)
    groups = masks(m.panel, m.start)
    log.audit[name] = dict(source=m.audit, days={k: int(v.sum()) for k, v in groups.items()})
    paths = {}
    for key in log.rows:
        if key[0] != name:
            continue
        _, cell, mode = key
        x = log.run(key, lambda: evaluate(m, cell, mode, groups))
        if x is None:
            raise ArithmeticError(str(key))
        paths[cell, mode] = x
    rows = []
    for cell in FAMILY:
        x, y = paths[cell, "base"], paths[cell[1], "ref"]
        row = dict(cell=cell, p=test_p(x, y), gap=sharp(x)-sharp(y), net=stats(x)[0],
                   excess=[stats(x)[0]-stats(paths[b, "ref"])[0] for b in (*REFS[:3], cell[1])])
        if name == "train":
            year = groups["2022"]
            row["defense"] = stats(x[year])[2] < min(stats(z[year])[2] for z in (paths["spot", "ref"], y))
            row["checks"] = [sharp(x[g])-sharp(y[g]) for g in (groups["first"], groups["second"])]
            row["checks"] += [sharp(paths[cell, mode])-sharp(y) for mode in MODES[1:]]
            gains = [max(0., float(x[g].sum())) for key, g in groups.items() if key.isdigit()]
            row["concentration"] = max(gains)/sum(gains) if sum(gains) else None
        rows.append(row)
    for n in (18, 4327751, 5205418):
        for row, adj in zip(rows, holm_adjust([r["p"] for r in rows], n)):
            row[str(n)] = adj
    for row in rows:
        row["pass"] = (row["18"] <= .05 and row["net"] > 0 and row["gap"] > 0
                       and row.get("defense", True) and min(row.get("checks", [1])) > 0)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    root = data(ROOT)
    if digest(Path(__file__).with_name("z47_prereg.md").read_bytes()) != PIN:
        raise ValueError("prereg")
    if len(set(plan())) != 121:
        raise ValueError("plan")
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    if args.smoke:
        print(len(orders(np.ones((100, 3)), 0, FAMILY[0], "base")), "synthetic orders")
        return
    log = Log(root)
    train = phase(log, "train")
    atomic(root / "train_frozen.json", encode(train))
    early = phase(log, "early")
    atomic(root / "early.json", encode(early))
    from z44_z47_report import main as report
    from contextlib import redirect_stdout
    from io import StringIO
    output = StringIO()
    with redirect_stdout(output):
        report()
    atomic(root / "tables.md", output.getvalue().encode())
    print("screened", len(log.rows), "train", sum(r["pass"] for r in train),
          "confirmed", sum(a["pass"] and b["pass"] for a, b in zip(train, early, strict=True)))


if __name__ == "__main__":
    main()
