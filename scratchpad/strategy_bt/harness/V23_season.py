"""V23: KR Nov-to-May seasonality rule (PREREG E3-J) on the US Mkt-RF+RF index.
Prereg: docs/research/V23_PREREG_season_us.md. Holdout after 2018-10-26 is dropped at load."""
import csv, os, json, datetime as dt
import numpy as np

HOLDOUT_END = dt.date(2018, 10, 26)
ROOT = os.environ["TRADING_DATA_DIR"]
CSV = ROOT + "/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv"
OUT = ROOT + "/cache/v23_20261224/result.json"
V16_OUT = ROOT + "/cache/v16_20261224/result.json"
COST = 0.0020
COST_REPORT = 0.0005
SPLIT = dt.date(1990, 1, 1)

def load():
    days, mkt, rf = [], [], []
    with open(CSV, encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) != 5 or not row[0].strip().isdigit():
                continue
            d = dt.datetime.strptime(row[0].strip(), "%Y%m%d").date()
            if d > HOLDOUT_END:
                continue
            m, r = float(row[1]), float(row[4])
            assert m > -99 and r > -99, ("missing value", d)
            days.append(d); mkt.append(m / 100); rf.append(r / 100)
    assert all(days[i] < days[i + 1] for i in range(len(days) - 1))
    assert max(days) == HOLDOUT_END, ("max date", max(days))
    return np.array(days), np.array(mkt), np.array(rf)

def season_weights(days):
    """Signal weight at close t: 1 from the first Nov trading-day close up to the first May close."""
    first = {}
    for i, d in enumerate(days):
        first.setdefault((d.year, d.month), i)
    w = np.zeros(len(days)); trades = []
    for y in range(days[0].year, days[-1].year):
        a, b = first.get((y, 11)), first.get((y + 1, 5))
        if a is None or b is None:
            continue
        w[a:b] = 1.0
        trades.append((str(days[a]), str(days[b])))
    return w, trades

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
    w, trades = season_weights(days)
    T = len(days)
    rule = rule_log(w, mkt, rf, COST); bh = bh_log(mkt, rf, COST)
    c_r, m_r = stats(rule, days); c_b, m_b = stats(bh, days)
    v16 = json.load(open(V16_OUT, encoding="utf-8"))
    assert abs(c_b - v16["bh"]["cagr"]) < 1e-9, ("bh does not reproduce V16", c_b, v16["bh"]["cagr"])
    periods = []
    for idx in np.array_split(np.arange(T), 3):
        cr, mr = stats(rule[idx], days[idx]); cb, mb = stats(bh[idx], days[idx])
        periods.append({"from": str(days[idx][0]), "to": str(days[idx][-1]), "rule_cagr": cr, "bh_cagr": cb, "rule_mdd": mr, "bh_mdd": mb, "cagr_pass": cr > cb})
    claim_a = c_r > c_b and sum(q["cagr_pass"] for q in periods) >= 2
    pval = boot_p(rule - bh)
    c5, _ = stats(rule_log(w, mkt, rf, COST_REPORT), days)
    subs = {}
    for name, mask in (("pre1990", np.array([d < SPLIT for d in days])), ("post1990", np.array([d >= SPLIT for d in days]))):
        cr, mr = stats(rule[mask], days[mask]); cb, mb = stats(bh[mask], days[mask])
        subs[name] = {"from": str(days[mask][0]), "to": str(days[mask][-1]), "rule_cagr": cr, "bh_cagr": cb, "rule_mdd": mr, "bh_mdd": mb, "cagr_above_bh": cr > cb}
    res = {"prereg": "docs/research/V23_PREREG_season_us.md", "span": [str(days[0]), str(days[-1])],
           "rows": T, "holdout_max_date_loaded": str(days[-1]), "trades": len(trades),
           "first_trade": trades[0], "last_trade": trades[-1],
           "rule": {"cagr": c_r, "mdd": m_r}, "bh": {"cagr": c_b, "mdd": m_b}, "rule_cagr_5bp": c5,
           "periods": periods, "subspans": subs, "boot_p_rule_minus_bh": pval,
           "claimA_return": "PASS" if claim_a else "FAIL",
           "mdd_rule_minus_bh_points": round((abs(m_b) - abs(m_r)) * 100, 2)}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f: json.dump(res, f, indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))

if __name__ == "__main__":
    main()
