"""M4 directional crypto plugins using only data known before the next daily open."""
from __future__ import annotations

import numpy as np
import pandas as pd

from hx_coin import CoinPlugin

ALT = ("ETHUSDT", "ADAUSDT", "BNBUSDT", "DOTUSDT", "LINKUSDT")
BTC = "BTCUSDT"
MINUTE = 60_000
DAY = 1440 * MINUTE

# A one-minute availability buffer after exchange candle completion or funding publication.
LAG_MS = MINUTE

FAMILIES = {
    "01": ("ETHBTC-ROTATION", "ratio", "change", "rotate"),
    "02": ("ETHBTC-BREAKOUT", "ratio", "breakout", "rotate"),
    "03": ("DOMINANCE-SPREAD", "dominance", "change", "spread"),
    "04": ("DOMINANCE-DEFENSIVE", "dominance", "breakout", "defensive"),
    "05": ("PREMIUM-PERSISTENCE", "premium", "level", "direction"),
    "06": ("PREMIUM-DECOMPRESSION", "premium", "fade", "direction"),
    "07": ("PREMIUM-ACCELERATION", "premium", "change", "direction"),
    "08": ("PREMIUM-BREADTH", "breadth", "level", "direction"),
    "09": ("BASIS-PERSISTENCE", "basis", "level", "direction"),
    "10": ("BASIS-SHOCK-FADE", "basis", "fade", "direction"),
    "11": ("BASIS-PREMIUM-DIVERGENCE", "divergence", "change", "direction"),
    "12": ("FUNDING-RESET-FADE", "funding", "fade", "direction"),
    "13": ("KRAKEN-LEAD-LAG", "kraken_gap", "level", "direction"),
}


def minute_features(frames: dict[str, pd.Series]) -> pd.DataFrame:
    """Aggregate synchronized minute observations available strictly before cutoff."""
    common = pd.concat(frames, axis=1)
    ns = common.index.to_numpy(dtype=np.int64)
    # Only completed candles with their extra availability buffer inside the day.
    eligible = ((ns % DAY) + MINUTE + LAG_MS) < DAY
    common = common.loc[eligible]
    dates = pd.to_datetime(common.index // DAY * DAY, unit="ms", utc=True)
    coins = common[[f"spot_{s}" for s in (BTC, *ALT)]]
    spot = coins.groupby(dates).last()
    # Last eligible minute must actually be present for every member of a ratio.
    endpoint = (common.index % DAY) == DAY - 3 * MINUTE
    spot = coins.loc[endpoint].set_axis(dates[endpoint]).reindex(spot.index)
    log_spot = np.log(spot)
    premium = common["premium_btc"]
    breadth = np.sign(common[["premium_btc", "premium_eth"]]).mean(axis=1, skipna=False)
    basis = np.log(common["um_btc"] / common[f"spot_{BTC}"])
    micro = pd.DataFrame({"premium": premium, "breadth": breadth, "basis": basis,
                          "divergence": basis - premium})
    stats = micro.groupby(dates).agg(["mean", "count"])
    daily = stats.xs("mean", axis=1, level=1).where(stats.xs("count", axis=1, level=1) >= 1430)
    if "kraken_btc_usdt" in common:
        # Use the final observable hour of synchronized quotes, never a stale BTC print.
        hour = common.loc[common.index % DAY >= DAY - 62 * MINUTE]
        gap = np.log(hour["kraken_btc_usdt"] / hour[f"spot_{BTC}"])
        hour_dates = pd.to_datetime(hour.index // DAY * DAY, unit="ms", utc=True)
        daily["kraken_gap"] = gap.groupby(hour_dates).mean().where(gap.groupby(hour_dates).count() >= 15)
    daily["ratio"] = log_spot[f"spot_{ALT[0]}"] - log_spot[f"spot_{BTC}"]
    daily["dominance"] = log_spot[f"spot_{BTC}"] - log_spot[[f"spot_{s}" for s in ALT]].mean(
        axis=1, skipna=False)
    return daily


def funding_feature(values: pd.Series) -> pd.Series:
    available = values.index.to_numpy(dtype=np.int64) + LAG_MS
    # At exact midnight the publication is available only to the following decision.
    assigned = pd.to_datetime(available // DAY * DAY, unit="ms", utc=True)
    return values.groupby(assigned).sum(min_count=3).where(values.groupby(assigned).size() == 3)


def score(feature: pd.Series, transform: str, window: int) -> pd.Series:
    if transform == "change":
        change = feature.diff()
        return feature.diff(window) / (change.rolling(60).std().shift() * np.sqrt(window))
    history = feature.rolling(window)
    if transform == "breakout":
        lo, hi = history.min().shift(), history.max().shift()
        return (2 * feature - hi - lo) / (hi - lo)
    if transform == "fade":
        return -(feature - history.mean().shift()) / history.std().shift()
    return history.mean() / feature.rolling(60).std().shift()


def build_plugin(features: pd.DataFrame, key: str, axes=None, step: int = 2, exposure: float = 1.0) -> CoinPlugin:
    label, column, transform, construction = FAMILIES[key]
    if axes is None:
        windows = (3, 7, 14) if construction == "direction" else (7, 14, 28)
        axes = (windows, (0.25, 0.60, 1.0))

    def weights(sf, days, window, threshold):
        series = features[column].reindex(sf.dates)
        signal = score(series, transform, window).to_numpy()[days]
        signed = np.where(np.isfinite(signal) & (np.abs(signal) > threshold), np.sign(signal), 0)
        w = np.zeros((len(days), len(sf.symbols)))
        btc = sf.btc_idx
        if construction == "direction":
            w[:, btc] = signed
        if construction == "rotate":
            w[:, btc] = signed < 0
            w[:, sf.symbols.index(ALT[0])] = signed > 0
        if construction == "spread":
            w[:, btc] = signed / 2
            w[:, [sf.symbols.index(s) for s in ALT]] = -signed[:, None] / (2 * len(ALT))
        if construction == "defensive":
            # Alt breadth leads risk-on. Defensive BTC leadership goes to cash.
            w[:, [sf.symbols.index(s) for s in ALT]] = (signed < 0)[:, None] / len(ALT)
        return exposure * w

    return CoinPlugin("M4-" + label, "M4" + key, axes, ("days", "threshold"), 65,
                      lambda _a, _b: step, weights, long_only=construction in ("rotate", "defensive"))
