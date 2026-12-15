"""Z65 family: US CRSP 10-industry regime rotation, TRAIN only (<= 2018-10-26). See z65_prereg.md."""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds

CUT = "2018-10-26"
COST_BPS = 6.0
TD = Path(os.environ.get("TRADING_DATA_DIR", ""))
EQ = TD / "external/equities"
IND = EQ / "factors/french/10_Industry_Portfolios_Daily.csv.zst"
SPY = EQ / "us/yahoo_daily_us_etf.parquet"
SPLITS = {"W1": ("1993-02", "2001-12"), "W2": ("2002-01", "2009-12"), "W3": ("2010-01", "2018-10")}
CANDIDATES = ([("A", k, L) for k in (1, 3) for L in (3, 6, 12)]
              + [("B", k, L) for k in (1, 3) for L in (3, 6, 12)]
              + [("C", 3, L) for L in (3, 6, 12)])
assert len(CANDIDATES) == 15


def assert_train(dates) -> None:
    mx = pd.Timestamp(max(dates))
    assert mx <= pd.Timestamp(CUT + " 23:59:59"), f"TRAIN guard breach: {mx}"


def load_industry_vw() -> pd.DataFrame:
    """Value-weighted daily industry returns (fraction). Stops at the first row after the cutoff."""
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
        if head > CUT.replace("-", ""):
            break
        vals = [float(x) for x in s.split(",")[1:]]
        assert len(vals) == len(names), head
        if any(v in (-99.99, -999.0) for v in vals):
            raise ValueError(f"missing-data sentinel in TRAIN window at {head}")
        rows.append((pd.Timestamp(head), *vals))
    proc.terminate()
    proc.wait()
    df = pd.DataFrame(rows, columns=["date"] + names).set_index("date") / 100.0
    assert_train(df.index)
    return df


def load_spy_daily() -> pd.DataFrame:
    dset = ds.dataset(str(SPY))
    cut = pa.scalar(CUT).cast(dset.schema.field("date").type)
    flt = (pc.field("ticker") == "SPY") & (pc.field("date") <= cut)
    t = dset.to_table(filter=flt, columns=["date", "adj_close"]).to_pandas()
    assert_train(t["date"])
    return t.sort_values("date")


def monthly_compound(daily: pd.DataFrame) -> pd.DataFrame:
    lr = np.log1p(daily)
    return np.expm1(lr.groupby(lr.index.to_period("M")).sum())


def spy_monthly(spy_daily: pd.DataFrame) -> pd.Series:
    px = spy_daily.set_index("date")["adj_close"]
    me = px.groupby(px.index.to_period("M")).last()
    return me.pct_change()


def regime_up(ew_m: pd.Series, i: int) -> bool:
    """UP if EW-10 trailing 12-month compounded return > 0, using months <= position i only."""
    past = ew_m.iloc[i - 11:i + 1].values
    return bool(np.prod(1 + past) - 1 > 0)


def target_weights(name: str, k: int, L: int, ind_m: pd.DataFrame, ew_m: pd.Series, i: int) -> np.ndarray:
    """Target weights over the 10 industries (cash = 1 - sum). Uses months <= position i only."""
    mom = np.prod(1 + ind_m.iloc[i - L + 1:i + 1].values, axis=0) - 1
    top = np.argsort(-mom, kind="stable")[:k]
    up = regime_up(ew_m, i)
    w = np.zeros(ind_m.shape[1])
    if name == "A" or (name == "B" and up):
        w[top] = 1.0 / k
    elif name == "C":
        w[top] = (1.0 / k) * (1.0 if up else 0.5)
    return w


def simulate(name: str, k: int, L: int, ind_m: pd.DataFrame, ew_m: pd.Series, months,
             cost_bps: float = COST_BPS, weight_fn=target_weights):
    """Monthly rebalance: decide at month m-1 close, earn month m. Returns (net returns, turnover sum)."""
    prev = np.zeros(ind_m.shape[1])
    out, turn_list = [], []
    for m in months:
        i = ind_m.index.get_loc(m - 1)
        w = weight_fn(name, k, L, ind_m, ew_m, i)
        turn = float(np.abs(w - prev).sum())
        gross = float(w @ ind_m.loc[m].values)
        out.append(gross - cost_bps / 1e4 * turn)
        turn_list.append(turn)
        prev = w
    return pd.Series(out, index=months), float(np.sum(turn_list))


def cagr(r) -> float:
    r = np.asarray(r, float)
    return math.exp(float(np.sum(np.log1p(r))) * 12 / len(r)) - 1


def max_dd(r) -> float:
    c = np.cumprod(1 + np.asarray(r, float))
    return float(np.min(c / np.maximum.accumulate(c) - 1))


def sharpe(r) -> float:
    r = np.asarray(r, float)
    return float(np.mean(r) / np.std(r, ddof=1) * math.sqrt(12))


