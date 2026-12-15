"""Z57 fixed TRAIN calendar experiment. No path or parameter overrides."""
import io
import json
import math
import os
import sys
from hashlib import sha256
from pathlib import Path
from time import process_time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / p) for p in ("orderblock_loop", "aws_sprint")]
from research_paths import require_trading_data_dir, require_within_trading_data as checked

ROOT = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
if Path.cwd() != ROOT.parent or HERE != ROOT.parent / "scratchpad/strategy_bt/harness":
    raise RuntimeError("server checkout required")

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import lane_t_us_etf as us
from rm0_contract import TrialLedger, TrialRecord, TrialState

pa.set_cpu_count(1)
pa.set_io_thread_count(1)
PIN = "842d5d7b173cf839040086836d85ffda4f869b8d080f0d62f3d93d84357eae53"
COMMON = ("mon", "turn", "jan", "winter", "year")
COIN = COMMON + ("weekend", "halve", "clock")
ETF = COMMON + ("expiry",)
PERIODS = (("2017-08-17", "2019-12-31"), ("2020-01-02", "2020-10-31"),
           ("2020-11-02", "2023-10-31"))
DEN = (36, 4327751, 5205418, 4327859, 5205526)


def signals(d, rule):
    if rule == "mon":
        return d.day_of_week == 0
    if rule == "turn":
        return (d.day <= 3) | (d.day > d.days_in_month - 3)
    if rule == "jan":
        return d.month == 1
    if rule == "winter":
        return (d.month >= 11) | (d.month <= 4)
    if rule == "year":
        return (d.month == 12) & (d.day >= 20)
    if rule == "weekend":
        return d.day_of_week >= 5
    if rule == "halve":
        return np.logical_or.reduce([((d - pd.Timestamp(x)).days >= 0) &
                                     ((d - pd.Timestamp(x)).days < 900)
                                     for x in ("2016-07-09", "2020-05-11")])
    if rule == "expiry":
        friday = d + pd.to_timedelta(4 - d.day_of_week, unit="D")
        return (d.day_of_week <= 4) & (friday.day >= 15) & (friday.day <= 21)
    raise ValueError(rule)


def positions(d, rule):
    return np.r_[False, signals(d[:-1], rule)]


def daily(o, c, on, fee):
    # Relative holdings before today's trade, normalized by opening wealth.
    drift = np.ones_like(o)
    drift[1:] = o[1:] / o[:-1]
    prev = np.r_[False, on[:-1]]
    old = prev[:, None] * drift / drift.sum(axis=1, keepdims=True)
    turnover = np.abs(on[:, None] / o.shape[1] - old).sum(axis=1)
    gap = np.ones(len(o))
    gap[1:] = drift[1:].mean(1) / (c[:-1] / o[:-1]).mean(1)
    gross = np.where(prev, gap, 1.) * (1 - fee * turnover)
    gross *= np.where(on, (c / o).mean(1), 1.)
    if on[-1]:
        gross[-1] *= 1 - fee
    return gross - 1


def clock_orders(d):
    return [(d + pd.Timedelta(minutes=m-1), d + pd.Timedelta(minutes=m))
            for m in (420, 540)]


def clock(entry, exit_, c, fee):
    ok = np.isfinite(entry).all(1)
    sale = np.where(np.isfinite(exit_).all(1)[:, None], exit_, c)
    return np.where(ok, (sale / entry).mean(1) * (1 - fee)**2 - 1, 0.)


def load_coin(hashes):
    panel = "external/binance_vision_2017_2019/panel/coin_pre2020_daily.npz"
    blob = checked(panel).read_bytes()
    hashes[panel] = sha256(blob).hexdigest()
    if hashes[panel] != "6efc8b4532595864f724c5352e5896c43b21521aa9a3f7c19fcb84c75bb23b20":
        raise ValueError("Z50 input changed")
    z = np.load(io.BytesIO(blob), allow_pickle=False)
    meta = json.loads(z["meta"].tobytes())
    syms = ("BTCUSDT", "ETHUSDT")
    cols = [meta["symbols"].index(s) for s in syms]
    dates = pd.DatetimeIndex(meta["dates"])
    for i, (start, end) in enumerate(PERIODS):
        d = pd.date_range(start, end)
        bars = [minutes(s, d, hashes) for s in syms]
        o, c, a, b = [np.column_stack(pair) for pair in zip(*bars)]
        if not i:
            ix = dates.get_indexer(d)
            if min(ix) < 0 or dates[-1] != d[-1]:
                raise ValueError("A dates")
            o, c = [z[k][ix][:, cols].astype(float) for k in ("opens", "closes")]
        a[~np.isfinite(a).all(1)] = np.nan
        b[~np.isfinite(b).all(1)] = np.nan
        yield d, o, c, a, b


def minutes(sym, d, hashes):
    if (str(d[0].date()), str(d[-1].date())) not in PERIODS:
        raise ValueError("non-TRAIN dates")
    frames = []
    for month in pd.period_range(d[0], d[-1], freq="M"):
        name = f"external/crypto/binance/spot_klines_1m/{sym}/{month}.parquet"
        raw = checked(name).read_bytes()
        hashes[name] = sha256(raw).hexdigest()
        table = pq.ParquetFile(pa.BufferReader(raw))
        t = pd.DatetimeIndex(pd.to_datetime(table.read(columns=["open_time"],
                             use_threads=False)["open_time"].to_numpy(), unit="ms"))
        if t.hasnans or t.min() < month.start_time or t.max() > month.end_time:
            raise ValueError(name)
        frame = table.read(columns=["open", "close"], use_threads=False).to_pandas()
        frame.index = t
        frames.append(frame[~t.duplicated(keep=False)])
    f = pd.concat(frames)
    def at(t, key="open"):
        return f[key].reindex(t).to_numpy(float)
    return (at(d), at(d + pd.Timedelta(minutes=1439), "close"),
            *(at(fill) for _, fill in clock_orders(d)))


