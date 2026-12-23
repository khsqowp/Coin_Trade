"""V18: French 30 industry momentum (VW daily, 12-1, top 5 equal, entry +1 day) gated by the V16 F4 share.
Prereg: docs/research/V18_PREREG_industry_momentum_gated.md @0caf205. Rows after 2018-10-26 dropped on load."""
import csv, os, sys, json, hashlib, datetime as dt
import importlib.util
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("V16", os.path.join(HERE, "V16_f4_us.py"))
V16 = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(V16)

HOLDOUT_END = dt.date(2018, 10, 26)
ROOT = os.environ["TRADING_DATA_DIR"]
IND_DIR = ROOT + "/external/french/raw_zip_v18_20261224/extracted"
IND_CSV = IND_DIR + "/30_Industry_Portfolios_Daily.csv"
OUT = ROOT + "/cache/v18_20261224/result.json"
COST, COST_REPORT, N_TOP, K_LAG = V16.COST, V16.COST_REPORT, 5, 2   # K_LAG = V16 convention (decide at t, earn at t+2)

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
    return h.hexdigest()

def load_ind():
    """Value-weighted block only. Missing -99.99 -> NaN. Rows after holdout dropped before any float conversion."""
    lines = open(IND_CSV, encoding="utf-8").read().splitlines()
    s = next(i for i, l in enumerate(lines) if "Average Value Weighted Returns -- Daily" in l)
    assert len(lines[s + 1].split(",")) - 1 == 30, "expected 30 industries"
    days, rows = [], []
    for l in lines[s + 2:]:
        parts = [x.strip() for x in l.split(",")]
        if len(parts) != 31 or len(parts[0]) != 8 or not parts[0].isdigit():
            break  # end of VW block
        d = dt.datetime.strptime(parts[0], "%Y%m%d").date()
        if d > HOLDOUT_END:
            continue  # closed holdout: removed before anything is computed
        vals = []
        for x in parts[1:]:
            v = float(x)
            assert v != -999, ("-999 code found", d)
            vals.append(np.nan if v == -99.99 else v / 100)
        rows.append(vals); days.append(d)
    R = np.array(rows)
    assert all(days[i] < days[i + 1] for i in range(len(days) - 1))
    assert max(days) == HOLDOUT_END, ("max date", max(days))
    return np.array(days), R

def monthly(days, R):
    keys = np.array([d.year * 12 + d.month for d in days])
    ends = np.r_[np.nonzero(np.diff(keys))[0], len(days) - 1]
    starts = np.r_[0, ends[:-1] + 1]
    M = np.array([np.prod(1 + R[a:b + 1], axis=0) - 1 for a, b in zip(starts, ends)])  # NaN propagates
    return ends, M

def sleeve(days, R):
    """T x 30 weights, equal 1/5 on top 5 by months t-12..t-1 return (month t skipped); cash if <5 eligible.
    Decision at month-end index e is effective from index e+K_LAG."""
    T = len(days); ends, M = monthly(days, R)
    E, V = [], []
    for k in range(12, len(ends) - 1):  # last (partial) month is never a decision month
        mom = np.prod(1 + M[k - 12:k], axis=0) - 1
        ok = np.isfinite(mom)
        v = np.zeros(R.shape[1])
        if ok.sum() >= N_TOP:
            top = np.argsort(-np.where(ok, mom, -np.inf))[:N_TOP]
            v[top] = 1.0 / N_TOP
        E.append(ends[k] + K_LAG); V.append(v)
    E = np.array(E); V = np.array(V)
    j = np.searchsorted(E, np.arange(T), side="right") - 1
    H = np.where((j >= 0)[:, None], V[np.maximum(j, 0)], 0.0)
    assert not np.isnan(R[H > 0]).any(), "held industry has missing return"
    return H

def port_log(Sh, H, R, rf, cost):
    """Exposure Sh (T,) scales sleeve H; the rest earns rf. Cost per unit traded (sum |dh|)."""
    h = Sh[:, None] * H
    gross = np.where(H > 0, h * R, 0.0).sum(1) + (1 - Sh) * rf
    turn = np.abs(np.diff(np.r_[np.zeros((1, H.shape[1])), h], axis=0)).sum(1)
    return np.log1p(gross - cost * turn)

def build(days, mkt, rf, R):
    w = V16.signals_at(np.cumprod(1 + mkt + rf))
    Sh = np.r_[0.0, 0.0, w[:-K_LAG]]
    H = sleeve(days, R)
    return Sh, H

def causality_check(days, mkt, rf, R, K=6000):
    """Look-ahead assert: prefix recompute must match full recompute for all decisions effective before K-2."""
    Sh_f, H_f = build(days, mkt, rf, R)
    Sh_p, H_p = build(days[:K], mkt[:K], rf[:K], R[:K])
    assert np.array_equal(Sh_f[:K - K_LAG], Sh_p[:K - K_LAG]), "F4 share uses data after t"
    assert np.array_equal(H_f[:K - K_LAG], H_p[:K - K_LAG]), "industry sleeve uses data after t"

def main():
    days_f, mkt, rf = V16.load()
    days_i, R = load_ind()
    assert days_f.tolist() == days_i.tolist(), "calendar mismatch between factor and industry files"
    days = days_f; T = len(days)
    causality_check(days, mkt, rf, R)
    Sh, H = build(days, mkt, rf, R)
    ones = np.ones(T)
    gated = port_log(Sh, H, R, rf, COST)
    ungated = port_log(ones, H, R, rf, COST)
    bh = V16.bh_log(mkt, rf, COST)
    c_g, m_g = V16.stats(gated, days); c_b, m_b = V16.stats(bh, days)
    c_u, m_u = V16.stats(ungated, days)
    periods = []
    for idx in np.array_split(np.arange(T), 3):
        cg, mg = V16.stats(gated[idx], days[idx]); cb, mb = V16.stats(bh[idx], days[idx])
        periods.append({"from": str(days[idx][0]), "to": str(days[idx][-1]), "gated_cagr": cg, "bh_cagr": cb,
                        "gated_mdd": mg, "bh_mdd": mb, "cagr_pass": cg > cb})
    n_pass = sum(q["cagr_pass"] for q in periods)
    claim_a = c_g > c_b and n_pass >= 2
    claim_b = (abs(m_b) - abs(m_g)) >= 0.15
    gated5, _ = V16.stats(port_log(Sh, H, R, rf, COST_REPORT), days)
    res = {"prereg": "docs/research/V18_PREREG_industry_momentum_gated.md @0caf205",
           "verdict": "PASS" if (claim_a and claim_b) else "FAIL",
           "span": [str(days[0]), str(days[-1])], "rows": T, "holdout_max_date_loaded": str(days[-1]),
           "gated": {"cagr": c_g, "mdd": m_g}, "bh": {"cagr": c_b, "mdd": m_b},
           "ungated_reported": {"cagr": c_u, "mdd": m_u}, "gated_cagr_5bp": gated5,
           "periods": periods, "claimA_return": "PASS" if claim_a else "FAIL",
           "claimB_drawdown": "PASS" if claim_b else "FAIL",
           "mdd_reduction_points": round((abs(m_b) - abs(m_g)) * 100, 2),
           "boot_p_gated_above_bh": V16.boot_p(gated - bh),
           "sha256": {"ff_factors_csv": sha256(V16.CSV), "ind30_daily_csv": sha256(IND_CSV),
                      "ind30_daily_zip": sha256(IND_DIR + "/../30_Industry_Portfolios_daily_CSV.zip")}}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f: json.dump(res, f, indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))

if __name__ == "__main__":
    main()
