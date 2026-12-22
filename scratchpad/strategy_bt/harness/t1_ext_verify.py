"""T1 extension verification (2026-12-16..2026-12-21 UTC). Checks only; writes nothing except the JSON report to stdout.
Run: TRADING_DATA_DIR=... .venv/bin/python -I t1_ext_verify.py"""
import datetime as dt, json, os, pathlib
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

TD = pathlib.Path(os.environ["TRADING_DATA_DIR"])
OLD = TD / "tick_bars_20261216"
EXT = TD / "tick_bars_20261222"
ARCH = pathlib.Path("/mnt/hdd2tb/tick_archive")
UTC = dt.timezone.utc
WS = int(dt.datetime(2026, 12, 16, tzinfo=UTC).timestamp()) * 1000
WE = int(dt.datetime(2026, 12, 22, tzinfo=UTC).timestamp()) * 1000
MIN = 60000
CATS = ["crypto_spot", "crypto_perp"]
SAMPLE = ("crypto_spot", "BTC", "2026-12-18")
rep = {"checks": {}, "fail": []}


def chk(name, ok, **info):
    rep["checks"][name] = dict(ok=bool(ok), **info)
    if not ok:
        rep["fail"].append(name)


for cat in CATS:
    e = pq.read_table(EXT / "bars" / "1m" / f"{cat}.parquet").to_pandas()
    o = pq.read_table(OLD / "bars" / "1m" / f"{cat}.parquet", columns=["symbol", "bar_open_ms"]).to_pandas()
    # timestamps and window
    chk(f"{cat}.minute_aligned", (e.bar_open_ms % MIN == 0).all() and (e.bar_close_ms == e.bar_open_ms + MIN).all())
    chk(f"{cat}.in_window", ((e.bar_open_ms >= WS) & (e.bar_open_ms < WE)).all(), min=int(e.bar_open_ms.min()), max=int(e.bar_open_ms.max()))
    # no look-ahead: trades inside the bar's own minute
    chk(f"{cat}.trades_inside_bar", ((e.first_trade_ms >= e.bar_open_ms) & (e.last_trade_ms < e.bar_close_ms)).all())
    # no duplicate minutes
    dup = int(e.duplicated(["symbol", "bar_open_ms"]).sum())
    chk(f"{cat}.no_dup_minutes", dup == 0, duplicates=dup)
    # OHLC sanity
    ohlc = ((e.high >= e[["open", "close"]].max(axis=1) - 1e-12) & (e.low <= e[["open", "close"]].min(axis=1) + 1e-12)).all()
    chk(f"{cat}.ohlc_sane", ohlc and (e.n_trades > 0).all())
    # boundary with old package
    old_last = o.groupby("symbol").bar_open_ms.max()
    new_first = e.groupby("symbol").bar_open_ms.min()
    overlap = int(pd.merge(o[["symbol", "bar_open_ms"]], e[["symbol", "bar_open_ms"]]).shape[0])
    chk(f"{cat}.boundary_no_overlap_with_old", overlap == 0, overlap_minutes=overlap)
    rep.setdefault("boundary", {})[cat] = {
        s: {"old_last_bar": dt.datetime.fromtimestamp(old_last[s] / 1000, UTC).isoformat(),
            "ext_first_bar": dt.datetime.fromtimestamp(new_first[s] / 1000, UTC).isoformat(),
            "gap_minutes": int((new_first[s] - old_last[s]) // MIN - 1)} for s in sorted(new_first.index)}
    # per-day counts
    e["day"] = pd.to_datetime(e.bar_open_ms, unit="ms", utc=True).dt.strftime("%Y-%m-%d")
    cnt = e.groupby(["symbol", "day"]).size().unstack("day").fillna(0).astype(int)
    rep.setdefault("rows_per_day", {})[cat] = cnt.to_dict(orient="index")
    rep.setdefault("rows_total", {})[cat] = int(len(e))
    # sampled-day parity vs direct recomputation from raw archive hour files
    if cat == SAMPLE[0]:
        sym, day = SAMPLE[1], SAMPLE[2]
        frames = []
        for hh in range(24):
            fp = ARCH / day[:4] / day[5:7] / day[8:10] / f"{hh:02d}" / f"{cat}.jsonl"
            with fp.open() as f:
                for seq, line in enumerate(f):
                    r = json.loads(line)
                    if r["symbol"] == sym:
                        frames.append((r["trade_id"], len(frames), r["trade_ts"], r["price"], r["quantity"], r["buyer_is_maker"]))
        raw = pd.DataFrame(frames, columns=["trade_id", "seq", "trade_ts", "price", "quantity", "bim"])
        raw = raw.drop_duplicates("trade_id", keep="first")
        d0 = int(dt.datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp()) * 1000
        raw = raw[(raw.trade_ts >= d0) & (raw.trade_ts < d0 + 86400000)].sort_values(["trade_ts", "trade_id"])
        raw["bar"] = raw.trade_ts // MIN * MIN
        raw["taker_buy"] = np.where(raw.bim, 0.0, raw.quantity)
        raw["taker_sell"] = np.where(raw.bim, raw.quantity, 0.0)
        raw["pv"] = raw.price * raw.quantity
        g = raw.groupby("bar")
        ref = pd.DataFrame({"open": g.price.first(), "high": g.price.max(), "low": g.price.min(), "close": g.price.last(),
                            "volume": g.quantity.sum(), "taker_buy_vol": g.taker_buy.sum(), "taker_sell_vol": g.taker_sell.sum(),
                            "n_trades": g.size(), "pv": g.pv.sum()})
        got = e[(e.symbol == sym) & (e.day == day)].set_index("bar_open_ms").sort_index()
        ref.index.name = "bar_open_ms"
        cols = ["open", "high", "low", "close", "volume", "taker_buy_vol", "taker_sell_vol", "n_trades"]
        same_idx = list(ref.index) == list(got.index)
        diffs = {}
        for c in cols:
            a, b = ref[c].to_numpy(float), got[c].to_numpy(float)
            diffs[c] = float(np.max(np.abs(a - b) / np.maximum(np.abs(a), 1e-300))) if same_idx else None
        ok = same_idx and all(v is not None and v <= 1e-9 for v in diffs.values())
        chk("parity_sample_day", ok, symbol=sym, day=day, bars_recomputed=len(ref), bars_ext=len(got),
            same_minute_set=same_idx, max_rel_diff=diffs)
        # pre-window trades in extension hour files (stamped before 2026-12-16) are excluded from bars: count them
        pre = 0
        for hh in range(24):
            fp = ARCH / "2026/12/16" / f"{hh:02d}" / f"{cat}.jsonl"
            if not fp.exists():
                continue
            with fp.open() as f:
                for line in f:
                    r = json.loads(line)
                    if r["symbol"] == sym and r["trade_ts"] < WS:
                        pre += 1
        rep["pre_window_trades_in_first_ext_day_files_BTC_spot"] = pre

# funding
fe = pq.read_table(EXT / "funding" / "funding_events.parquet").to_pandas()
fg = pq.read_table(EXT / "funding" / "funding_minute_grid.parquet").to_pandas()
n_min = (WE - WS) // MIN
chk("funding_grid_rows", len(fg) == n_min * fe.symbol.nunique(), rows=len(fg), expected=n_min * fe.symbol.nunique())
chk("funding_grid_no_lookahead", ((fg.known_receipt_ts_us.isna()) | (fg.known_receipt_ts_us <= fg.minute_close_ms * 1000)).all())
chk("funding_grid_age_nonneg", ((fg.age_ms_at_close.isna()) | (fg.age_ms_at_close >= 0)).all())
rep["funding"] = {
    "events_total": int(len(fe)),
    "events_per_symbol": fe.groupby("symbol").size().to_dict(),
    "events_per_symbol_per_day": fe.assign(day=pd.to_datetime(fe.ts, unit="us", utc=True).dt.strftime("%Y-%m-%d"))
        .groupby(["symbol", "day"]).size().unstack("day").fillna(0).astype(int).to_dict(orient="index"),
    "grid_null_minutes_at_start": int(fg.last_mark_price.isna().sum()),
    "grid_null_minutes_by_symbol": fg[fg.last_mark_price.isna()].groupby("symbol").size().to_dict(),
}
# boundary funding: last old event vs first ext event
oe = pq.read_table(OLD / "funding" / "funding_events.parquet", columns=["symbol", "ts"]).to_pandas()
rep["funding"]["boundary_last_old_vs_first_ext_receipt_us"] = {
    s: {"old_last": int(oe[oe.symbol == s].ts.max()), "ext_first": int(fe[fe.symbol == s].ts.min())} for s in sorted(fe.symbol.unique())}

# archive hour coverage (file presence) over the window
miss = []
d = dt.date(2026, 12, 16)
while d <= dt.date(2026, 12, 21):
    for hh in range(24):
        for c in ["crypto_spot", "crypto_perp", "crypto_funding"]:
            if not (ARCH / f"{d:%Y/%m/%d}" / f"{hh:02d}" / f"{c}.jsonl").exists():
                miss.append(f"{d}T{hh:02d} {c}")
    d += dt.timedelta(days=1)
chk("archive_hours_complete_window", not miss, missing=miss)
print(json.dumps(rep, default=str, ensure_ascii=False, indent=1))
