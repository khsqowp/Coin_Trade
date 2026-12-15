"""Z76: KR price-only cross-sectional rules, amended window. Prereg: z76_prereg.md (7f783e4, clarification 3d5fa5e).
Reuses the tested Z71 functions from z71_run (costs, signals, scenarios, NW stats, Holm, max-T null)."""
import json
import math
import os

import numpy as np
import pandas as pd

import z71_run as z

CUT = z.CUT
START = z.START
ROOT = z.ROOT
RULES = z.RULES
SHARES = z.SHARES
CAPITAL = z.CAPITAL
WIN_LO = pd.Timestamp("2014-06-01")
DEC_LO = pd.Timestamp("2014-07-01")
DEC_HI = pd.Timestamp("2018-08-31")
EXIT_DATE_LO = pd.Timestamp("2014-07-01")
ERAS = {"E1": (pd.Timestamp("2014-07-01"), pd.Timestamp("2016-06-30")),
        "E2": (pd.Timestamp("2016-07-01"), pd.Timestamp("2018-08-31"))}
N_MIN = 150
MAX_INVALID = 6
CAL_MIN_ROWS = 300
MIN_DQ4_BARS = 20
COV_MIN = 0.70
MIN_VALID_MONTHS = 40
OUT_RUN = os.path.join(ROOT, "Z76_run_20261215.json")
OUT_DQ = os.path.join(ROOT, "Z76_dq_20261215.json")


def dq2_excluded(ok):
    n_ok = pd.DataFrame(ok.astype(float)).rolling(60, min_periods=60).sum().to_numpy()
    return ~(n_ok >= 60 - MAX_INVALID)


def longest_true_run(flags):
    best = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return best


def dq1_check(cal_dates, ks_dates):
    cal = pd.DatetimeIndex(cal_dates)
    miss = ~cal.isin(pd.DatetimeIndex(ks_dates))
    n_miss = int(miss.sum())
    run = longest_true_run(miss)
    return dict(calendar_days=int(len(cal)), ks_missing=n_miss, longest_missing_run=run,
                pass_ok=bool(n_miss <= 0.01 * len(cal) and run <= 2))


def dq4_share(recs, valid_bars):
    linked = recs.Symbol.map(lambda s: valid_bars.get(s, 0) >= MIN_DQ4_BARS).astype(bool)
    share = float(linked.mean()) if len(recs) else float("nan")
    return share, int(linked.sum())


def load_px():
    parts = []
    for label in ("current", "delisted"):
        f = z.read_parquet("daily_stocks_" + label, ["code", "date", "open", "close", "volume"], [("date", "<=", CUT)])
        f["code"] = f.code.astype(str)
        f["src"] = label
        parts.append(f)
    px = pd.concat(parts, ignore_index=True)
    px["date"] = pd.to_datetime(px.date)
    px = px[(px.date >= START) & (px.date <= CUT)].copy()
    if px.duplicated(["code", "date"]).any():
        raise ValueError("overlapping code/date rows")
    return px


