"""Z71: KR price-only cross-sectional rules, TRAIN only. Prereg: z71_prereg.md (commit c7b3d55)."""
import json
import math
import os
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy import stats

START = pd.Timestamp("2010-01-04")
CUT = pd.Timestamp("2018-09-28")
DEC_FIRST = pd.Timestamp("2011-01-01")
DEC_LAST = pd.Timestamp("2018-08-31")
ROOT = "/home/noroot/CODE/Coin_Trade/trading_data"
COSTS = {"base": (0.00015, 0.0010, 0.0025), "stress": (0.00015, 0.0020, 0.0030)}
L_SCEN = {"D0": 0.0, "D1": -0.5, "D2": -1.0}
RULES = ("MOM12_1", "REV1", "LOWVOL", "HI52")
SHARES = {"decile": 0.10, "quintile": 0.20}
ERAS = {"E1": ("2011-01-01", "2013-12-31"), "E2": ("2014-01-01", "2016-06-30"), "E3": ("2016-07-01", "2018-08-31")}
CAPITAL = 1e9


def trade_cost(prev, new, cost="base"):
    bl, sl, tx = COSTS[cost]
    sells = sum(max(w - new.get(j, 0.0), 0.0) for j, w in prev.items())
    buys = sum(max(w - prev.get(j, 0.0), 0.0) for j, w in new.items())
    return sells * (bl + sl + tx) + buys * (bl + sl), buys


def event_adjust(rr, cat, scen):
    if scen != "D0" and cat == "distressed_or_unknown":
        return (1 + rr) * (1 + L_SCEN[scen]) - 1
    return rr


def signals(cdf):
    lr = np.log(cdf / cdf.shift(1))
    return {
        "MOM12_1": cdf.shift(21) / cdf.shift(252) - 1,
        "REV1": -(cdf / cdf.shift(21) - 1),
        "LOWVOL": -lr.rolling(60, min_periods=60).std(),
        "HI52": cdf / cdf.rolling(252, min_periods=252).max(),
    }


def categorize(frame):
    reason = frame.Reason.fillna("").astype(str)
    successor = pd.to_numeric(frame.ToSymbol, errors="coerce").gt(0)
    merger = reason.str.contains("합병|완전자회사화")
    distress = reason.str.contains("부도|잠식|회생|회사정리|화의|감사의견|의견거절|영업활동정지|파산|상장주식수 미달|시가총액 미달")
    voluntary = reason.str.contains("상장폐지\\s*신청|^신청에 의한 상장폐지|자진|만료|중도 환수|등록.{0,5}취소.{0,3}신청")
    return np.select([merger, distress, voluntary, successor],
                     ["merger", "distressed_or_unknown", "voluntary", "successor_only"],
                     default="distressed_or_unknown")


def read_parquet(name, columns, filters):
    real_root = os.path.realpath(ROOT)
    path = os.path.realpath(os.path.join(ROOT, "external", "equities", "kr", name + ".parquet"))
    if not path.startswith(real_root + os.sep):
        raise ValueError("path outside TRADING_DATA_DIR")
    return pq.read_table(path, columns=columns, filters=filters).to_pandas()