def inputs(hashes):
    for label, (d, o, c, a, b) in zip("ABC", load_coin(hashes)):
        for sym, ix in zip(("BTC", "ETH", "EW"), ([0], [1], [0, 1])):
            yield sym, label, d, o[:, ix], c[:, ix], a[:, ix], b[:, ix]
    root = checked("aws_sprint/t/raw")
    blob, _ = us.verify_inputs(root)
    hashes[us.KEY] = sha256(blob).hexdigest()
    _, _, o, c, _ = us.aligned_prices(us.read_train_panel(blob))
    for label, lo, hi in (("A", 2004, 2009), ("B", 2010, 2014), ("C", 2015, 2018)):
        mask = (o.index.year >= lo) & (o.index.year <= hi)
        for sym in ("SPY", "QQQ"):
            yield sym, label, o.index[mask], o.loc[mask, [sym]].values, c.loc[mask, [sym]].values, None, None


def evaluate(d, r, bench, scale):
    x = np.log1p(r) - np.log1p(bench)
    y = x - x.mean()
    v = y @ y + 2 * sum((1-j/8) * (y[j:] @ y[:-j]) for j in range(1, 8))
    p = math.erfc(x.sum() / math.sqrt(2*v))/2 if v > 0 else 1.
    ds = None
    if min(r.std(), bench.std()) > 0:
        ds = math.sqrt(scale) * (r.mean()/r.std() - bench.mean()/bench.std())
    net, ref = (np.prod(1+t)-1 for t in (r, bench))
    half = [x[:len(d)//2].sum(), x[len(d)//2:].sum()]
    years = {str(k): x[d.year == k].sum() for k in d.year.unique()}
    return dict(n=len(d), start=str(d[0].date()), end=str(d[-1].date()), net=net, ref=ref,
                excess=net-ref, ds=ds, half=half, years=years, p=p)


def holm(ps, n):
    result, high = {}, 0.
    for rank, key in enumerate(sorted(ps, key=ps.get)):
        high = max(high, min(1., ps[key]*(n-rank)))
        result[key] = high
    return result


def judge(rows):
    stats = {}
    for key, cells in rows.items():
        if list(cells) != list("ABC"):
            raise ValueError("missing period")
        vals = cells.values()
        annual = {}
        for cell in vals:
            for year, x in cell["years"].items():
                annual[year] = annual.get(year, 0.) + x
        pos = [x for x in annual.values() if x > 0]
        stats[key] = dict(p=max(t["p"] for t in vals), years=annual,
                          share=max(pos)/sum(pos) if pos else 1.,
                          risk=all(t["ds"] is not None and t["ds"] > 0 for t in vals),
                          net=all(t["excess"] > 0 for t in vals),
                          halves=all(min(t["half"]) > 0 for t in vals))
    adj = [holm({k: v["p"] for k, v in stats.items()}, n) for n in DEN]
    for key, v in stats.items():
        v["holm"] = [h[key] for h in adj]
        v["pass"] = bool(v["net"] and v["risk"] and v["halves"] and
                         v["share"] <= .5 and v["holm"][0] <= .05)
    return stats


def run():
    if sha256((HERE/"z57_prereg.md").read_bytes()).hexdigest() != PIN:
        raise ValueError("prereg mismatch")
    folder = checked("cache/z57_20261215")
    hashes, rows, ledger = {}, {}, TrialLedger()
    panels = list(inputs(hashes))
    for _, _, d, o, c, a, b in panels:
        if not d.is_monotonic_increasing or not d.is_unique:
            raise ValueError("dates")
        for prices in (o, c):
            if not np.isfinite(prices).all() or prices.min() <= 0:
                raise ValueError("bad prices")
        if a is not None and (np.nanmin(a) <= 0 or np.nanmin(b) <= 0):
            raise ValueError("clock prices")
    folder.mkdir()
    for sym, label, d, o, c, a, b in panels:
        fee = .0005 if a is None else .0006
        bench = daily(o, c, np.ones(len(d), bool), fee)
        for rule in ETF if a is None else COIN:
            key = sym + "/" + rule
            cid = sha256(f"{PIN}/{key}/{label}".encode()).hexdigest()
            ledger.admit(cid)
            start = process_time()
            r = clock(a, b, c, fee) if rule == "clock" else daily(o, c, positions(d, rule), fee)
            cell = evaluate(d, r, bench, 252 if a is None else 365)
            if rule == "clock":
                cell.update(missed=int(np.isnan(a[:, 0]).sum()),
                            fallback=int((np.isfinite(a[:, 0]) & np.isnan(b[:, 0])).sum()))
            rec = TrialRecord(cid, TrialState.SCREENED, cpu_seconds=process_time()-start)
            ledger.update(rec)
            cell.update(id=cid, state=rec.state.value, seconds=rec.cpu_seconds)
            rows.setdefault(key, {})[label] = cell
    if len(rows) != 36 or ledger.summary()["cells_counted_in_denominator"] != 108:
        raise ValueError("ledger mismatch")
    data = dict(pin=PIN, hashes=hashes, rows=rows, stats=judge(rows), ledger=ledger.summary(), den=DEN)
    with checked(folder/"ledger.json").open("x") as f:
        json.dump(data, f, allow_nan=False, default=lambda x: x.item(), indent=2)


if __name__ == "__main__":
    run()
