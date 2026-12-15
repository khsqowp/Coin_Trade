"""Z64 inputs: TRAIN (Z37 loader), window B (Z37 presample), window A (pre-2020 npz, no 2020 bar read)."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from k1_view import Panel
from z37_data import btc_spot, presample, train

NPZ = Path("/home/noroot/CODE/Coin_Trade/trading_data/external/binance_vision_2017_2019/panel/coin_pre2020_daily.npz")
NPZ_SHA = "6efc8b4532595864f724c5352e5896c43b21521aa9a3f7c19fcb84c75bb23b20"
A_FIRST, A_LAST, A_LIQUIDATION = "2017-08-17", "2019-12-31", "2020-01-01"


def npz_panel():
    """Window A as a z37-style Panel plus a synthetic liquidation row marked at the last close."""
    if hashlib.sha256(NPZ.read_bytes()).hexdigest() != NPZ_SHA:
        raise ValueError("pre-2020 panel hash differs")
    with np.load(NPZ, allow_pickle=False) as z:
        meta = json.loads(z["meta"].tobytes())
        dates = pd.DatetimeIndex(meta["dates"], tz="UTC")
        if dates[0] != pd.Timestamp(A_FIRST, tz="UTC") or dates[-1] != pd.Timestamp(A_LAST, tz="UTC"):
            raise ValueError("window A calendar")
        if not np.array_equal(z["dates_ms"], dates.as_unit("ms").asi8):
            raise ValueError("window A index differs")
        symbols = tuple(meta["symbols"])
        raw = {k: z[k] for k in ("opens", "closes", "tradable", "eligible", "retire", "view_quote_volume")}
    active = raw["tradable"].astype(bool)
    # Panel requires finite positive prices. Untradable NaNs become 1.0; every feature, label and
    # position is masked by tradable/eligible, so the placeholder never enters a computation.
    for key in ("opens", "closes"):
        raw[key] = np.where(active & np.isfinite(raw[key]) & (raw[key] > 0), raw[key], 1.0)
    last = raw["closes"][-1:]
    # Liquidation row mirrors z34 source_panel: last observed close, never eligible, no decisions.
    closes = np.vstack((raw["closes"], last))
    opens = np.vstack((raw["opens"], last))
    tradable = np.vstack((active, active[-1:]))
    eligible = np.vstack((raw["eligible"].astype(bool), np.zeros_like(active[-1:])))
    retire = np.vstack((raw["retire"].astype(bool), np.zeros_like(active[-1:])))
    qvol = np.vstack((raw["view_quote_volume"], np.full_like(last, np.nan)))
    dates = dates.append(pd.DatetimeIndex([pd.Timestamp(A_LIQUIDATION, tz="UTC")]))
    t, n = closes.shape
    panel = Panel("coin_um", dates, symbols, opens, closes, np.zeros((t, 3, n)),
                  tradable, eligible, retire, 0.)
    source = SimpleNamespace(closes=closes, qvol_eff=qvol)
    btc = symbols.index("BTCUSDT")
    btc_active = tradable[:, [btc]]
    spot = Panel("coin_um", dates, ("BTCUSDT",), opens[:, [btc]], closes[:, [btc]],
                 np.zeros((t, 3, 1)), btc_active, btc_active, ~btc_active, 0.)
    audit = dict(npz_sha=NPZ_SHA, symbols=len(symbols), days=len(dates) - 1,
                 funding="absent (all NaN)", volume="quote only")
    return source, panel, spot, audit


def sample(name):
    """Return (source, panel, spot, audit) for name in train, early, pre2020."""
    if name == "pre2020":
        return npz_panel()
    source, panel, _, audit = {"train": train, "early": presample}[name]()
    spot, pin = btc_spot(panel.dates)
    return source, panel, spot, dict(audit, spot_sha=pin)
