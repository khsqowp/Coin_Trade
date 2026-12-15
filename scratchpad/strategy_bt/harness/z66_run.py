"""Z66: Z65 15-cell family on the independent 1926-07..1992-12 window. See z66_prereg.md.

Z65 rules, costs, metrics, Holm and NW t are reused from z65_run (unchanged). Only the data window,
benchmarks (market hold, 60/40, EW-10) and the cash-at-RF variant are new.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import z65_run as z65  # noqa: E402  (Z65 code reused unchanged)

CUT_STR = "19921231"
EVAL = pd.period_range("1927-07", "1992-12", freq="M")
GATE_SPLITS = {"P1": ("1927-07", "1945-12"), "P2": ("1946-01", "1967-12"), "P3": ("1968-01", "1992-12")}
HALVES = {"H1": ("1927-07", "1960-06"), "H2": ("1960-07", "1992-12")}
TD = Path(os.environ["TRADING_DATA_DIR"])
FR = TD / "external/french"
IND = TD / "external/equities/factors/french/10_Industry_Portfolios_Daily.csv.zst"
FACT_ZIP = FR / "raw_zip_20261215/F-F_Research_Data_Factors_daily_CSV.zip"
Z65_JSON = TD / "Z65_ind_train_20261215.json"


def _guard(dates) -> None:
    mx = pd.Timestamp(max(dates))
    assert mx <= pd.Timestamp("1992-12-31"), f"Z66 window guard breach: {mx}"


def load_industry_vw() -> pd.DataFrame:
    """VW daily industry returns, 1926-07..1992-12. Stops at the first row after 1992-12-31."""
    proc = subprocess.Popen(["zstd", "-dc", str(IND)], stdout=subprocess.PIPE, text=True)
    rows, names, in_vw = [], None, False
    for line in proc.stdout:
        s = line.strip()
        if "Average Value Weighted Returns -- Daily" in s:
            in_vw = True
            continue
        if "Average Equal Weighted Returns" in s:
            break
        if not in_vw:
            continue
        if names is None:
            if s.startswith(","):
                names = [x.strip() for x in s.split(",")[1:]]
            continue
        head = s.split(",")[0].strip()
        if len(head) != 8 or not head.isdigit():
            continue
        if head > CUT_STR:
            break
        vals = [float(x) for x in s.split(",")[1:]]
        assert len(vals) == len(names), head
        if any(v in (-99.99, -999.0) for v in vals):
            raise ValueError(f"missing-data sentinel at {head}")
        rows.append((pd.Timestamp(head), *vals))
    proc.terminate()
    proc.wait()
    df = pd.DataFrame(rows, columns=["date"] + names).set_index("date") / 100.0
    _guard(df.index)
    return df


def load_factors() -> pd.DataFrame:
    """Mkt-RF, SMB, HML, RF daily, 1926-07..1992-12 only (same break rule)."""
    with zipfile.ZipFile(FACT_ZIP) as z:
        members = [n for n in z.namelist() if n.lower().endswith(".csv")]
        assert len(members) == 1, members
        lines = z.read(members[0]).decode("ascii", errors="replace").splitlines()
    cols, rows = None, []
    for line in lines:
        s = line.strip()
        if cols is None:
            if s.startswith(",Mkt-RF"):
                cols = [x.strip() for x in s.split(",")[1:]]
            continue
        head = s.split(",")[0].strip()
        if len(head) != 8 or not head.isdigit():
            continue
        if head > CUT_STR:
            break
        vals = [float(x) for x in s.split(",")[1:]]
        assert len(vals) == len(cols), head
        if any(v <= -99.0 for v in vals):
            raise ValueError(f"missing-data sentinel at {head}")
        rows.append((pd.Timestamp(head), *vals))
    df = pd.DataFrame(rows, columns=["date"] + cols).set_index("date") / 100.0
    _guard(df.index)
    return df


def simulate(name, k, L, ind_m, ew_m, months, cost_bps, cash_m=None):
    """Z65 simulate with an optional cash return series (None = cash earns 0, Z65 convention)."""
    prev = np.zeros(ind_m.shape[1])
    out, turns = [], []
    for m in months:
        i = ind_m.index.get_loc(m - 1)
        w = z65.target_weights(name, k, L, ind_m, ew_m, i)
        turn = float(np.abs(w - prev).sum())
        cash_ret = 0.0 if cash_m is None else float(cash_m.loc[m])
        gross = float(w @ ind_m.loc[m].values) + (1.0 - float(w.sum())) * cash_ret
        out.append(gross - cost_bps / 1e4 * turn)
        turns.append(turn)
        prev = w
    return pd.Series(out, index=months), float(np.sum(turns))


def sortino(r) -> float:
    r = np.asarray(r, float)
    dd = math_sqrt12(np.mean(np.minimum(r, 0.0) ** 2))
    return float(np.mean(r) * 12 / dd) if dd > 0 else float("nan")


def math_sqrt12(x: float) -> float:
    return float(np.sqrt(x) * np.sqrt(12))


def regime3(ew_m, months) -> np.ndarray:
    """bull / bear / sideways from EW-10 trailing 12m return known at the decision month (t = m-1)."""
    labels = []
    for m in months:
        i = ew_m.index.get_loc(m - 1)
        tr = float(np.prod(1 + ew_m.iloc[i - 11:i + 1].values) - 1)
        labels.append("bull" if tr > 0.10 else ("bear" if tr < -0.10 else "sideways"))
    return np.array(labels)


def per_regime(r, labels) -> dict:
    out = {}
    for lab in ("bull", "bear", "sideways"):
        mask = labels == lab
        n = int(mask.sum())
        out[lab] = {"months": n, "ann_mean_simple": float(np.mean(r[mask]) * 12) if n else None}
    return out


def window_mean(lx, months, a, b) -> float:
    mask = np.array([(str(m) >= a) and (str(m) <= b) for m in months])
    return float(lx[mask].mean())


def evaluate(ind_m, ew_m, mkt, bench, cash_m, labels) -> list:
    mk = mkt.loc[EVAL].values
    res = []
    for name, k, L in z65.CANDIDATES:
        rs, turn = simulate(name, k, L, ind_m, ew_m, EVAL, z65.COST_BPS, cash_m)
        rs2, _ = simulate(name, k, L, ind_m, ew_m, EVAL, 2 * z65.COST_BPS, cash_m)
        r = rs.values
        lx = z65.log_excess(r, mk)
        t, p = z65.nw_t_one_sided(lx)
        uc, dc = z65.capture(r, mk)
        yr = pd.Series(lx).groupby([m.year for m in EVAL]).sum()
        pos = yr[yr > 0]
        conc = float(pos.max() / pos.sum()) if len(pos) else None
        res.append({
            "cell": f"{name}(k={k},L={L})", "name": name, "k": k, "L": L,
            "cagr_net": z65.cagr(r), "cagr_net_2x_cost": z65.cagr(rs2.values),
            "mdd": z65.max_dd(r), "sharpe": z65.sharpe(r), "sortino": sortino(r),
            "calmar": z65.cagr(r) / abs(z65.max_dd(r)) if z65.max_dd(r) < 0 else None,
            "uc_vs_mkt": uc, "dc_vs_mkt": dc, "turnover_sum": turn,
            "gate_splits_mean_log_excess": {s: window_mean(lx, EVAL, a, b) for s, (a, b) in GATE_SPLITS.items()},
            "half_mean_log_excess": {s: window_mean(lx, EVAL, a, b) for s, (a, b) in HALVES.items()},
            "mean_log_excess_all": float(lx.mean()),
            "p_one_sided": p, "t_nw": t, "conc_max_pos_year_share": conc,
            "per_regime_strategy": per_regime(r, labels),
            "per_regime_market": per_regime(mk, labels),
            "_lx": lx,
        })
    adj = z65.holm([r["p_one_sided"] for r in res])
    cm = bench["market"]
    for r, a in zip(res, adj):
        r["p_holm"] = a
        g = {
            "g1_cagr_gt_mkt": r["cagr_net"] > cm["cagr"],
            "g2_P1_P2_P3_pos": all(v > 0 for v in r["gate_splits_mean_log_excess"].values()),
            "g3_holm_lt_0.05": a < 0.05,
            "g4_2x_cost_gt_mkt": r["cagr_net_2x_cost"] > cm["cagr"],
            "g5_conc_le_0.5": r["conc_max_pos_year_share"] is not None and r["conc_max_pos_year_share"] <= 0.5,
        }
        r["gates"] = g
        r["verdict"] = "VALIDATION_REQUIRED" if all(g.values()) else "REJECT"
    return res


def bench_stats(r, rf) -> dict:
    r = np.asarray(r, float)
    return {"cagr": z65.cagr(r), "mdd": z65.max_dd(r), "sharpe": z65.sharpe(r),
            "sortino": sortino(r), "ann_vol": float(np.std(r, ddof=1) * np.sqrt(12))}


def z65_reproduction() -> dict:
    """Recomputes Z65 cells on 1993-02..2018-10 (same code) for the sign-consistency check."""
    months = pd.period_range("1993-02", "2018-10", freq="M")
    ind = z65.load_industry_vw()
    spy_d = z65.load_spy_daily()
    ind_m = z65.monthly_compound(ind)
    ew = ind_m.mean(axis=1)
    spy = z65.spy_monthly(spy_d).loc[months].values
    saved = json.loads(Z65_JSON.read_text(encoding="utf-8"))["candidates"] if Z65_JSON.exists() else []
    saved_by = {c["cell"]: c for c in saved}
    out = {}
    for name, k, L in z65.CANDIDATES:
        rs, _ = z65.simulate(name, k, L, ind_m, ew, months)
        cell = f"{name}(k={k},L={L})"
        out[cell] = {"mean_log_excess_spy": float(z65.log_excess(rs.values, spy).mean()),
                     "cagr_net_recomputed": z65.cagr(rs.values),
                     "cagr_net_saved": saved_by.get(cell, {}).get("cagr_net")}
    return out


def main() -> None:
    ind = load_industry_vw()
    fac = load_factors()
    assert str(ind_idx_min(ind)) == "1926-07", ind.index.min()
    assert ind.index.equals(fac.index), "industry and factor daily dates differ"
    ind_m = z65.monthly_compound(ind)
    ew_m = ind_m.mean(axis=1)
    mkt_d = fac["Mkt-RF"] + fac["RF"]
    mkt = z65.monthly_compound(mkt_d)
    rf_m = z65.monthly_compound(fac["RF"])
    assert ind_m.index.min() <= EVAL[0] - 12 and EVAL[-1] <= ind_m.index.max()
    m6040 = 0.6 * mkt + 0.4 * rf_m
    bench = {"market": bench_stats(mkt.loc[EVAL].values, None),
             "60_40": bench_stats(m6040.loc[EVAL].values, None),
             "ew10": bench_stats(ew_m.loc[EVAL].values, None)}
    labels = regime3(ew_m, EVAL)
    variants = {"cash_0": None, "cash_rf": rf_m}
    out = {"prereg": "scratchpad/strategy_bt/harness/z66_prereg.md", "prereg_sha256":
           "876c3a211ace68af46d54feee7b4af116226204c6fba89b5209ad32f1675959b",
           "eval_months": [str(EVAL[0]), str(EVAL[-1]), len(EVAL)],
           "max_date_read": str(max(ind.index.max(), fac.index.max()).date()),
           "cumulative_denominators_reported_verbatim": [4327751, 5205418], "G_pass": 0,
           "benchmarks": bench, "variants": {}, "z65_reproduction": z65_reproduction()}
    for vname, cash_m in variants.items():
        res = evaluate(ind_m, ew_m, mkt, bench, cash_m, labels)
        for r in res:
            r["mean_log_excess_vs_z65_sign"] = out["z65_reproduction"][r["cell"]]["mean_log_excess_spy"]
            r.pop("_lx")
        out["variants"][vname] = res
    dest = TD / "Z66_hist_20261215.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    for vname in variants:
        for r in out["variants"][vname]:
            cm = bench["market"]["cagr"]
            print(vname, r["cell"], "CAGR %.4f mkt %.4f" % (r["cagr_net"], cm),
                  "p %.3f holm %.3f" % (r["p_one_sided"], r["p_holm"]), r["verdict"])
    print("WROTE", dest, file=sys.stderr)


def ind_idx_min(df) -> pd.Period:
    return pd.Timestamp(df.index.min()).to_period("M")


if __name__ == "__main__":
    main()