def build(exclude_delisted=False):
    frames = []
    for label in ("current", "delisted"):
        f = read_parquet("daily_stocks_" + label, ["code", "date", "open", "close", "volume"], [("date", "<=", CUT)])
        f["code"] = f.code.astype(str)
        f["src"] = label
        frames.append(f)
    px = pd.concat(frames, ignore_index=True)
    px["date"] = pd.to_datetime(px.date)
    px = px[px.date >= START].copy()
    if px.duplicated(["code", "date"]).any():
        raise ValueError("overlapping code/date rows")
    bad_bar_share = float((~((px.volume > 0) & (px.close > 0) & (px.open > 0))).mean())
    both = int((px.groupby("code").src.nunique() > 1).sum())
    dates = pd.DatetimeIndex(sorted(px.date.unique()))
    codes = pd.Index(sorted(px.code.unique()))

    def grid(col):
        return px.pivot(index="date", columns="code", values=col).reindex(index=dates, columns=codes).to_numpy(dtype=float)

    o, c, v = grid("open"), grid("close"), grid("volume")
    ok = (o > 0) & (c > 0) & (v > 0)
    cn = np.where(ok, c, np.nan)
    on = np.where(ok, o, np.nan)
    cdf = pd.DataFrame(cn, index=dates, columns=codes)
    okdf = pd.DataFrame(ok.astype(float), index=dates, columns=codes)
    tv = cdf * pd.DataFrame(np.where(ok, v, np.nan), index=dates, columns=codes)
    tvmean = tv.rolling(60, min_periods=40).mean().to_numpy()
    n_ok = okdf.rolling(60, min_periods=60).sum().to_numpy()
    elig = ok & (n_ok >= 40) & (cn >= 1000) & (tvmean >= 1e9)
    dl_set = set(px.loc[px.src.eq("delisted"), "code"])
    delisted_cols = np.array([c_ in dl_set for c_ in codes])
    if exclude_delisted:
        elig = elig & ~delisted_cols[None, :]
    sig = {k: x.to_numpy() for k, x in signals(cdf).items()}

    lst = read_parquet("listing_krx_delisted", ["Symbol", "DelistingDate", "Reason", "ToSymbol"],
                       [("DelistingDate", ">=", str(START.date())), ("DelistingDate", "<=", str(CUT.date()))])
    lst["Symbol"] = lst.Symbol.astype(str)
    lst["DelistingDate"] = pd.to_datetime(lst.DelistingDate)
    lst["cat"] = categorize(lst)
    pos = {x: i for i, x in enumerate(codes)}
    ev_date = [None] * len(codes)
    ev_cat = [""] * len(codes)
    for row in lst.sort_values("DelistingDate").itertuples():
        j = pos.get(row.Symbol)
        if j is not None and ev_date[j] is None:
            ev_date[j] = row.DelistingDate
            ev_cat[j] = row.cat
    ks = read_parquet("daily_indices", ["code", "date", "close"], [("date", "<=", CUT)])
    ks = ks[ks.code.astype(str).eq("KS11")].copy()
    ks["date"] = pd.to_datetime(ks.date)
    ks = ks[ks.date >= START].set_index("date").close.sort_index()
    month_end = pd.Series(dates, index=dates).groupby(dates.to_period("M")).max().tolist()
    dec = [d for d in month_end if DEC_FIRST <= d <= DEC_LAST]
    dpos = [dates.get_loc(d) for d in dec]
    epos = [dates.get_loc(month_end[month_end.index(d) + 1]) for d in dec]
    listing_info = {
        "records_in_window": int(len(lst)),
        "linked_to_price_codes": int(lst.Symbol.isin(codes).sum()),
        "linked_to_delisted_file": int(lst.Symbol.isin(set(px.loc[px.src.eq("delisted"), "code"])).sum()),
        "categories": {k: int(x) for k, x in lst.cat.value_counts().items()},
        "codes_in_both_files": both,
    }
    return dict(dates=dates, codes=codes, Cn=cn, On=on, E=elig, sig=sig, tvmean=tvmean, ev_date=ev_date,
                ev_cat=ev_cat, delisted_cols=delisted_cols, dpos=dpos, epos=epos, dec=dec,
                ks=ks.reindex(dates).to_numpy(float), ks_index=ks.index, bad_bar_share=bad_bar_share,
                listing=listing_info, rows=int(len(px)))


def period_returns(b, i, scen, fill):
    t, t1 = b["dpos"][i], b["epos"][i]
    base = b["On"][t] if fill == "open" else b["Cn"][t]
    r = b["Cn"][t1] / base - 1
    gap = np.zeros(len(b["codes"]), bool)
    for j in np.where(~np.isfinite(r) & np.isfinite(base))[0]:
        ev = b["ev_date"][j]
        if ev is not None and b["dates"][t] < ev <= b["dates"][t1]:
            seg = b["Cn"][t:t1 + 1, j]
            fin = seg[np.isfinite(seg)]
            r[j] = event_adjust(fin[-1] / base[j] - 1, b["ev_cat"][j], scen)
        else:
            gap[j] = True
            r[j] = 0.0
    return r, gap


