"""T1 bars stage, streaming: per symbol, pass 1 reads trade_id only (cross-file duplicates, id gaps),
pass 2 reads one hour file at a time, dedupes, and builds per-bucket partials that are merged exactly."""
import json, pathlib, sys
import numpy as np
import pyarrow as pa, pyarrow.parquet as pq
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import t1_fast_bars as F

SILENT = F.SILENT_MS

def partial(ts, tid, p, q, bim, w):
    b = ts // w
    starts = np.flatnonzero(np.r_[True, b[1:] != b[:-1]])
    ends = np.r_[starts[1:], len(b)]
    return dict(b=b[starts], n=ends - starts, vol=np.add.reduceat(q, starts), pv=np.add.reduceat(p * q, starts),
                buy=np.add.reduceat(np.where(bim, 0.0, q), starts), sell=np.add.reduceat(np.where(bim, q, 0.0), starts),
                hi=np.maximum.reduceat(p, starts), lo=np.minimum.reduceat(p, starts),
                fts=ts[starts], fp=p[starts], lts=ts[ends - 1], lp=p[ends - 1])

def merge(parts, w, sym):
    c = {k: np.concatenate([x[k] for x in parts]) for k in parts[0]}
    o1 = np.lexsort((c["fts"], c["b"]))
    o2 = np.lexsort((c["lts"], c["b"]))
    bs = c["b"][o1]
    starts = np.flatnonzero(np.r_[True, bs[1:] != bs[:-1]])
    ends = np.r_[starts[1:], len(bs)]
    vol = np.add.reduceat(c["vol"][o1], starts)
    pv = np.add.reduceat(c["pv"][o1], starts)
    n = len(starts)
    return pa.table({"symbol": pa.array([sym] * n), "bar_open_ms": bs[starts] * w, "bar_close_ms": bs[starts] * w + w,
        "open": c["fp"][o1][starts], "high": np.maximum.reduceat(c["hi"][o1], starts), "low": np.minimum.reduceat(c["lo"][o1], starts),
        "close": c["lp"][o2][ends - 1], "volume": vol,
        "taker_buy_vol": np.add.reduceat(c["buy"][o1], starts), "taker_sell_vol": np.add.reduceat(c["sell"][o1], starts),
        "n_trades": np.add.reduceat(c["n"][o1], starts),
        "vwap": np.where(vol > 0, pv / np.where(vol > 0, vol, 1.0), np.nan),
        "first_trade_ms": c["fts"][o1][starts], "last_trade_ms": c["lts"][o2][ends - 1]})

def bars_task(task):
    cat, sym = task
    files = sorted((F.FAST / cat / f"symbol={sym}").glob("*.parquet"))
    counts = [pq.ParquetFile(f).metadata.num_rows for f in files]
    n = sum(counts)
    tid_all = np.empty(n, np.int64)
    off = 0
    for f, k in zip(files, counts):
        tid_all[off:off + k] = pq.read_table(f, columns=["trade_id"])["trade_id"].to_numpy()
        off += k
    tid_all.sort()
    eq = tid_all[1:] == tid_all[:-1]
    D = np.unique(tid_all[1:][eq])
    cross = int(eq.sum())
    del eq
    gap_ev = gap_missing = 0
    B = 10_000_000
    for i in range(0, n - 1, B):
        d = np.diff(tid_all[i:min(i + B + 1, n)])
        big = d[d > 1]
        gap_ev += len(big)
        gap_missing += int((big - 1).sum())
    tid_min, tid_max = int(tid_all[0]), int(tid_all[-1])
    del tid_all
    seen = set()
    ooo_id = ooo_ts = kept = out_win = 0
    qty_sum = 0.0
    pmin, pmax = float("inf"), float("-inf")
    first_ms = last_ms = None
    prev_tid = prev_ts = prev_last = None
    sg = []
    p1, p60 = [], []
    for f in files:
        t = pq.read_table(f, columns=["trade_ts", "trade_id", "price", "quantity", "bim"])
        ts = t["trade_ts"].to_numpy(); tid = t["trade_id"].to_numpy()
        p = t["price"].to_numpy(); q = t["quantity"].to_numpy(); bim = t["bim"].to_numpy().astype(bool)
        del t
        if len(tid) == 0:
            continue
        if prev_tid is not None:
            ooo_id += int((np.diff(np.r_[prev_tid, tid]) < 0).sum())
            ooo_ts += int((np.diff(np.r_[prev_ts, ts]) < 0).sum())
        else:
            ooo_id += int((np.diff(tid) < 0).sum())
            ooo_ts += int((np.diff(ts) < 0).sum())
        prev_tid, prev_ts = tid[-1], ts[-1]
        m = np.isin(tid, D)
        if m.any():
            drop = np.zeros(len(tid), bool)
            for j in np.flatnonzero(m):
                key = int(tid[j])
                if key in seen:
                    drop[j] = True
                else:
                    seen.add(key)
            keep = ~drop
            ts, tid, p, q, bim = ts[keep], tid[keep], p[keep], q[keep], bim[keep]
        win = (ts >= F.WIN_START) & (ts < F.WIN_END)
        out_win += int((~win).sum())
        ts, tid, p, q, bim = ts[win], tid[win], p[win], q[win], bim[win]
        if len(tid) == 0:
            continue
        o = np.lexsort((tid, ts))
        ts, tid, p, q, bim = ts[o], tid[o], p[o], q[o], bim[o]
        if prev_last is not None and ts[0] - prev_last > SILENT:
            sg.append({"from_ms": int(prev_last), "to_ms": int(ts[0]), "gap_s": round((int(ts[0]) - int(prev_last)) / 1000, 3)})
        dts = np.diff(ts)
        for i in np.flatnonzero(dts > SILENT):
            sg.append({"from_ms": int(ts[i]), "to_ms": int(ts[i + 1]), "gap_s": round(float(dts[i]) / 1000, 3)})
        prev_last = int(ts[-1])
        kept += len(ts)
        qty_sum += float(q.sum())
        pmin, pmax = min(pmin, float(p.min())), max(pmax, float(p.max()))
        first_ms = int(ts[0]) if first_ms is None else min(first_ms, int(ts[0]))
        last_ms = int(ts[-1]) if last_ms is None else max(last_ms, int(ts[-1]))
        p1.append(partial(ts, tid, p, q, bim, 1000))
        p60.append(partial(ts, tid, p, q, bim, 60000))
        F.drop_cache(f)
    op = F.FAST / "out" / cat
    op.mkdir(parents=True, exist_ok=True)
    pq.write_table(merge(p1, 1000, sym), op / f"1s_{sym}.parquet", **F.ZSTD)
    pq.write_table(merge(p60, 60000, sym), op / f"1m_{sym}.parquet", **F.ZSTD)
    st = dict(symbol=sym, category=cat, rows_file_order=n, cross_file_dup_dropped=cross, rows=kept,
              ooo_trade_id=ooo_id, ooo_trade_ts=ooo_ts, outside_window_dropped=out_win, first_ms=first_ms, last_ms=last_ms,
              lead_gap_s=round((first_ms - F.WIN_START) / 1000, 3), trail_gap_s=round((F.WIN_END - last_ms) / 1000, 3),
              silent_gap_count=len(sg), silent_gap_total_s=round(sum(x["gap_s"] for x in sg), 3), silent_gaps=sg,
              trade_id_min=tid_min, trade_id_max=tid_max, trade_id_gap_events=gap_ev, trade_id_missing=gap_missing,
              qty_sum=qty_sum, price_min=pmin, price_max=pmax)
    (op / f"stats_{sym}.json").write_text(json.dumps(st) + "\n")
    return sym