def build(exclude_delisted=False):
    px = load_px()
    dates = pd.DatetimeIndex(sorted(px.date.unique()))
    codes = pd.Index(sorted(px.code.unique()))

    def grid(col):
        return px.pivot(index="date", columns="code", values=col).reindex(index=dates, columns=codes).to_numpy(dtype=float)

    o, c, v = grid("open"), grid("close"), grid("volume")
    present = ~np.isnan(c)
    ok = (o > 0) & (c > 0) & (v > 0)
    cn = np.where(ok, c, np.nan)
    on = np.where(ok, o, np.nan)
    excl = dq2_excluded(ok)
    tvmean = pd.DataFrame(cn * v, index=dates, columns=codes).rolling(60, min_periods=60 - MAX_INVALID).mean().to_numpy()
    elig = ok & ~excl & (cn >= 1000) & (tvmean >= 1e9)
    dl_set = set(px.loc[px.src.eq("delisted"), "code"])
    delisted_cols = np.array([x in dl_set for x in codes])
    if exclude_delisted:
        elig = elig & ~delisted_cols[None, :]
    sig = {k: x.to_numpy() for k, x in z.signals(pd.DataFrame(cn, index=dates, columns=codes)).items()}
    lst = z.read_parquet("listing_krx_delisted", ["Symbol", "DelistingDate", "Reason", "ToSymbol"],
                         [("DelistingDate", ">=", str(START.date())), ("DelistingDate", "<=", str(CUT.date()))])
    lst["Symbol"] = lst.Symbol.astype(str)
    lst["DelistingDate"] = pd.to_datetime(lst.DelistingDate)
    lst["cat"] = z.categorize(lst)
    pos = {x: i for i, x in enumerate(codes)}
    ev_date = [None] * len(codes)
    ev_cat = [""] * len(codes)
    for row in lst.sort_values("DelistingDate").itertuples():
        j = pos.get(row.Symbol)
        if j is not None and ev_date[j] is None:
            ev_date[j] = row.DelistingDate
            ev_cat[j] = row.cat
    ks = z.read_parquet("daily_indices", ["code", "date", "close"], [("date", "<=", CUT)])
    ks = ks[ks.code.astype(str).eq("KS11")].copy()
    ks["date"] = pd.to_datetime(ks.date)
    ks = ks[ks.date >= START].set_index("date").close.sort_index()
    month_end = pd.Series(dates, index=dates).groupby(dates.to_period("M")).max().tolist()
    dec = [d for d in month_end if DEC_LO <= d <= DEC_HI]
    dpos = [dates.get_loc(d) for d in dec]
    epos = [dates.get_loc(month_end[month_end.index(d) + 1]) for d in dec]
    valid_bars = px[px.src.eq("delisted") & ok_rows(px)].groupby("code").size().to_dict()
    return dict(dates=dates, codes=codes, Cn=cn, On=on, E=elig, sig=sig, tvmean=tvmean, ev_date=ev_date,
                ev_cat=ev_cat, delisted_cols=delisted_cols, dpos=dpos, epos=epos, dec=dec, lst=lst,
                ks=ks.reindex(dates).to_numpy(float), ks_index=ks.index, present=present, excl=excl,
                bad_elig=int((elig & ~ok).sum()), rows_per_date=px.groupby("date").size(), valid_bars=valid_bars)


def ok_rows(px):
    return (px.open > 0) & (px.close > 0) & (px.volume > 0)


def sim(b, valid, sig, share, cache, cost="base", cost_mult=1.0, cost_on=True, use_all=False):
    cm = cost_mult if cost_on else 0.0
    net, turn, cap, gaps, nheld = [], [], [], 0, 0
    prev = {}
    for i, t in enumerate(b["dpos"]):
        if not valid[i]:
            continue
        el = b["E"][t]
        if use_all:
            held = np.where(el)[0]
        else:
            n = int(el.sum())
            idx = np.where(el & np.isfinite(sig[t]))[0]
            k = math.ceil(share * n)
            held = idx[np.lexsort((idx, -sig[t][idx]))][:k] if len(idx) else np.array([], int)
        r, gap = cache[i]
        new = {int(j): 1.0 / len(held) for j in held}
        gross = float(np.mean(r[held])) if len(held) else 0.0
        c_cost, buys = z.trade_cost(prev, new, cost)
        net.append(gross - cm * c_cost)
        turn.append(buys)
        gaps += int(gap[held].sum())
        nheld += len(held)
        if len(held):
            cap.extend(list(CAPITAL / len(held) / b["tvmean"][t][held]))
        prev = new
    return dict(net=np.array(net), turn=np.array(turn), gaps=gaps, nheld=nheld, cap=np.array(cap))


def era_mean(active, dates, lo, hi):
    m = np.array([lo <= d <= hi for d in dates])
    return float(active[m].mean()) if m.any() else float("nan")


def eras(active, dates):
    return {k: era_mean(active, dates, lo, hi) for k, (lo, hi) in ERAS.items()}


def stop(dq, why):
    json.dump({"dq": dq, "status": "STOP", "reason": why}, open(OUT_DQ, "w"), indent=1, default=float)
    print("STOP", why)


