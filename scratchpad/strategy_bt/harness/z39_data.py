"""Reuse the Z37 bounded adapters and leave Z39 input evidence in its ledger."""
from dataclasses import dataclass

import numpy as np

from k1_view import Panel
from z37_data import btc_spot, presample, train


@dataclass(frozen=True)
class Market:
    panel: Panel
    funding: np.ndarray
    high: np.ndarray
    low: np.ndarray
    start: int
    refs: dict
    audit: dict


def load(sample):
    source, um, start, audit = {"train": train, "early": presample}[sample]()
    spot, pin = btc_spot(um.dates)
    dates = um.dates[:-1]
    opens, closes, eligible, tradable, retire = [
        np.column_stack((getattr(um, key)[:-1], getattr(spot, key)[:-1]))
        for key in ("opens", "closes", "eligible", "tradable", "retire")]
    if source.funding.shape != um.opens[:-1].shape:
        raise ValueError("Z39 funding axes differ from the executable panel")
    settlements = np.concatenate((um.settlements[:-1], spot.settlements[:-1]), axis=2)
    panel = Panel(um.market, dates, (*um.symbols, "BTCUSDT_SPOT"), opens, closes,
                  settlements, tradable, eligible, retire, um.haircut)
    if (str(dates[start + 1].date()), str(dates[-1].date())) != {
            "train": ("2020-11-02", "2023-10-31"),
            "early": ("2020-01-02", "2020-10-31")}[sample]:
        raise ValueError("Z39 sample boundary mismatch")
    spot_r = np.diff(np.log(closes[start:, -1]))
    high = np.column_stack((source.highs, np.maximum(opens[:, -1], closes[:, -1])))
    low = np.column_stack((source.lows, np.minimum(opens[:, -1], closes[:, -1])))
    upper, lower = np.maximum(opens, closes), np.minimum(opens, closes)
    high = np.where(np.isfinite(high) & (high > 0), np.maximum(high, upper), upper)
    low = np.where(np.isfinite(low) & (low > 0), np.minimum(low, lower), lower)
    audit = dict(audit, spot_sha=pin, usable_symbols=len(um.symbols),
                 dates=[str(d.date()) for d in dates[[start + 1, -1]]])
    return Market(panel, source.funding, high, low, start,
                  {"btc": spot_r, "btc_cash": np.log1p(.5 * np.expm1(spot_r))}, audit)
