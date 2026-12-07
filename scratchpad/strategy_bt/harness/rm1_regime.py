"""Fixed prior-close market regime rule for RM1 TRAIN NAVs."""
from __future__ import annotations

import numpy as np
import pandas as pd

from rm1_benchmark import ANNUAL, WINDOWS, validate_nav

TREND = 63
VOLATILITY = 20
DRAWDOWN = -.10
VOL_LIMIT = {"coin": .85, "us": .30, "kr": .30}


def label_regimes(nav: pd.Series, market: str) -> pd.Series:
    """Label session t using the benchmark's closes through t-1."""
    validate_nav(nav, market)
    levels = nav.loc[WINDOWS[market][0]:]
    moving_average = levels.rolling(TREND).mean()
    drawdown = levels / levels.rolling(TREND).max() - 1
    vol = levels.pct_change().rolling(VOLATILITY).std() * np.sqrt(ANNUAL[market])
    stressed = (drawdown <= DRAWDOWN) | (vol >= VOL_LIMIT[market])
    ready = moving_average.notna() & vol.notna()
    labels = pd.Series(np.select(
        [~ready, (levels < moving_average) & stressed, (levels > moving_average) & ~stressed],
        ["warmup", "bear", "bull"], default="sideways"), index=levels.index)
    return labels.shift(1, fill_value="warmup").rename("regime")


def summarize_regimes(labels: pd.Series) -> dict:
    intervals = [
        {"label": chunk.iloc[0], "start": str(chunk.index[0].date()),
         "end": str(chunk.index[-1].date()), "days": len(chunk)}
        for _, chunk in labels.groupby(labels.ne(labels.shift()).cumsum())
    ]
    return {"days": {k: int(labels.eq(k).sum()) for k in ("bull", "bear", "sideways", "warmup")},
            "intervals": intervals}