def cache_for(b, scen, fill):
    return [period_returns(b, i, scen, fill) for i in range(len(b["dpos"]))]


def run_strategy(b, rule, share, cache, leak=False, cost="base", cost_on=True, cost_mult=1.0):
    sig = b["sig"][rule]
    if leak:
        sig = np.vstack([sig[21:], np.full((21, sig.shape[1]), np.nan)])
    cm = cost_mult if cost_on else 0.0
    net, turn, cap, gaps, nheld = [], [], [], 0, 0
    prev = {}
    for i, t in enumerate(b["dpos"]):
        el = b["E"][t]
        n = int(el.sum())
        if n < 10:
            held = np.where(el)[0]
        else:
            idx = np.where(el & np.isfinite(sig[t]))[0]
            k = math.ceil(share * n)
            held = idx[np.lexsort((idx, -sig[t][idx]))][:k] if len(idx) else np.array([], int)
        r, gap = cache[i]
        new = {int(j): 1.0 / len(held) for j in held}
        gross = float(np.mean(r[held])) if len(held) else 0.0
        c_cost, buys = trade_cost(prev, new, cost)
        net.append(gross - cm * c_cost)
        turn.append(buys)
        gaps += int(gap[held].sum())
        nheld += len(held)
        cap.extend(list(CAPITAL / len(held) / b["tvmean"][t][held]) if len(held) else [])
        prev = new
    return dict(net=np.array(net), turn=np.array(turn), gaps=gaps, nheld=nheld, cap=np.array(cap))


def run_bench(b, cache):
    out = []
    for i, t in enumerate(b["dpos"]):
        el = b["E"][t]
        out.append(float(np.mean(cache[i][0][el])) if el.any() else 0.0)
    return np.array(out)


def ks_returns(b):
    ks = b["ks"]
    return np.array([ks[e] / ks[d] - 1 for d, e in zip(b["dpos"], b["epos"])])


def cagr(x):
    x = np.asarray(x, float)
    return float(np.prod(1 + x) ** (12 / len(x)) - 1)


def nw_stats(x, lag=3):
    x = np.asarray(x, float)
    n = len(x)
    m = x.mean()
    d = x - m
    s = (d * d).sum() / n
    for k in range(1, lag + 1):
        s += 2 * (1 - k / (lag + 1)) * (d[k:] * d[:-k]).sum() / n
    se = math.sqrt(max(s, 1e-30) / n)
    t = m / se
    return float(m), float(t), float(stats.t.sf(t, n - 1)), float(se)


def holm(p):
    p = np.asarray(p, float)
    order = np.argsort(p)
    k = len(p)
    out = np.empty(k)
    running = 0.0
    for rank, idx in enumerate(order):
        running = max(running, (k - rank) * p[idx])
        out[idx] = min(1.0, running)
    return out


def maxT_fwer(active, obs_t, se, seed=20261215, draws=10000, block=6):
    rng = np.random.default_rng(seed)
    n = active.shape[1]
    signs = rng.choice([-1.0, 1.0], size=(draws, math.ceil(n / block)))
    flips = np.repeat(signs, block, axis=1)[:, :n]
    tstar = (flips @ active.T / n) / se[None, :]
    mx = tstar.max(axis=1)
    return [float((mx >= t).mean()) for t in obs_t]


def year_ratio(active, epos_dates):
    yearly = pd.Series(active, index=[d.year for d in epos_dates]).groupby(level=0).sum()
    pos = float(yearly[yearly > 0].sum())
    return float(yearly.max() / pos) if pos > 0 else float("nan"), {int(k): float(v) for k, v in yearly.items()}


def era_means(active, dec):
    out = {}
    for name, (lo, hi) in ERAS.items():
        mask = np.array([pd.Timestamp(lo) <= d <= pd.Timestamp(hi) for d in dec])
        out[name] = float(active[mask].mean())
    return out


