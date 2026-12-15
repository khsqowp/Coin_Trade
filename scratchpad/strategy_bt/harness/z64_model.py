"""Z64 spot-only feature cube: the 31 Z43 features computable without volume or funding.

Reuses Z43 label, standardisation and estimator code unchanged. Dropped vs Z43 (18):
base-volume diffs and all funding features. Causality: every column at day t uses data <= t.
"""
import numpy as np
import pandas as pd

from z43_model import HORIZONS, WINDOWS, fit, outcomes, percentile, split  # noqa: F401

N_FEATURES = 31
GRID = {"ridge": 100, "gbm": 24}  # frozen Z43 final hyperparameters, no re-tuning


def features(source, panel, spot):
    size = len(panel.dates) - 1
    active = panel.tradable[:size]
    eligible = active & panel.eligible[:size]

    def frame(values):
        valid = active & np.isfinite(values)
        logged = np.log(np.where(valid & (values > 0), values, np.nan))
        return pd.DataFrame(np.where(valid, logged, np.nan))

    close, quote = frame(source.closes[:size]), frame(source.qvol_eff[:size])
    returns = close.diff()
    btc = pd.Series(np.log(spot.closes[:size, 0]))
    out = [x.diff(k).to_numpy() for x in (close, quote) for k in WINDOWS]
    out += [returns.rolling(k).std().to_numpy() for k in WINDOWS[1:]]
    state = [*(btc.diff(k) for k in WINDOWS), *(btc.diff().rolling(k).std() for k in (7, 28))]
    out += [np.broadcast_to(series.to_numpy()[:, None], active.shape) for series in state]
    out += [percentile(np.where(eligible, x.diff(k), np.nan)) for x in (close, quote) for k in WINDOWS]
    ready = eligible & (close.rolling(29).count().to_numpy() == 29)
    values = np.stack(out, axis=-1)
    if values.shape[-1] != N_FEATURES:
        raise ValueError("Z64 feature contract")
    return values, ready


__all__ = ["HORIZONS", "GRID", "N_FEATURES", "features", "fit", "outcomes", "split"]
