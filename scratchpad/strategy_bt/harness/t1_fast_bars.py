#!/usr/bin/env python3
"""T1 fast path. Stages: hour (pyarrow C++ JSON reader per archive hour file -> deduped slim parquet per symbol,
funding events), bars (per category and symbol: exact 1s/1m bars and gap stats), final (concat, funding grid, gaps.json).
Rules follow tick/convert.py: keep first occurrence of (symbol, trade_id) in file order; price/quantity from JSON float must equal *_raw."""
import csv, datetime as dt, gc, json, os, pathlib, sys
from multiprocessing import Pool
import numpy as np
import pyarrow as pa, pyarrow.compute as pc, pyarrow.json as pj, pyarrow.parquet as pq

TD = pathlib.Path(os.environ["TRADING_DATA_DIR"])
ARCH = pathlib.Path("/mnt/hdd2tb/tick_archive")
OUT = TD / os.environ.get("T1_OUT_DIR", "tick_bars_20261216")
FAST = OUT / "fast"
UTC = dt.timezone.utc
START = dt.date.fromisoformat(os.environ.get("T1_START", "2026-10-28"))
END = dt.date.fromisoformat(os.environ.get("T1_END", "2026-12-15"))
DAYS = [(START + dt.timedelta(days=i)).isoformat() for i in range((END - START).days + 1)]
WIN_START = int(dt.datetime.combine(START, dt.time(), tzinfo=UTC).timestamp()) * 1000
WIN_END = int(dt.datetime.combine(END + dt.timedelta(days=1), dt.time(), tzinfo=UTC).timestamp()) * 1000
SILENT_MS = 60_000
TRADE_CATS = ("crypto_spot", "crypto_perp")
ZSTD = dict(compression="zstd", compression_level=6)
TRADE_SCHEMA = pa.schema([("symbol", pa.string()), ("ts", pa.string()), ("exchange_event_ts", pa.int64()),
    ("trade_ts", pa.int64()), ("trade_id", pa.int64()), ("price", pa.float64()), ("price_raw", pa.string()),
    ("quantity", pa.float64()), ("quantity_raw", pa.string()), ("buyer_is_maker", pa.bool_())])
FUND_SCHEMA = pa.schema([("symbol", pa.string()), ("ts", pa.string()), ("exchange_event_ts", pa.int64()),
    ("next_funding_ts", pa.int64()), ("mark_price", pa.float64()), ("mark_price_raw", pa.string()),
    ("funding_rate", pa.float64()), ("funding_rate_raw", pa.string())])

