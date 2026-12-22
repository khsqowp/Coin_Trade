#!/usr/bin/env python3
"""A3 data prep (PREREG_COIN_L1_A3_20261223 section 1). Reads months 2020-01..2023-10 (BTC spot 2019-01..2023-10 for regime only).
Usage: A3_prep.py OUTDIR. Writes OUTDIR/A3_<SYM>.npz and OUTDIR/A3_qa.json. No month >= 2023-11 is opened."""
import json, os, sys
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = "/home/noroot/CODE/Coin_Trade/trading_data/external/crypto/binance"
DAY = 86400000
T0 = int(pd.Timestamp("2020-01-01", tz="UTC").value // 10**6)
T_END = int(pd.Timestamp("2023-11-01", tz="UTC").value // 10**6)  # exclusive
NDAYS = (T_END - T0) // DAY  # 1400 days, 2020-01-01..2023-10-31
REG_T0 = int(pd.Timestamp("2019-01-01", tz="UTC").value // 10**6)
REG_N = (T_END - REG_T0) // DAY


def months(y, m, ey, em):
    out = []
    while (y, m) < (ey, em):
        out.append("%04d-%02d" % (y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def read(dirn, sym, mon, cols):
    p = os.path.join(ROOT, dirn, sym, mon + ".parquet")
    return pq.read_table(p, columns=cols).to_pandas()


def daily_bars(frames, t0, n):
    df = pd.concat(frames, ignore_index=True).sort_values("open_time")
    d = (df["open_time"].values - t0) // DAY
    g = pd.DataFrame({"d": d, "o": df["open"].values, "h": df["high"].values, "c": df["close"].values})
    agg = g.groupby("d").agg(o=("o", "first"), h=("h", "max"), c=("c", "last"), n=("o", "size"))
    out = {k: np.full(n, np.nan) for k in ("o", "h", "c")}
    out["n"] = np.zeros(n, int)
    idx = agg.index.values
    keep = (idx >= 0) & (idx < n)
    idx = idx[keep]
    for k in ("o", "h", "c"):
        out[k][idx] = agg[k].values[keep]
    out["n"][idx] = agg["n"].values[keep]
    return out


def build(sym, mons):
    spot, perp, mark = [], [], []
    perp_all = None
    for mon in mons:
        spot.append(read("spot_klines_1m", sym, mon, ["open_time", "open", "high", "close"]))
        perp.append(read("um_klines_1m", sym, mon, ["open_time", "open", "high", "close"]))
        mark.append(read("um_markPriceKlines_1m", sym, mon, ["open_time", "open"]))
    perp_all = list(perp)
    S = daily_bars(spot, T0, NDAYS)
    P = daily_bars(perp, T0, NDAYS)
    mk = pd.concat(mark, ignore_index=True)
    mk_map = dict(zip(mk["open_time"].values.tolist(), mk["open"].values.tolist()))
    fr = pd.concat([read("um_fundingRate", sym, mon, ["calc_time", "last_funding_rate"]) for mon in mons], ignore_index=True)
    fr = fr[(fr["calc_time"] >= T0) & (fr["calc_time"] < T_END)].sort_values("calc_time")
    # calc_time carries a few-ms offset (e.g. 00:00:00.002); the settlement is the nearest minute
    st_t = ((fr["calc_time"].values.astype(np.int64) + 30000) // 60000) * 60000
    st_r = fr["last_funding_rate"].values.astype(float)
    pk = pd.concat(perp_all, ignore_index=True)
    pk_map = dict(zip(pk["open_time"].values.tolist(), pk["open"].values.tolist()))
    st_m = np.array([mk_map.get(int(t), pk_map.get(int(t), np.nan)) for t in st_t])
    mark_fallback = int(sum(1 for t in st_t if int(t) not in mk_map))
    hours = sorted(set(int((t - T0) % DAY // 3600000) for t in st_t))
    per_day = np.bincount(((st_t - T0) // DAY).astype(int), minlength=NDAYS)
    qa = dict(
        symbol=sym,
        spot_minutes_missing=int(NDAYS * 1440 - S["n"].sum()),
        perp_minutes_missing=int(NDAYS * 1440 - P["n"].sum()),
        mark_settlement_minutes_missing=int(np.isnan(st_m).sum()),
        mark_fallback_to_perp_open_minute=mark_fallback,
        settlements=int(len(st_t)),
        settlement_hours_utc=hours,
        days_with_3_settlements=int((per_day == 3).sum()),
        days_total=NDAYS,
        days_missing_perp_bar=int((P["n"] == 0).sum()),
        days_missing_spot_bar=int((S["n"] == 0).sum()),
    )
    return dict(S_o=S["o"], S_h=S["h"], S_c=S["c"], S_n=S["n"], P_o=P["o"], P_h=P["h"], P_c=P["c"], P_n=P["n"],
                st_t=st_t, st_r=st_r, st_m=st_m), qa


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    mons = months(2020, 1, 2023, 11)
    assert mons[0] == "2020-01" and mons[-1] == "2023-10", (mons[0], mons[-1])
    qa_all = {}
    for sym in ("BTCUSDT", "ETHUSDT"):
        arrs, qa = build(sym, mons)
        np.savez(os.path.join(out, "A3_%s.npz" % sym), **arrs)
        qa_all[sym] = qa
    rmons = months(2019, 1, 2023, 11)
    rs = [read("spot_klines_1m", "BTCUSDT", mon, ["open_time", "open", "high", "close"]) for mon in rmons]
    reg = daily_bars(rs, REG_T0, REG_N)
    np.savez(os.path.join(out, "A3_btc_regime.npz"), c=reg["c"], n=reg["n"])
    qa_all["regime_btc_spot_days_missing"] = int((reg["n"] == 0).sum())
    d1 = np.load("/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/input/d1_daily_panels_20261206.npz", allow_pickle=True)
    um = [str(s) for s in d1["um_symbols"]]
    j = um.index("BTCUSDT")
    d1_days = (d1["um_index_ms"][:1095] - T0) // DAY
    d1_close = d1["um_closes"][:1095, j]
    d1_fund = d1["um_funding"][:1095, j]
    b = np.load(os.path.join(out, "A3_BTCUSDT.npz"))
    my_close = b["P_c"][d1_days]
    st_day = ((b["st_t"] - T0) // DAY).astype(int)
    my_fund = np.bincount(st_day, weights=b["st_r"], minlength=NDAYS)[d1_days]
    rel_close = float(np.nanmax(np.abs(my_close - d1_close) / np.abs(d1_close)))
    abs_fund = float(np.nanmax(np.abs(my_fund - d1_fund)))
    qa_all["d1_crosscheck"] = dict(max_rel_close_diff=rel_close, max_abs_funding_sum_diff=abs_fund,
                                   pass_1e8=bool(rel_close < 1e-8 and abs_fund < 1e-8))
    qa_all["window"] = dict(trade_start="2020-07-01", data_start="2020-01-01", data_end="2023-10-31", months="2020-01..2023-10")
    json.dump(qa_all, open(os.path.join(out, "A3_qa.json"), "w"), indent=1)
    print(json.dumps(qa_all, indent=1))


if __name__ == "__main__":
    main()
