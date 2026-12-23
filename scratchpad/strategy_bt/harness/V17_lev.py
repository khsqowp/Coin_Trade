"""V17: F4 at 2x exposure on US Mkt-RF+RF. Prereg: docs/research/V17_PREREG_f4_leveraged_us.md (0caf205).
Loader (holdout 2018-10-26 dropped), F4 signals, lag rule and bootstrap come from the V16 runner."""
import os, json, datetime as dt
import numpy as np
from V16_f4_us import load, signals_at, stats, boot_p, bh_log, HOLDOUT_END, ROOT

LEV = 2.0
BORROW_SPREAD = 0.01 / 252          # RF + 1.0% a year, applied per trading day
COST, COST_20, COST_5 = 0.0010, 0.0020, 0.0005   # 10bp main, 20bp and 5bp reported
OUT = ROOT + "/cache/v17_20261224/result.json"

def lev_daily(W, mkt, rf):
    """Index weight W, cash 1-W earns rf, borrowed part (W-1) pays rf + spread."""
    return W * mkt + rf - np.maximum(W - 1, 0) * BORROW_SPREAD

def lev_rule_log(W, mkt, rf, cost):
    held = np.r_[0.0, 0.0, W[:-2]]   # weight at close t earns return of day t+2
    turn = np.abs(np.diff(np.r_[0.0, held]))
    return np.log1p(lev_daily(held, mkt, rf) - cost * turn)

def main():
    days, mkt, rf = load()
    assert days[-1] == HOLDOUT_END, ("max date", days[-1])
    p = np.cumprod(1 + mkt + rf)
    W = LEV * signals_at(p)
    K = 6000
    assert np.array_equal(W[:K], LEV * signals_at(p[:K])), "weight at t uses data after t"
    h = float(lev_daily(np.array(2.0), 0.01, 0.0001))   # hand example: 0.0201 - 0.01/252
    assert abs(h - 0.0200603175) < 1e-9, h
    T = len(days)
    rule = lev_rule_log(W, mkt, rf, COST); bh = bh_log(mkt, rf, COST)
    c_r, m_r = stats(rule, days); c_b, m_b = stats(bh, days)
    periods = []
    for idx in np.array_split(np.arange(T), 3):
        cr, mr = stats(rule[idx], days[idx]); cb, mb = stats(bh[idx], days[idx])
        periods.append({"from": str(days[idx][0]), "to": str(days[idx][-1]), "rule_cagr": cr, "bh_cagr": cb,
                        "rule_mdd": mr, "bh_mdd": mb, "cagr_pass": cr > cb})
    n_pass = sum(q["cagr_pass"] for q in periods)
    verdict = "PASS" if (c_r > c_b and m_r >= m_b and n_pass >= 2) else "FAIL"
    pval = boot_p(rule - bh)
    c20, _ = stats(lev_rule_log(W, mkt, rf, COST_20), days)
    c5, _ = stats(lev_rule_log(W, mkt, rf, COST_5), days)
    res = {"prereg": "docs/research/V17_PREREG_f4_leveraged_us.md @0caf205", "span": [str(days[0]), str(days[-1])],
           "rows": T, "holdout_max_date_loaded": str(days[-1]), "lev": LEV,
           "rule": {"cagr": c_r, "mdd": m_r}, "bh": {"cagr": c_b, "mdd": m_b},
           "rule_cagr_20bp": c20, "rule_cagr_5bp": c5, "periods": periods, "periods_cagr_above": n_pass,
           "boot_p_growth_above_bh": pval, "verdict": verdict,
           "mdd_gap_points": round((abs(m_b) - abs(m_r)) * 100, 2)}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))

if __name__ == "__main__":
    main()
