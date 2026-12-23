"""V16: frozen F4 rule (SMA50/100/200 + 30d momentum, equal weight, one-day lag, 20bp) on the US Mkt-RF+RF total-return index.
Prereg: docs/research/V16_PREREG_f4_us_long.md (6d0c941). Holdout after 2018-10-26 is dropped at load."""
import csv, os, json, datetime as dt
import numpy as np

HOLDOUT_END = dt.date(2018, 10, 26)
ROOT = os.environ["TRADING_DATA_DIR"]
CSV = ROOT + "/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv"
OUT = ROOT + "/cache/v16_20261224/result.json"
COST = 0.0020          # prereg claim cost
COST_REPORT = 0.0005   # reported only

def load():
    days, mkt, rf = [], [], []
    with open(CSV, encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) != 5 or not row[0].strip().isdigit():
                continue
            d = dt.datetime.strptime(row[0].strip(), "%Y%m%d").date()
            if d > HOLDOUT_END:
                continue  # closed holdout: removed before anything is computed
            m, r = float(row[1]), float(row[4])
            assert m > -99 and r > -99, ("missing value", d)
            days.append(d); mkt.append(m / 100); rf.append(r / 100)
    assert all(days[i] < days[i + 1] for i in range(len(days) - 1))
    assert max(days) == HOLDOUT_END, ("max date", max(days))
    return np.array(days), np.array(mkt), np.array(rf)

def signals_at(p):
    """Share of the four signals on at each close t; uses p[:t+1] only."""
    T = len(p); sig = np.zeros((4, T), bool)
    for k, n in enumerate((50, 100, 200)):
        for t in range(n - 1, T):
            sig[k, t] = p[t] > p[t - n + 1:t + 1].mean()
    sig[3, 30:] = p[30:] > p[:-30]
    return sig.mean(0)

def causality_check(p, K=6000):
    full, part = signals_at(p), signals_at(p[:K])
    assert np.array_equal(full[:K], part), "signal at t uses data after t"

def rule_log(w, mkt, rf, cost):
    held = np.r_[0.0, 0.0, w[:-2]]             # close t weight earns return of day t+2
    gross = held * mkt + rf
    turn = np.abs(np.diff(np.r_[0.0, held]))
    return np.log1p(gross - cost * turn)

def bh_log(mkt, rf, cost):
    lr = np.log1p(mkt + rf); lr[0] += np.log1p(-cost)
    return lr

def stats(lr, days):
    eq = np.r_[0.0, np.cumsum(lr)]
    years = (days[-1] - days[0]).days / 365.25
    cagr = float(np.expm1(eq[-1] / years))
    mdd = float(np.expm1((eq - np.maximum.accumulate(eq)).min()))
    return cagr, mdd

def boot_p(x, B=2000, b=20, seed=61):
    rng = np.random.default_rng(seed); n = len(x); xc = x - x.mean(); obs = x.mean(); cnt = 0
    for _ in range(B):
        starts = rng.random(n) < 1.0 / b; starts[0] = True
        last = np.maximum.accumulate(np.where(starts, np.arange(n), 0))
        heads = rng.integers(0, n, size=n)
        idx = (heads[last] + np.arange(n) - last) % n
        cnt += xc[idx].mean() >= obs
    return cnt / B

def main():
    days, mkt, rf = load()
    p = np.cumprod(1 + mkt + rf)
    causality_check(p)
    w = signals_at(p)
    T = len(days)
    rule = rule_log(w, mkt, rf, COST); bh = bh_log(mkt, rf, COST)
    c_r, m_r = stats(rule, days); c_b, m_b = stats(bh, days)
    periods = []
    for idx in np.array_split(np.arange(T), 3):
        cr, mr = stats(rule[idx], days[idx]); cb, mb = stats(bh[idx], days[idx])
        periods.append({"from": str(days[idx][0]), "to": str(days[idx][-1]), "rule_cagr": cr, "bh_cagr": cb, "rule_mdd": mr, "bh_mdd": mb, "cagr_pass": cr > cb})
    claim_a = c_r > c_b and sum(q["cagr_pass"] for q in periods) >= 2
    claim_b = (abs(m_b) - abs(m_r)) >= 0.15
    pval = boot_p(rule - bh)
    c5, _ = stats(rule_log(w, mkt, rf, COST_REPORT), days)
    res = {"prereg": "docs/research/V16_PREREG_f4_us_long.md @6d0c941", "span": [str(days[0]), str(days[-1])],
           "rows": T, "holdout_max_date_loaded": str(days[-1]),
           "rule": {"cagr": c_r, "mdd": m_r}, "bh": {"cagr": c_b, "mdd": m_b}, "rule_cagr_5bp": c5,
           "periods": periods, "boot_p_growth_above_bh": pval,
           "claimA_return": "PASS" if claim_a else "FAIL", "claimB_drawdown": "PASS" if claim_b else "FAIL",
           "mdd_reduction_points": round((abs(m_b) - abs(m_r)) * 100, 2)}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f: json.dump(res, f, indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))

if __name__ == "__main__":
    main()