def dq_checks(b):
    ks_idx = pd.DatetimeIndex(b["ks_index"])
    gap_days = float(pd.Series(ks_idx).diff().dt.days.max())
    n_elig = [int(b["E"][t].sum()) for t in b["dpos"]]
    dq = {
        "DQ1_ks11_max_calendar_gap_days": gap_days,
        "DQ1_pass": gap_days <= 10,
        "DQ2_bad_bar_share": b["bad_bar_share"],
        "DQ2_pass": b["bad_bar_share"] <= 0.05,
        "DQ3_min_eligible_per_decision_month": min(n_elig),
        "DQ3_pass": min(n_elig) >= 100,
        "DQ4_listing": b["listing"],
        "DQ4_linked_share_of_window_records": b["listing"]["linked_to_price_codes"] / max(1, b["listing"]["records_in_window"]),
    }
    return dq


def main():
    if os.environ.get("TRADING_DATA_DIR") != ROOT:
        raise SystemExit("TRADING_DATA_DIR must equal " + ROOT)
    b = build()
    dq = dq_checks(b)
    if not (dq["DQ1_pass"] and dq["DQ2_pass"] and dq["DQ3_pass"]):
        out = os.path.join(ROOT, "Z71_dq_20261215.json")
        json.dump({"dq": dq, "status": "STOP_DQ"}, open(out, "w"), indent=1, default=float)
        print("STOP_DQ", json.dumps(dq, default=float))
        return
    caches = {(s, f): cache_for(b, s, f) for s in ("D0", "D1", "D2") for f in ("close", "open")}
    bench = {s: run_bench(b, caches[(s, "close")]) for s in ("D0", "D1", "D2")}
    ksr = ks_returns(b)
    cells = []
    for rule in RULES:
        for shape, share in SHARES.items():
            key = rule + "_" + shape
            base0 = run_strategy(b, rule, share, caches[("D0", "close")], cost="base")
            stress0 = run_strategy(b, rule, share, caches[("D0", "close")], cost="stress")
            dbl0 = run_strategy(b, rule, share, caches[("D0", "close")], cost="base", cost_mult=2.0)
            base1 = run_strategy(b, rule, share, caches[("D1", "close")], cost="base")
            stress1 = run_strategy(b, rule, share, caches[("D1", "close")], cost="stress")
            base2 = run_strategy(b, rule, share, caches[("D2", "close")], cost="base")
            cells.append(dict(cell=key, rule=rule, share=share, base0=base0, stress0=stress0, dbl0=dbl0,
                              base1=base1, stress1=stress1, base2=base2))
    lis = dq["DQ4_linked_share_of_window_records"]
    active0 = np.array([c["base0"]["net"] - bench["D0"] for c in cells])
    stats_rows = [nw_stats(a) for a in active0]
    t_obs = [s[1] for s in stats_rows]
    se = np.array([s[3] for s in stats_rows])
    raw_p = [s[2] for s in stats_rows]
    holm_p = holm(raw_p)
    fwer_p = maxT_fwer(active0, t_obs, se)
    gaps_total = sum(c["base0"]["gaps"] for c in cells)
    held_total = sum(c["base0"]["nheld"] for c in cells)
    dq["DQ5_gap_share_of_holding_months"] = gaps_total / max(1, held_total)
    dq["DQ5_pass"] = dq["DQ5_gap_share_of_holding_months"] <= 0.01
    if not dq["DQ5_pass"]:
        json.dump({"dq": dq, "status": "STOP_DQ5"}, open(os.path.join(ROOT, "Z71_dq_20261215.json"), "w"), indent=1, default=float)
        print("STOP_DQ5", dq["DQ5_gap_share_of_holding_months"])
        return
    ks_cagr = cagr(ksr)
    out_cells = []
    for k, c in enumerate(cells):
        b0, s0, d2, b1, s1 = c["base0"], c["stress0"], c["dbl0"], c["base1"], c["stress1"]
        bench0, bench1 = bench["D0"], bench["D1"]
        active = b0["net"] - bench0
        yr, yearly = year_ratio(active, [b["dates"][e] for e in b["epos"]])
        g1 = cagr(b0["net"]) > cagr(bench0) and cagr(b0["net"]) > ks_cagr
        e0 = era_means(active, b["dec"])
        g2 = all(v > 0 for v in e0.values())
        g3 = bool(fwer_p[k] < 0.05 and holm_p[k] < 0.05)
        g4 = cagr(s0["net"]) > cagr(bench0)
        e1 = era_means(b1["net"] - bench1, b["dec"])
        g5 = (cagr(b1["net"]) > cagr(bench1) and cagr(b1["net"]) > ks_cagr and all(v > 0 for v in e1.values())
              and cagr(s1["net"]) > cagr(bench1))
        g6 = bool(yr <= 0.5)
        out_cells.append(dict(
            cell=c["cell"], cagr_net_base_D0=cagr(b0["net"]), cagr_net_stress_D0=cagr(s0["net"]),
            cagr_net_2x_base_D0=cagr(d2["net"]), cagr_net_base_D1=cagr(b1["net"]), cagr_net_base_D2=cagr(c["base2"]["net"]),
            cagr_bench_B_D0=cagr(bench0), cagr_bench_B_D1=cagr(bench1), cagr_KS11=ks_cagr,
            active_mean_D0=float(active.mean()), raw_p=raw_p[k], holm_p=float(holm_p[k]), maxT_fwer_p=fwer_p[k],
            cumulative_p_4327751=min(1.0, raw_p[k] * 4327751), cumulative_p_5205418=min(1.0, raw_p[k] * 5205418),
            era_active_D0=e0, era_active_D1=e1, year_ratio_D0=yr, yearly_active_D0=yearly,
            turnover_annual=float(b0["turn"].mean() * 12), held_mean=b0["nheld"] / len(bench0),
            capacity_p50=float(np.median(b0["cap"])) if len(b0["cap"]) else None,
            capacity_p90=float(np.percentile(b0["cap"], 90)) if len(b0["cap"]) else None,
            G1=bool(g1), G2=g2, G3=g3, G4=bool(g4), G5=bool(g5), G6=g6,
            verdict="PASS_BOUNDED" if (g1 and g2 and g3 and g4 and g5 and g6) else "FAIL"))
    mutants = {}
    m1 = [run_strategy(b, r, s, caches[("D0", "close")], cost_on=False) for r, s in [(c["rule"], c["share"]) for c in cells]]
    m2c = cache_for(b, "D0", "open")
    m2 = [run_strategy(b, r, s, m2c) for r, s in [(c["rule"], c["share"]) for c in cells]]
    m3 = [run_strategy(b, r, s, caches[("D0", "close")], leak=True) for r, s in [(c["rule"], c["share"]) for c in cells]]
    honest = [cagr(c["base0"]["net"]) for c in cells]
    mutants["M1_costs_removed"] = [cagr(x["net"]) for x in m1]
    mutants["M2_same_bar_open_fill"] = [cagr(x["net"]) for x in m2]
    mutants["M3_future_rank_leak"] = [cagr(x["net"]) for x in m3]
    del caches
    b4 = build(exclude_delisted=True)
    c4 = cache_for(b4, "D0", "close")
    m4 = [run_strategy(b4, r, s, c4) for r, s in [(c["rule"], c["share"]) for c in cells]]
    mutants["M4_survivorship_drop_delisted"] = [cagr(x["net"]) for x in m4]
    mut_summary = {}
    for name, vals in mutants.items():
        inflated = sum(v > h for v, h in zip(vals, honest))
        mut_summary[name] = dict(cells_inflated=int(inflated), mean_inflation=float(np.mean(np.array(vals) - np.array(honest))),
                                 passes=bool(inflated >= 6))
    res = dict(dq=dq, honest_cagr_D0=honest, cells=out_cells, mutants=mut_summary,
               mutant_cagr=mutants, family_note="K=8, max-T sign-flip 10000 draws, 6-month blocks")
    json.dump(res, open(os.path.join(ROOT, "Z71_run_20261215.json"), "w"), indent=1, default=float)
    for c in out_cells:
        print(c["cell"], round(c["cagr_net_base_D0"], 4), round(c["cagr_bench_B_D0"], 4), round(c["cagr_KS11"], 4),
              "p", round(c["raw_p"], 4), "fwer", round(c["maxT_fwer_p"], 4), c["verdict"])
    print("mutants", json.dumps(mut_summary, default=float))


if __name__ == "__main__":
    main()
