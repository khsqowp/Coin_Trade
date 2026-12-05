"""NEWI-43 continuous logistic SPY-core tilt driven by log(VIX) and 10Y velocity."""

import numpy as np

from lane_q import (CBOE, TREASURY, available_cboe, available_treasury_series,
                    evaluate, main, read_train, signal_days)
from newi35 import START, SYMBOLS


AXES = ((63, 126, 252), (0.5, 1.0, 1.5, 2.0))
AXIS_NAMES = ("lookback", "steepness")
RATE_DIFF = 20
WARMUP = 272
IDX_SPY = SYMBOLS.index("SPY")
IDX_QQQ = SYMBOLS.index("QQQ")
IDX_TLT = SYMBOLS.index("TLT")
IDX_GLD = SYMBOLS.index("GLD")


def _zscore(series, lookback, days):
    window = series.rolling(lookback, min_periods=lookback)
    mean = window.mean().iloc[days].to_numpy(dtype=float)
    std = window.std(ddof=1).iloc[days].to_numpy(dtype=float)
    vals = series.iloc[days].to_numpy(dtype=float)
    if not (np.isfinite(vals).all() and np.isfinite(mean).all() and np.isfinite(std).all()) or (std <= 0).any():
        raise ValueError("missing or invalid NEWI-43 signal")
    z = (vals - mean) / std
    if not np.isfinite(z).all():
        raise ValueError("non-finite NEWI-43 z-score")
    return z


def _sigmoid(x):
    out = np.empty_like(x, dtype=float)
    pos = x >= 0
    out[pos] = 1.0 / (1.0 + np.exp(-x[pos]))
    exp_neg = np.exp(x[~pos])
    out[~pos] = exp_neg / (1.0 + exp_neg)
    return out


def targets(log_vix, dy20, days, lookback, steepness):
    z_vix = _zscore(log_vix, lookback, days)
    z_rate = _zscore(dy20, lookback, days)
    score = -0.5 * (z_vix + z_rate)
    alpha = _sigmoid(steepness * score)
    if not np.isfinite(alpha).all():
        raise ValueError("non-finite NEWI-43 alpha")
    weights = np.zeros((len(days), len(SYMBOLS)), dtype=float)
    weights[:, IDX_SPY] = 0.60
    weights[:, IDX_QQQ] = 0.40 * alpha
    weights[:, IDX_TLT] = 0.20 * (1.0 - alpha)
    weights[:, IDX_GLD] = 0.20 * (1.0 - alpha)
    return weights


def run(opens, closes, snapshots):
    cboe = read_train(snapshots[CBOE], CBOE, ["index", "close"])
    treasury = read_train(snapshots[TREASURY], TREASURY, ["10_yr"])
    vix = available_cboe(cboe, closes.index, ("VIX",))["VIX"]
    y10 = available_treasury_series(treasury, closes.index, "10_yr")
    log_vix = np.log(vix)
    dy20 = y10.diff(RATE_DIFF)
    days = signal_days(closes.index, START, WARMUP)
    return evaluate(
        opens, closes, AXES, AXIS_NAMES, days,
        lambda lb, k: targets(log_vix, dy20, days, lb, k),
        (2008, 2018),
    )


if __name__ == "__main__":
    main("43", (CBOE, TREASURY), run)
