import json
import numpy as np
import pandas as pd

D = "/home/noroot/CODE/Coin_Trade/trading_data/external/equities/us/"
DAYS = 365.0
out = {}


def load(path, ticker, col="adj_close"):
    d = pd.read_parquet(path, columns=["ticker", "date", col])
    s = d[d.ticker == ticker].set_index("date")[col].sort_index().astype(float)
    return s[~s.index.duplicated()]


def stats(price, start, end):
    p = price[(price.index >= start) & (price.index <= end)]
    r = p.pct_change().dropna()
    span = (p.index[-1] - p.index[0]).days
    cagr = (p.iloc[-1] / p.iloc[0]) ** (DAYS / span) - 1
    mdd = float((p / p.cummax() - 1).min())
    return {"start": str(p.index[0].date()), "end": str(p.index[-1].date()),
            "days": int(len(r)), "cagr_bh": float(cagr),
            "vol": float(r.std() * np.sqrt(DAYS)), "mdd_bh": mdd}


def regimes(price, start, end, up, dn):
    rd = price.pct_change()
    tr90 = price.pct_change(90).shift(1)
    m = (rd.index >= start) & (rd.index <= end)
    lab = pd.Series("sideways", index=rd.index, dtype=object)
    lab[tr90 > up] = "bull"
    lab[tr90 < dn] = "bear"
    base = rd[m].dropna()
    res = {}
    for k in ["bull", "bear", "sideways"]:
        x = rd[m & (lab == k)].dropna()
        res[k] = {"share_days": float(len(x) / len(base)), "n": int(len(x)),
                  "annualised_arith": float(x.mean() * DAYS)}
    return res


def sim(price, start, end, cost, kind, target_vol=None):
    rd = price.pct_change()
    m = (rd.index >= start) & (rd.index <= end)
    r = rd[m].dropna()
    idx = r.index
    tr90 = price.pct_change(90).shift(1).reindex(idx)
    vol30 = (rd.rolling(30).std() * np.sqrt(DAYS)).shift(1).reindex(idx)
    if kind == "bh":
        e = pd.Series(1.0, index=idx)
    elif kind == "const50":
        e = pd.Series(0.5, index=idx)
    elif kind == "binary90":
        e = (tr90 > 0).astype(float)
    else:
        e = (target_vol / vol30).clip(0, 1).fillna(0)
    e = e.astype(float)
    de = e.diff().abs().fillna(e.iloc[0])
    strat = e * r - de * cost
    eq = (1 + strat).cumprod()
    span = (idx[-1] - idx[0]).days
    return {"cagr": float(eq.iloc[-1] ** (DAYS / span) - 1),
            "vol": float(strat.std() * np.sqrt(DAYS)),
            "mdd": float((eq / eq.cummax() - 1).min()),
            "turnover_per_yr": float(de.sum() * DAYS / len(de)),
            "mean_exposure": float(e.mean())}


cs, ce = "2020-07-01", "2023-10-31"
cp = load(D + "yahoo_daily_crypto_yf.parquet", "BTC-USD")
cp = cp[cp.index >= "2019-06-01"]
ep = load(D + "yahoo_daily_crypto_yf.parquet", "ETH-USD")
ep = ep[ep.index >= "2019-06-01"]
out["coin_bh"] = {"BTC": stats(cp, cs, ce), "ETH": stats(ep, cs, ce)}
out["coin_regimes"] = {"BTC": regimes(cp, cs, ce, 0.20, -0.20), "ETH": regimes(ep, cs, ce, 0.20, -0.20)}
out["coin_sim_BTC"] = {k: sim(cp, cs, ce, 0.0006, k, 0.40) for k in ["bh", "const50", "binary90", "voltarget"]}
out["coin_sim_ETH"] = {k: sim(ep, cs, ce, 0.0006, k, 0.40) for k in ["bh", "const50", "binary90", "voltarget"]}

us, ue = "2002-07-01", "2018-10-26"
sp = load(D + "yahoo_daily_us_etf.parquet", "SPY")
sp = sp[sp.index >= "2002-01-01"]
out["us_bh"] = {"SPY": stats(sp, us, ue)}
out["us_regimes"] = {"SPY": regimes(sp, us, ue, 0.10, -0.10)}
out["us_sim_SPY"] = {k: sim(sp, us, ue, 0.0005, k, 0.10) for k in ["bh", "const50", "binary90", "voltarget"]}
out["carry_margin_L_max"] = {str(r): 1 / (r + 0.055) for r in [1.145, 1.73]}
print(json.dumps(out, indent=1))