def drop_cache(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    finally:
        os.close(fd)

def load(fp, cat):
    sch = FUND_SCHEMA if cat == "crypto_funding" else TRADE_SCHEMA
    try:
        return pj.read_json(fp, parse_options=pj.ParseOptions(explicit_schema=sch, unexpected_field_behavior="ignore")), 0
    except pa.ArrowInvalid:
        rows, bad = [], 0
        with fp.open("rb") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    bad += 1
        return pa.Table.from_pylist(rows, schema=sch), bad

def mismatches(raw, num):
    try:
        r = pc.cast(raw, pa.float64())
    except Exception:
        return len(raw)
    return int(pc.sum(pc.cast(pc.not_equal(r, num), pa.int64())).as_py() or 0)

def hour_task(task):
    cat, day, hh = task
    y, m, d = (int(x) for x in day.split("-"))
    fp = ARCH / f"{y:04d}" / f"{m:02d}" / f"{d:02d}" / f"{hh:02d}" / f"{cat}.jsonl"
    rec = dict(category=cat, date=day, hh=hh)
    if not fp.exists():
        return dict(rec, missing=True)
    t, bad = load(fp, cat)
    h0 = int(dt.datetime(y, m, d, hh, tzinfo=UTC).timestamp()) * 1000
    fo = (DAYS.index(day) * 24 + hh)
    rec.update(missing=False, lines=t.num_rows + bad, bad=bad)
    if cat == "crypto_funding":
        ts_us = pc.cast(pc.cast(t["ts"], pa.timestamp("us", tz="UTC")), pa.int64())
        rec.update(mismatch_mark=mismatches(t["mark_price_raw"], t["mark_price"]),
                   mismatch_rate=mismatches(t["funding_rate_raw"], t["funding_rate"]))
        ev = pa.table({"symbol": t["symbol"], "ts": ts_us, "exchange_event_ts": t["exchange_event_ts"],
                       "mark_price": t["mark_price"], "funding_rate": t["funding_rate"], "next_funding_ts": t["next_funding_ts"]})
        for sym in sorted(set(ev["symbol"].to_pylist())):
            part = ev.filter(pc.equal(ev["symbol"], sym))
            p = FAST / cat / f"symbol={sym}"
            p.mkdir(parents=True, exist_ok=True)
            pq.write_table(part, p / f"{day}_{hh:02d}.parquet", **ZSTD)
        rec["kept"] = t.num_rows
    else:
        rec.update(mismatch_price=mismatches(t["price_raw"], t["price"]), mismatch_qty=mismatches(t["quantity_raw"], t["quantity"]))
        t = t.append_column("seq", pa.array(np.arange(t.num_rows, dtype=np.int64)))
        s = t.sort_by([("symbol", "ascending"), ("trade_id", "ascending"), ("seq", "ascending")])
        sym_a = s["symbol"].to_numpy(zero_copy_only=False)
        tid = s["trade_id"].to_numpy()
        dup = np.zeros(len(tid), bool)
        dup[1:] = (sym_a[1:] == sym_a[:-1]) & (tid[1:] == tid[:-1])
        pr, qt, tt, bm = (s[k].to_numpy() for k in ("price", "quantity", "trade_ts", "buyer_is_maker"))
        conf = np.zeros(len(tid), bool)
        conf[1:] = dup[1:] & ((pr[1:] != pr[:-1]) | (qt[1:] != qt[:-1]) | (tt[1:] != tt[:-1]) | (bm[1:] != bm[:-1]))
        kept = s.filter(pa.array(~dup)).sort_by("seq")
        ktt = kept["trade_ts"].to_numpy()
        rec.update(dup=int(dup.sum()), dup_conflict=int(conf.sum()), kept=kept.num_rows,
                   out_of_hour=int(((ktt < h0) | (ktt >= h0 + 3_600_000)).sum()),
                   qty_sum=float(np.sum(kept["quantity"].to_numpy())), price_min=float(np.min(kept["price"].to_numpy())) if kept.num_rows else None,
                   price_max=float(np.max(kept["price"].to_numpy())) if kept.num_rows else None)
        slim = pa.table({"trade_ts": kept["trade_ts"], "trade_id": kept["trade_id"], "price": kept["price"],
                         "quantity": kept["quantity"], "bim": kept["buyer_is_maker"], "fo": pa.array(np.full(kept.num_rows, fo, np.int64)),
                         "seq": kept["seq"]})
        syms = kept["symbol"].to_numpy(zero_copy_only=False)
        for sym in sorted(set(syms.tolist())):
            p = FAST / cat / f"symbol={sym}"
            p.mkdir(parents=True, exist_ok=True)
            pq.write_table(slim.filter(pa.array(syms == sym)), p / f"{day}_{hh:02d}.parquet", **ZSTD)
    drop_cache(fp)
    return rec

def bars(ts, p, q, bim, width, sym):
    b = ts // width
    starts = np.flatnonzero(np.r_[True, b[1:] != b[:-1]])
    ends = np.r_[starts[1:], len(b)]
    vol = np.add.reduceat(q, starts)
    pv = np.add.reduceat(p * q, starts)
    n = len(starts)
    return pa.table({"symbol": pa.array([sym] * n), "bar_open_ms": b[starts] * width, "bar_close_ms": b[starts] * width + width,
        "open": p[starts], "high": np.maximum.reduceat(p, starts), "low": np.minimum.reduceat(p, starts), "close": p[ends - 1],
        "volume": vol, "taker_buy_vol": np.add.reduceat(np.where(bim, 0.0, q), starts),
        "taker_sell_vol": np.add.reduceat(np.where(bim, q, 0.0), starts), "n_trades": ends - starts,
        "vwap": np.where(vol > 0, pv / np.where(vol > 0, vol, 1.0), np.nan),
        "first_trade_ms": ts[starts], "last_trade_ms": ts[ends - 1]})

def gap_list(ts_ms):
    dts = np.diff(ts_ms)
    return [{"from_ms": int(ts_ms[i]), "to_ms": int(ts_ms[i + 1]), "gap_s": round(float(dts[i]) / 1000, 3)} for i in np.flatnonzero(dts > SILENT_MS)]

def bars_task(task):
    cat, sym = task
    files = sorted((FAST / cat / f"symbol={sym}").glob("*.parquet"))
    n = sum(pq.ParquetFile(f).metadata.num_rows for f in files)
    ts, tid, p, q, bim = np.empty(n, np.int64), np.empty(n, np.int64), np.empty(n, np.float64), np.empty(n, np.float64), np.empty(n, bool)
    off = 0
    for f in files:
        t = pq.read_table(f)
        k = t.num_rows
        ts[off:off + k] = t["trade_ts"].to_numpy()
        tid[off:off + k] = t["trade_id"].to_numpy()
        p[off:off + k] = t["price"].to_numpy()
        q[off:off + k] = t["quantity"].to_numpy()
        bim[off:off + k] = t["bim"].to_numpy().astype(bool)
        off += k
        del t
    st = dict(symbol=sym, category=cat, rows_file_order=len(ts), ooo_trade_id=int((np.diff(tid) < 0).sum()),
              ooo_trade_ts=int((np.diff(ts) < 0).sum()))
    _, first = np.unique(tid, return_index=True)
    keep = np.sort(first)
    del first
    st["cross_file_dup_dropped"] = n - len(keep)
    ts = ts[keep]; tid = tid[keep]; p = p[keep]; q = q[keep]; bim = bim[keep]
    del keep
    o = np.lexsort((tid, ts))
    ts = ts[o]; tid = tid[o]; p = p[o]; q = q[o]; bim = bim[o]
    del o
    sg = gap_list(ts)
    ids = np.sort(tid)
    did = np.diff(ids)
    st.update(rows=len(ts), first_ms=int(ts[0]), last_ms=int(ts[-1]), lead_gap_s=round((int(ts[0]) - WIN_START) / 1000, 3),
              trail_gap_s=round((WIN_END - int(ts[-1])) / 1000, 3), silent_gap_count=len(sg),
              silent_gap_total_s=round(sum(x["gap_s"] for x in sg), 3), silent_gaps=sg,
              trade_id_min=int(ids[0]), trade_id_max=int(ids[-1]), trade_id_gap_events=int((did > 1).sum()),
              trade_id_missing=int((did[did > 1] - 1).sum()), qty_sum=float(q.sum()), price_min=float(p.min()), price_max=float(p.max()))
    op = FAST / "out" / cat
    op.mkdir(parents=True, exist_ok=True)
    pq.write_table(bars(ts, p, q, bim, 1000, sym), op / f"1s_{sym}.parquet", **ZSTD)
    pq.write_table(bars(ts, p, q, bim, 60000, sym), op / f"1m_{sym}.parquet", **ZSTD)
    (op / f"stats_{sym}.json").write_text(json.dumps(st) + "\n")
    return sym

def final():
    bdir = OUT / "bars"
    fd = OUT / "funding"
    for d in ((bdir / "1s"), (bdir / "1m"), fd, OUT / "gaps"):
        d.mkdir(parents=True, exist_ok=True)
    stats = {}
    for cat in TRADE_CATS:
        for w, name in ((1000, "1s"), (60000, "1m")):
            tabs = [pq.read_table(f) for f in sorted((FAST / "out" / cat).glob(f"{name}_*.parquet"))]
            pq.write_table(pa.concat_tables(tabs), bdir / name / f"{cat}.parquet", **ZSTD)
        stats[cat] = {json.loads(f.read_text())["symbol"]: json.loads(f.read_text()) for f in sorted((FAST / "out" / cat).glob("stats_*.json"))}
    grids, evs, fst = [], [], {}
    for sym_dir in sorted((FAST / "crypto_funding").glob("symbol=*")):
        sym = sym_dir.name.split("=", 1)[1]
        e = pa.concat_tables([pq.read_table(f) for f in sorted(sym_dir.glob("*.parquet"))])
        e = e.sort_by("ts")
        evs.append(e)
        rc = e["ts"].to_numpy()
        ex = e["exchange_event_ts"].to_numpy()
        fst[sym] = dict(rows=e.num_rows, first_us=int(rc[0]), last_us=int(rc[-1]), silent_gap_count=len(gap_list(rc // 1000)))
        n = (WIN_END - WIN_START) // 60000
        close_ms = WIN_START + 60000 * (np.arange(n, dtype=np.int64) + 1)
        idx = np.searchsorted(rc, close_ms * 1000, side="left") - 1
        ok = idx >= 0
        j = np.where(ok, idx, 0)
        def take(col):
            return pa.array(e[col].to_numpy()[j], mask=~ok)
        grids.append(pa.table({"symbol": pa.array([sym] * n), "minute_open_ms": close_ms - 60000, "minute_close_ms": close_ms,
            "last_mark_price": take("mark_price"), "last_funding_rate": take("funding_rate"), "last_next_funding_ts_ms": take("next_funding_ts"),
            "known_receipt_ts_us": take("ts"), "known_exchange_event_ts_ms": take("exchange_event_ts"),
            "age_ms_at_close": pa.array(close_ms - rc[j] // 1000, mask=~ok)}))
    pq.write_table(pa.concat_tables(evs), fd / "funding_events.parquet", **ZSTD)
    pq.write_table(pa.concat_tables(grids), fd / "funding_minute_grid.parquet", **ZSTD)
    gaps = {"window_utc": {"start": START.isoformat() + "T00:00:00Z", "end_exclusive": (END + dt.timedelta(days=1)).isoformat() + "T00:00:00Z"},
            "excluded": os.environ.get("T1_NOTE", "2026-12-16 00:00-01:00 UTC hour is live (being written) and excluded"),
            "silent_threshold_s": SILENT_MS / 1000, "trade_streams": stats, "funding_streams": fst}
    (OUT / "gaps" / "gaps.json").write_text(json.dumps(gaps) + "\n")
    print("FINAL DONE", flush=True)

def main():
    stage = sys.argv[1]
    FAST.mkdir(parents=True, exist_ok=True)
    if stage == "hour":
        done = set()
        logp = FAST / "hour_stats.jsonl"
        if logp.exists():
            for line in logp.read_text().splitlines():
                r = json.loads(line)
                done.add((r["category"], r["date"], r["hh"]))
        tasks = [(cat, day, hh) for day in DAYS for hh in range(24) for cat in TRADE_CATS + ("crypto_funding",) if (cat, day, hh) not in done]
        print("resume: skipping", len(done), "remaining", len(tasks), flush=True)
        with Pool(2) as pool, logp.open("a") as log:
            for i, r in enumerate(pool.imap_unordered(hour_task, tasks, chunksize=4)):
                log.write(json.dumps(r) + "\n")
                log.flush()
                if i % 100 == 0:
                    log.flush()
                    print("hour", i, len(tasks), flush=True)
    elif stage == "bars":
        tasks = [(cat, sym) for cat in TRADE_CATS for sym in sorted(p.name.split("=", 1)[1] for p in (FAST / TRADE_CATS[0]).glob("symbol=*"))]
        with Pool(1, maxtasksperchild=1) as pool:
            for s in pool.imap_unordered(bars_task, tasks):
                print("bars", s, flush=True)
    elif stage == "final":
        final()

if __name__ == "__main__":
    main()