def main():
    if os.environ.get("TRADING_DATA_DIR") != ROOT:
        raise SystemExit("TRADING_DATA_DIR must equal " + ROOT)
    b = build()
    dpos = b["dpos"]
    n_elig = np.array([int(b["E"][t].sum()) for t in dpos])
    valid = n_elig >= N_MIN
    win = b["rows_per_date"]
    cal = win[(win.index >= WIN_LO) & (win.index <= CUT) & (win >= CAL_MIN_ROWS)].index
    dq = {"DQ1": dq1_check(cal, b["ks_index"]),
          "DQ2": dict(excluded_name_months_at_decisions=int((b["present"][dpos] & b["excl"][dpos]).sum()),
                      eligible_but_invalid_bars=b["bad_elig"]),
          "DQ3": dict(n_eligible=dict(zip([str(d.date()) for d in b["dec"]], n_elig.tolist())),
                      valid_months=int(valid.sum()), skipped_months=[str(d.date()) for d, v in zip(b["dec"], valid) if not v],
                      min_eligible=int(n_elig.min()), median_eligible=float(np.median(n_elig)))}
    lst = b["lst"]
    recs = lst[(lst.DelistingDate >= EXIT_DATE_LO) & (lst.DelistingDate <= CUT)]
    share4, linked4 = dq4_share(recs, b["valid_bars"])
    dq["DQ4"] = dict(window_records=int(len(recs)), linked=linked4, share=share4,
                     by_category={k: int(x) for k, x in recs.cat.value_counts().items()},
                     linked_by_category={k: int(x) for k, x in recs[recs.Symbol.map(lambda s: b["valid_bars"].get(s, 0) >= MIN_DQ4_BARS)].cat.value_counts().items()})
    if not dq["DQ1"]["pass_ok"]:
        return stop(dq, "DQ1")
    if int(valid.sum()) < MIN_VALID_MONTHS or b["bad_elig"] != 0:
        return stop(dq, "valid-month rule or eligibility safety check")
    vidx = np.where(valid)[0]
    dv = [dpos[i] for i in vidx]
    ev = [b["epos"][i] for i in vidx]
    vdates = [b["dec"][i] for i in vidx]
    caches = {s: z.cache_for(b, s, "close") for s in ("D0", "D1", "D2")}
    ks = b["ks"]
    ksr = ks[ev] / ks[dv] - 1
    ks_cagr = z.cagr(ksr)
    cells = []
    for rule in RULES:
        for shape, share in SHARES.items():
            sig = b["sig"][rule]
            c = dict(cell=rule + "_" + shape, rule=rule, share=share)
            c["b0"] = sim(b, valid, sig, share, caches["D0"], "base")
            c["s0"] = sim(b, valid, sig, share, caches["D0"], "stress")
            c["x0"] = sim(b, valid, sig, share, caches["D0"], "base", cost_mult=2.0)
            c["b1"] = sim(b, valid, sig, share, caches["D1"], "base")
            c["s1"] = sim(b, valid, sig, share, caches["D1"], "stress")
            c["b2"] = sim(b, valid, sig, share, caches["D2"], "base")
            cells.append(c)
    bench = dict(b0=sim(b, valid, None, 1.0, caches["D0"], "base", use_all=True),
                 s0=sim(b, valid, None, 1.0, caches["D0"], "stress", use_all=True),
                 b1=sim(b, valid, None, 1.0, caches["D1"], "base", use_all=True),
                 s1=sim(b, valid, None, 1.0, caches["D1"], "stress", use_all=True))
    act0 = np.array([c["b0"]["net"] - bench["b0"]["net"] for c in cells])
    st = [z.nw_stats(a) for a in act0]
    t_obs = [s[1] for s in st]
    se = np.array([s[3] for s in st])
    raw_p = [s[2] for s in st]
    holm_p = z.holm(raw_p)
    fwer = z.maxT_fwer(act0, t_obs, se)
    gaps_total = sum(c["b0"]["gaps"] for c in cells)
    held_total = sum(c["b0"]["nheld"] for c in cells)
    dq["DQ5"] = dict(gap_share_of_holding_months=gaps_total / max(1, held_total), pass_ok=bool(gaps_total / max(1, held_total) <= 0.01))
    if not dq["DQ5"]["pass_ok"]:
        return stop(dq, "DQ5")
    out = []
    for k, c in enumerate(cells):
        n0, bn0, act = c["b0"]["net"], bench["b0"]["net"], act0[k]
        act1 = c["b1"]["net"] - bench["b1"]["net"]
        yr, yearly = z.year_ratio(act, [b["dates"][e] for e in ev])
        e0, e1 = eras(act, vdates), eras(act1, vdates)
        g1 = bool(z.cagr(n0) > z.cagr(bn0) and z.cagr(n0) > ks_cagr)
        g2 = bool(all(v > 0 for v in e0.values()))
        g3 = bool(fwer[k] < 0.05 and holm_p[k] < 0.05)
        g4 = bool(z.cagr(c["s0"]["net"]) > z.cagr(bench["s0"]["net"]))
        g5 = bool(z.cagr(c["b1"]["net"]) > z.cagr(bench["b1"]["net"]) and z.cagr(c["b1"]["net"]) > ks_cagr
                  and all(v > 0 for v in e1.values()) and z.cagr(c["s1"]["net"]) > z.cagr(bench["s1"]["net"]))
        g6 = bool(yr <= 0.5)
        sd = float(np.std(act, ddof=1))
        out.append(dict(
            cell=c["cell"], cagr_net_base_D0=z.cagr(n0), cagr_net_stress_D0=z.cagr(c["s0"]["net"]),
            cagr_net_2x_base_D0=z.cagr(c["x0"]["net"]), cagr_net_base_D1=z.cagr(c["b1"]["net"]),
            cagr_net_base_D2=z.cagr(c["b2"]["net"]), cagr_B_base_D0=z.cagr(bn0), cagr_B_stress_D0=z.cagr(bench["s0"]["net"]),
            cagr_KS11=ks_cagr, active_mean_D0=float(act.mean()), raw_p=raw_p[k], holm_p=float(holm_p[k]),
            maxT_fwer_p=float(fwer[k]), cumulative_p_4327751=min(1.0, raw_p[k] * 4327751),
            cumulative_p_5205418=min(1.0, raw_p[k] * 5205418), era_active_D0=e0, era_active_D1=e1,
            year_ratio_D0=yr, yearly_active_D0=yearly, turnover_annual=float(c["b0"]["turn"].mean() * 12),
            held_mean=c["b0"]["nheld"] / len(vidx),
            capacity_p50=float(np.median(c["b0"]["cap"])) if len(c["b0"]["cap"]) else None,
            capacity_p90=float(np.percentile(c["b0"]["cap"], 90)) if len(c["b0"]["cap"]) else None,
            MDE_monthly=float((1.645 + 0.842) * sd / math.sqrt(len(act))),
            G1=g1, G2=g2, G3=g3, G4=g4, G5=g5, G6=g6,
            underperforms_B_base_D0=bool(z.cagr(n0) <= z.cagr(bn0)),
            passes_G1_to_G6=bool(g1 and g2 and g3 and g4 and g5 and g6)))
    mut_cells = [(c["rule"], c["share"]) for c in cells]
    honest = [z.cagr(c["b0"]["net"]) for c in cells]
    sig_leak = {r: np.vstack([b["sig"][r][21:], np.full((21, b["sig"][r].shape[1]), np.nan)]) for r in RULES}
    b2 = dict(b)
    prev_close = np.vstack([np.full((1, b["Cn"].shape[1]), np.nan), b["Cn"][:-1]])
    b2["On"] = np.where(np.isfinite(b["Cn"]), prev_close, np.nan)
    cache_prev = z.cache_for(b2, "D0", "open")
    b4 = build(exclude_delisted=True)
    cache4 = z.cache_for(b4, "D0", "close")
    mutants = {
        "M1_costs_removed": [sim(b, valid, b["sig"][r], s, caches["D0"], cost_on=False) for r, s in mut_cells],
        "M2_same_bar_fill_prev_close_earned": [sim(b, valid, b["sig"][r], s, cache_prev) for r, s in mut_cells],
        "M3_future_rank_leak": [sim(b, valid, sig_leak[r], s, caches["D0"]) for r, s in mut_cells],
        "M4_survivorship_drop_delisted": [sim(b4, valid, b4["sig"][r], s, cache4) for r, s in mut_cells],
    }
    mut_summary = {}
    for name, runs in mutants.items():
        vals = [z.cagr(x["net"]) for x in runs]
        inflated = sum(v > h for v, h in zip(vals, honest))
        mut_summary[name] = dict(cells_inflated=int(inflated), passes=bool(inflated >= 6), cagr=vals)
    harness_ok = all(m["passes"] for m in mut_summary.values())
    under = sum(1 for c in out if c["underperforms_B_base_D0"])
    cov_ok = bool(share4 >= COV_MIN)
    if not harness_ok:
        label = "NO_RESULT_HARNESS_BROKEN"
    elif under >= 6:
        label = "CONTRADICTING"
    elif cov_ok and any(c["passes_G1_to_G6"] for c in out):
        label = "SUPPORTIVE"
    else:
        label = "INCONCLUSIVE"
    res = dict(label=label, dq=dq, cells=out, mutants=mut_summary, bench_B_base_D0_cagr=z.cagr(bench["b0"]["net"]),
               family_note="K=8, date-block sign-flip max-T null, 10000 draws, seed 20261215, block 6 months",
               valid_months=int(valid.sum()))
    json.dump(res, open(OUT_RUN, "w"), indent=1, default=float)
    json.dump({"dq": dq}, open(OUT_DQ, "w"), indent=1, default=float)
    print("LABEL", label, "under_B", under, "coverage", round(share4, 4), "mutants", {k: v["cells_inflated"] for k, v in mut_summary.items()})


if __name__ == "__main__":
    main()
