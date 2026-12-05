"""NEWI-42 ETF breadth and macro stress allocation."""

import numpy as np

from lane_n import CBOE, TREASURY, available_cboe, available_spread, evaluate, main, read_train, signal_days
from newi35 import START, SYMBOLS


AXES = ((63, 126, 189), (20, 25, 30, 35))
GROWTH = ("DIA", "EEM", "EFA", "IWM", "MDY", "QQQ", "SPY")
GROWTH_MASK = np.array([ticker in GROWTH for ticker in SYMBOLS])


def targets(closes, vix, spread, days, lookback, threshold):
    trend = closes.loc[:, list(GROWTH)].pct_change(lookback, fill_method=None).iloc[days]
    vix, spread = vix.iloc[days].to_numpy(), spread.iloc[days].to_numpy()
    if not (np.isfinite(trend.to_numpy()).all() and np.isfinite(vix).all() and np.isfinite(spread).all()):
        raise ValueError("missing or invalid NEWI-42 signal")
    breadth = (trend > 0).sum(axis=1).to_numpy() >= 4
    calm = (vix < threshold) & (spread > 0)
    growth = 0.2 + 0.3 * (breadth.astype(int) + calm.astype(int))
    return np.where(GROWTH_MASK, growth[:, None] / 7, (1 - growth[:, None]) / 4)


def run(opens, closes, snapshots):
    cboe = read_train(snapshots[CBOE], CBOE, ["index", "close"])
    treasury = read_train(snapshots[TREASURY], TREASURY, ["2_yr", "10_yr"])
    vix = available_cboe(cboe, closes.index, ("VIX",))["VIX"]
    spread = available_spread(treasury, closes.index)
    days = signal_days(closes.index, START, max(AXES[0]))
    return evaluate(opens, closes, AXES, days,
                    lambda lookback, threshold: targets(closes, vix, spread, days, lookback, threshold), (2008, 2018))


if __name__ == "__main__":
    main("42", (CBOE, TREASURY), run)