def capture(rs, rb) -> tuple[float, float]:
    rs, rb = np.asarray(rs, float), np.asarray(rb, float)
    up, dn = rb > 0, rb < 0
    return float(rs[up].mean() / rb[up].mean()), float(rs[dn].mean() / rb[dn].mean())


def nw_t_one_sided(x, lag: int = 3) -> tuple[float, float]:
    x = np.asarray(x, float)
    n, mu = len(x), x.mean()
    e = x - mu
    s = float(np.sum(e * e) / n)
    for j in range(1, lag + 1):
        s += 2 * (1 - j / (lag + 1)) * float(np.sum(e[j:] * e[:-j]) / n)
    t = mu / math.sqrt(s / n)
    return t, 0.5 * math.erfc(t / math.sqrt(2))


def holm(ps) -> list[float]:
    ps = list(ps)
    order = sorted(range(len(ps)), key=lambda j: ps[j])
    K, adj, running = len(ps), [0.0] * len(ps), 0.0
    for rank, j in enumerate(order):
        running = max(running, min(1.0, (K - rank) * ps[j]))
        adj[j] = running
    return adj


def log_excess(rs, rb) -> np.ndarray:
    return np.log1p(np.asarray(rs, float)) - np.log1p(np.asarray(rb, float))


def evaluate(months, ind_m, ew_m, spy_m):
    """Runs all 15 candidates; returns per-candidate dicts with gates applied."""
    spy = spy_m.loc[months].values
    ew = ew_m.loc[months].values
    res = []
    for name, k, L in CANDIDATES:
        rs, turn = simulate(name, k, L, ind_m, ew_m, months)
        rs2, _ = simulate(name, k, L, ind_m, ew_m, months, cost_bps=2 * COST_BPS)
        lx = log_excess(rs.values, spy)
        t, p = nw_t_one_sided(lx)
        uc, dc = capture(rs.values, spy)
        yr = pd.Series(lx).groupby([m.year for m in months]).sum()
        pos = yr[yr > 0]
        conc = float(pos.max() / pos.sum()) if len(pos) else None
        splits = {}
        for key, (a, b) in SPLITS.items():
            mask = np.array([(str(m) >= a) and (str(m) <= b) for m in months])
            splits[key] = float(lx[mask].mean())
        res.append({
            "cell": f"{name}(k={k},L={L})", "name": name, "k": k, "L": L,
            "cagr_net": cagr(rs.values), "cagr_net_2x_cost": cagr(rs2.values),
            "cagr_spy": cagr(spy), "cagr_ew10": cagr(ew),
            "mdd": max_dd(rs.values), "mdd_spy": max_dd(spy), "sharpe": sharpe(rs.values),
            "uc_vs_spy": uc, "dc_vs_spy": dc, "turnover_sum": turn,
            "split_mean_log_excess_spy": splits, "p_one_sided": p, "t_nw": t,
            "conc_max_pos_year_share": conc,
        })
    adj = holm([r["p_one_sided"] for r in res])
    for r, a in zip(res, adj):
        r["p_holm"] = a
        g = {
            "g1_cagr_gt_spy": r["cagr_net"] > r["cagr_spy"],
            "g2_all_splits_pos": all(v > 0 for v in r["split_mean_log_excess_spy"].values()),
            "g3_holm_lt_0.05": a < 0.05,
            "g4_2x_cost_gt_spy": r["cagr_net_2x_cost"] > r["cagr_spy"],
            "g5_conc_le_0.5": r["conc_max_pos_year_share"] is not None and r["conc_max_pos_year_share"] <= 0.5,
        }
        r["gates"] = g
        r["verdict"] = "VALIDATION_REQUIRED" if all(g.values()) else "REJECT"
    return res


def main() -> None:
    ind = load_industry_vw()
    spy_d = load_spy_daily()
    ind_m = monthly_compound(ind)
    ew_m = ind_m.mean(axis=1)
    spy_m = spy_monthly(spy_d)
    months = pd.period_range("1993-02", "2018-10", freq="M")
    assert ind_m.index.min() <= months[0] - 12 and months[-1] <= ind_m.index.max()
    res = evaluate(months, ind_m, ew_m, spy_m)
    out = {"prereg": "scratchpad/strategy_bt/harness/z65_prereg.md", "cutoff": CUT,
           "eval_months": [str(months[0]), str(months[-1]), len(months)], "K": len(res),
           "cumulative_denominators_reported_verbatim": [4327751, 5205418],
           "G_pass": 0, "candidates": res}
    dest = TD / "Z65_ind_train_20261215.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    for r in res:
        print(r["cell"], f"CAGR {r['cagr_net']:.4f} spy {r['cagr_spy']:.4f} ew {r['cagr_ew10']:.4f}",
              f"p {r['p_one_sided']:.3f} holm {r['p_holm']:.3f}", r["verdict"])
    print("WROTE", dest, file=sys.stderr)


if __name__ == "__main__":
    main()
