"""NEWI-23 Cboe VIX9D/VIX vs VIX3M/VIX1Y 2D term-structure kink allocation."""

import numpy as np

from lane_q import CBOE, available_cboe, evaluate, main, read_train, signal_days
from newi35 import SYMBOLS


AXES = ((0.95, 1.0, 1.05, 1.1), (0.92, 0.96, 1.0, 1.04))
AXIS_NAMES = ("front_threshold", "back_threshold")
INDICES = ("VIX9D", "VIX", "VIX3M", "VIX1Y")
START_DATE = "2011-01-04"
WARMUP = 5


def _weight_vec(**alloc):
    vec = np.zeros(len(SYMBOLS), dtype=float)
    for ticker, weight in alloc.items():
        vec[SYMBOLS.index(ticker)] = weight
    return vec


W_CALM = _weight_vec(SPY=0.60, QQQ=0.20, IEF=0.10, GLD=0.10)
W_FRONT_PANIC = _weight_vec(SPY=0.50, QQQ=0.50)
W_BACK_STRESS = _weight_vec(SPY=0.20, IEF=0.30, TLT=0.25, GLD=0.25)
W_SYSTEMIC = _weight_vec(IEF=1.0 / 3.0, TLT=1.0 / 3.0, GLD=1.0 / 3.0)


def targets(front, back, days, front_threshold, back_threshold):
    front_vals = front.iloc[days].to_numpy(dtype=float)
    back_vals = back.iloc[days].to_numpy(dtype=float)
    if not (np.isfinite(front_vals).all() and np.isfinite(back_vals).all()):
        raise ValueError("missing or invalid NEWI-23 signal")
    high_front = front_vals >= front_threshold
    high_back = back_vals >= back_threshold
    weights = np.empty((len(days), len(SYMBOLS)), dtype=float)
    weights[~high_front & ~high_back] = W_CALM
    weights[high_front & ~high_back] = W_FRONT_PANIC
    weights[~high_front & high_back] = W_BACK_STRESS
    weights[high_front & high_back] = W_SYSTEMIC
    return weights


def run(opens, closes, snapshots):
    opens, closes = opens.loc[START_DATE:], closes.loc[START_DATE:]
    cboe = read_train(snapshots[CBOE], CBOE, ["index", "close"])
    published = available_cboe(cboe, closes.index, INDICES)
    front = published["VIX9D"] / published["VIX"]
    back = published["VIX3M"] / published["VIX1Y"]
    days = signal_days(closes.index, START_DATE, WARMUP)
    return evaluate(
        opens, closes, AXES, AXIS_NAMES, days,
        lambda ft, bt: targets(front, back, days, ft, bt),
        (2018,),
    )


if __name__ == "__main__":
    main("23", (CBOE,), run)
