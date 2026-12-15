"""Causal feature cube and two deterministic multi-output estimators."""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import rankdata

HORIZONS = (1, 7)
WINDOWS = (1, 3, 7, 14, 28)
GRID = {"ridge": (10, 100), "gbm": (12, 24)}
FIRST, STEP, PURGE, VALIDATION = 365, 30, 5, 60


def percentile(values):
    ranks = rankdata(values, axis=1, nan_policy="omit")
    return (ranks - .5) / np.maximum(1, np.isfinite(values).sum(axis=1, keepdims=True))


def features(source, panel, spot):
    size = len(panel.dates) - 1
    active = panel.tradable[:size]
    eligible = active & panel.eligible[:size]

    def frame(values, logged=True):
        valid = active & np.isfinite(values)
        if logged:
            values = np.log(np.where(valid & (values > 0), values, np.nan))
        return pd.DataFrame(np.where(valid, values, np.nan))

    close, volume, quote = (frame(values) for values in
                            (source.closes[:size], source.volume, source.qvol_eff))
    funding = frame(source.funding, logged=False)
    btc = pd.Series(np.log(spot.closes[:size, 0]))
    returns = close.diff()
    out = [x.diff(k).to_numpy() for x in (close, volume, quote) for k in WINDOWS]
    out += [x.rolling(k).std().to_numpy() for x in (returns, funding) for k in WINDOWS[1:]]
    out += [funding.to_numpy(), *(funding.diff(k).to_numpy() for k in WINDOWS)]
    state = [*(btc.diff(k) for k in WINDOWS), *(btc.diff().rolling(k).std() for k in (7, 28))]
    out += [np.broadcast_to(series.to_numpy()[:, None], active.shape) for series in state]
    out += [percentile(np.where(eligible, x.diff(k), np.nan)) for x in (close, quote) for k in WINDOWS]
    out += [percentile(np.where(eligible, funding, np.nan)),
            *(funding.rolling(k).mean().to_numpy() for k in (7, 28))]
    ready = eligible & (close.rolling(29).count().to_numpy() == 29)
    return np.stack(out, axis=-1), ready


def outcomes(panel, ready):
    size = len(ready)
    opened = np.where(panel.tradable[:size] & (panel.opens[:size] > 0),
                      panel.opens[:size], np.nan)
    raw = np.full((*ready.shape, len(HORIZONS)), np.nan)
    for j, horizon in enumerate(HORIZONS):
        end = size - horizon - 1
        raw[:end, :, j] = np.where(ready[:end], opened[horizon+1:] / opened[1:-horizon] - 1, np.nan)
    ranks = np.stack([percentile(raw[..., j]) for j in range(len(HORIZONS))], axis=-1)
    return ranks, raw


def split(day):
    end = day - PURGE - max(HORIZONS)
    validation = end - VALIDATION
    inner = validation - PURGE - max(HORIZONS)
    if inner < 250:
        raise ValueError("minimum inner history is 250 days")
    return slice(0, inner), slice(validation, end), slice(0, end)


@dataclass(frozen=True)
class Model:
    mean: np.ndarray
    scale: np.ndarray
    bias: np.ndarray
    coefficients: np.ndarray | None
    trees: tuple

    def predict(self, values):
        x = standardize(values, self.mean, self.scale)
        if self.coefficients is not None:
            return self.bias + x @ self.coefficients
        result = np.broadcast_to(self.bias, (*x.shape[:-1], len(self.bias))).copy()
        for column, threshold, left, right in self.trees:
            result += np.where((x[..., column] <= threshold)[..., None], left, right)
        return result


def standardize(values, mean, scale):
    return np.clip(np.where(np.isfinite(values), (values - mean) / scale, 0.), -8., 8.)


def fit(values, ranks, kind, parameter):
    valid = np.isfinite(ranks).all(axis=-1)
    x, y = values[valid], ranks[valid]
    if np.count_nonzero(valid.any(axis=1)) < 250:
        raise ValueError("insufficient labeled days")
    finite = np.isfinite(x)
    mean = np.where(finite, x, 0.).sum(axis=0) / np.maximum(1, finite.sum(axis=0))
    scale = np.sqrt(np.where(finite, (x - mean) ** 2, 0.).sum(axis=0) /
                    np.maximum(1, finite.sum(axis=0)))
    scale = np.where(scale > 1e-12, scale, 1.)
    x = standardize(x, mean, scale)
    bias = y.mean(axis=0)
    if kind == "ridge":
        gram = x.T @ x + parameter * np.eye(x.shape[1])
        return Model(mean, scale, bias, np.linalg.solve(gram, x.T @ (y - bias)), ())
    if kind != "gbm":
        raise ValueError("unknown model")
    return Model(mean, scale, bias, None, boost(x, y - bias, parameter))


def boost(x, residual, count):
    columns = np.tile(np.arange(x.shape[1]), 4)
    thresholds = np.quantile(x, (.2, .4, .6, .8), axis=0).ravel()
    masks = (x[:, columns] <= thresholds).T.astype(float)
    left_count = masks.sum(axis=1)
    right_count = len(x) - left_count
    valid = (left_count >= 25) & (right_count >= 25)
    left_count, right_count = np.maximum(1, left_count), np.maximum(1, right_count)
    trees = []
    for _ in range(count):
        left_sum = masks @ residual
        right_sum = residual.sum(axis=0) - left_sum
        gain = (left_sum**2).sum(axis=1) / left_count + (right_sum**2).sum(axis=1) / right_count
        index = int(np.argmax(np.where(valid, gain, -np.inf)))
        if not valid[index] or gain[index] <= 1e-12:
            break
        left = .15 * left_sum[index] / left_count[index]
        right = .15 * right_sum[index] / right_count[index]
        trees.append((int(columns[index]), float(thresholds[index]), left, right))
        residual = residual - np.where(masks[index, :, None] != 0, left, right)
    return tuple(trees)
