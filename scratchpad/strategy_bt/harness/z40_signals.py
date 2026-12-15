"""One-sided, causal daily factor scores."""
import numpy as np
import pandas as pd

from z37_portfolio import smooth

WINDOWS = {
    "max": (14, 28), "skew": (28, 56), "ivol": (28, 56), "beta": (28, 56),
    "amihud": (14, 28), "funding_level": (28, 56), "funding_change": (7, 14),
    "high52": (364, 365), "price": (7, 28),
}
FAMILY = tuple((name, days) for name, windows in WINDOWS.items() for days in windows)


def positive_frame(values, active):
    return pd.DataFrame(np.where(active & np.isfinite(values) & (values > 0), values, np.nan))


def market_regression(returns, btc, days):
    # Identical windows for all moments, including missing days in either series.
    x = pd.DataFrame(np.where(returns.notna(), btc[:, None], np.nan),
                     index=returns.index, columns=returns.columns)
    y = returns.where(x.notna()).rolling(days)
    variance = x.rolling(days).var()
    covariance = y.cov(x)
    beta = covariance / variance.where(variance > 0)
    residual = (y.var() - covariance * beta).clip(lower=0) * (days - 1) / (days - 2)
    return beta, np.sqrt(residual)


def scores(source, spot_close):
    active = source.tradable[:-1]
    close = positive_frame(source.closes[:-1], active)
    returns = close / close.shift() - 1
    btc = np.r_[np.nan, spot_close[1:] / spot_close[:-1] - 1]
    dollar_volume = positive_frame(source.qvol_eff, active)
    funding = pd.DataFrame(np.where(active & np.isfinite(source.funding), source.funding, np.nan))
    regressions = {days: market_regression(returns, btc, days) for days in WINDOWS["beta"]}
    out = {}
    for name, days in FAMILY:
        daily = returns.rolling(days)
        rates = funding.rolling(days).mean()
        metrics = {
            "max": lambda: -daily.max(),
            "skew": lambda: -daily.skew(),
            "ivol": lambda: -regressions[days][1],
            "beta": lambda: -regressions[days][0],
            "amihud": lambda: (returns.abs() / dollar_volume).rolling(days).mean(),
            "funding_level": lambda: -rates,
            "funding_change": lambda: rates.shift(days) - rates,
            "high52": lambda: close / close.rolling(days).max(),
            "price": lambda: close.rolling(days).median(),
        }
        out[name, days] = smooth(metrics[name]().to_numpy(), 7)
    return out
