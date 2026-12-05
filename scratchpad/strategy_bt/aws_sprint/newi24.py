"""NEWI-24 Cboe relative implied-volatility allocation."""

import numpy as np

from lane_n import CBOE, available_cboe, evaluate, main, read_train, signal_days
from newi35 import SYMBOLS


AXES = ((21, 42, 63, 84), (20, 25, 30, 35))
INDICES = ("VXD", "VXEEM", "VXN", "VIX")
CHOICES = [SYMBOLS.index(ticker) for ticker in ("DIA", "EEM", "QQQ", "SPY")]


def targets(relative, vix, days, lookback, threshold):
    window = relative.rolling(lookback)
    z = ((relative - window.mean()) / window.std()).iloc[days].to_numpy()
    if not np.isfinite(z).all() or not np.isfinite(vix.iloc[days]).all():
        raise ValueError("missing or invalid NEWI-24 signal")
    rank = np.column_stack((z, np.zeros(len(days))))
    winners = np.asarray(CHOICES)[rank.argmin(axis=1)]
    defensive = np.where(vix.iloc[days] >= threshold, 0.4, 0.0)
    weights = np.zeros((len(days), len(SYMBOLS)))
    weights[np.arange(len(days)), winners] = 1 - defensive
    weights[:, SYMBOLS.index("IEF")] = defensive
    return weights


def run(opens, closes, snapshots):
    opens, closes = opens.loc["2011-04-01":], closes.loc["2011-04-01":]
    cboe = read_train(snapshots[CBOE], CBOE, ["index", "close"])
    published = available_cboe(cboe, closes.index, INDICES)
    vix = published["VIX"]
    relative = published.loc[:, list(INDICES[:-1])].div(vix, axis=0)
    days = signal_days(closes.index, "2011-04-01", max(AXES[0]))
    return evaluate(opens, closes, AXES, days,
                    lambda lookback, threshold: targets(relative, vix, days, lookback, threshold), (2018,))


if __name__ == "__main__":
    main("24", (CBOE,), run)
