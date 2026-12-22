"""Descriptive only: BTC regime composition per window (prereg section 2). No strategy outcomes are computed."""
import json
import os

import numpy as np

import coin_l1_core as C


def main():
    D = C.load()
    btc = D["close"][:, 0]
    lab = C.labels(btc)
    dates = D["dates"]
    k0 = int(np.searchsorted(dates, C.E1_START))
    k2 = int(np.searchsorted(dates, C.E2_START))
    T = len(dates)
    assert dates[k0] == C.E1_START and dates[k2] == C.E2_START and dates[-1] == C.CUT
    out = {}
    for name, a, b in [("E1", k0, k2), ("E2", k2, T), ("E", k0, T)]:
        lp = lab[a - 1:b - 1]
        r = btc[a:b] / btc[a - 1:b - 1] - 1
        out[name] = {
            "first": str(dates[a]), "last": str(dates[b - 1]), "days": int(b - a),
            "bull_days": int((lp == "bull").sum()), "bear_days": int((lp == "bear").sum()),
            "side_days": int((lp == "side").sum()),
            "btc_mean_daily_ret_bull": round(float(r[lp == "bull"].mean()), 6),
            "btc_mean_daily_ret_bear": round(float(r[lp == "bear"].mean()), 6),
            "btc_mean_daily_ret_side": round(float(r[lp == "side"].mean()), 6),
            "regime_switches": int((lp[1:] != lp[:-1]).sum()),
            "btc_total_return": round(float(btc[b - 1] / btc[a - 1] - 1), 4),
        }
    # 2018 bear inside warm-up (not evaluated): days labelled bear before E1
    pre = lab[:k0]
    out["warmup_2018_2019_01_16"] = {"bear_days": int((pre == "bear").sum()), "days": int(k0)}
    path = os.path.join(os.environ["TRADING_DATA_DIR"], "L1_composition_20261222.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
