"""Bounded IR1 panel and funding score variants."""
import hashlib
import os

import numpy as np
import pandas as pd

from ir1_data import DAYS, FIELDS, data_path, require_trading_data_dir
from ir1_model import features, residualize

BASE = (7, 2, 3, ("vol", "volume"), "level")


def cells():
    yield "base", BASE
    for axis, label, values in (
        (0, "window", (3, 5, 14, 21)),
        (1, "step", (1, 3, 5, 7)),
        (2, "tail", (5, 4, 2)),
        (3, "control", (("vol",), ("volume",), ())),
        (4, "signal", ("change", "static", "demeaned")),
    ):
        for value in values:
            case = list(BASE)
            case[axis] = value
            suffix = "_".join(value) or "none" if isinstance(value, tuple) else value
            yield f"{label}_{suffix}", tuple(case)


def load_panel():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = data_path("ir1_panel_full_20261206.npz")
    with np.load(path, allow_pickle=False) as source:
        if list(source["days"]) != list(DAYS.strftime("%Y-%m-%d")) or list(source["fields"]) != FIELDS:
            raise ValueError("Unexpected IR1 TRAIN dates or schema")
        names = source["symbols"].tolist()
        values = source["values"]
    if values.shape != (len(DAYS), len(FIELDS), len(names)) or len(names) != len(set(names)):
        raise ValueError("Invalid panel dimensions")
    panel = dict(zip(FIELDS, np.moveaxis(values, 1, 0)))
    panel["delist"] = np.nan_to_num(panel["delist"])
    with path.open("rb") as fh:
        digest = hashlib.file_digest(fh, "sha256").hexdigest()
    return panel, names, digest


def funding_inputs(panel, btc, case, members=True):
    window, _, _, control_names, structure = case
    _, controls, beta, eligible = features(panel, btc, "funding")
    eligible = eligible & members
    rate = -pd.DataFrame(panel["rate"]).rolling(window, min_periods=window - 1).mean()
    if structure == "change":
        rate = rate.diff(window)
    chosen = [c for key, c in zip(("vol", "volume"), controls) if key in control_names]
    score = residualize(rate.to_numpy(), chosen, beta, eligible)
    if structure == "demeaned":
        rank = pd.DataFrame(score).rank(axis=1, pct=True)
        score = (rank - rank.expanding(min_periods=30).mean().shift()).to_numpy()
    return score, beta, eligible


def targets(score, beta, eligible, denominator):
    """IR1 selected-tail projection with an explicit tail fraction."""
    valid = np.isfinite(score) & np.isfinite(beta) & eligible
    n = valid.sum(axis=-1, keepdims=True)
    k = n // denominator
    ordering = np.argsort(np.where(valid, score, np.inf), axis=-1, kind="stable")
    ranks = np.argsort(ordering, axis=-1)
    lo = valid & (ranks < k)
    hi = valid & (ranks >= n - k)
    weight = hi.astype(float) - lo
    support = hi | lo
    count = np.maximum(support.sum(axis=-1, keepdims=True), 1)
    exposure = np.where(support, beta, 0.)
    centered = np.where(support, exposure - exposure.sum(axis=-1, keepdims=True) / count, 0.)
    var = (centered ** 2).sum(axis=-1, keepdims=True)
    slope = (centered * weight).sum(axis=-1, keepdims=True) / np.where(var > 1e-20, var, 1.)
    weight -= centered * slope
    gross = np.abs(weight).sum(axis=-1, keepdims=True)
    return np.where((n >= 6) & (gross > 1e-10), weight / np.maximum(gross, 1e-10), np.nan)


def fixed_orders(score, eligible, days):
    ranking = pd.DataFrame(score[:90]).rank(axis=1, pct=True)
    order = ranking.mean().where(ranking.count() >= 30).sort_values().dropna()
    k = len(order) // 3
    if not k:
        return np.full((len(days), score.shape[1]), np.nan)
    sign = np.zeros(score.shape[1])
    sign[order.index[:k]] = -1.
    sign[order.index[-k:]] = 1.
    active = eligible[days] * sign
    result = np.zeros_like(active)
    for leg in (-1., 1.):
        mask = active == leg
        result += .5 * leg * mask / np.maximum(mask.sum(axis=1, keepdims=True), 1)
    result[(days < 90) | ~(active > 0).any(axis=1) | ~(active < 0).any(axis=1)] = np.nan
    return result
