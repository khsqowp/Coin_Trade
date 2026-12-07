"""X1 early-period (DATA1 2019-12-31..2020-10-31) inputs in the frozen formats.

Read-only: loads DATA1 artifacts (hash-checked) and builds in-memory objects for the frozen
K3, CR2/CR3, IR1 and BA2 code. Nothing is written here. Settlement NaNs (no matched prior close)
are filled with 0 and counted; this caveat is carried into the report.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ba2_loaders import CoinUniversePanel
from h10_delisted_panel import DynamicPanel
from hx_coin import CryptoPanel
import k3_pilot
import rm1_regime
from rm1_benchmark import WINDOWS, _btc_paths, validate_nav
from research_paths import require_trading_data_dir, require_within_trading_data

EARLY = "external/crypto/data1_um_early"
DAY_MS = 86_400_000
# Index 40 from 2019-12-31: the 40-bar momentum warmup is complete and PIT liquidity has 21+ days.
EVAL_START = "2020-02-09"
REGIME_START = "2019-12-31"
FEE = 0.0006


def early_dir() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")) / EARLY


def _sha(path: Path) -> str:
    return hashlib.sha256(require_within_trading_data(path).read_bytes()).hexdigest()


def load_source() -> SimpleNamespace:
    base = early_dir()
    quality = json.loads(require_within_trading_data(base / "data1_quality.json").read_text())
    npz = base / "data1_daily_arrays.npz"
    parquet = base / "data1_funding.parquet"
    if _sha(npz) != quality["files"]["data1_daily_arrays.npz"]["sha256"]:
        raise ValueError("DATA1 array hash mismatch")
    if _sha(parquet) != quality["files"]["data1_funding.parquet"]["sha256"]:
        raise ValueError("DATA1 funding hash mismatch")
    with np.load(require_within_trading_data(npz), allow_pickle=False) as z:
        a = {key: z[key] for key in z.files}
    dates = pd.DatetimeIndex(pd.to_datetime(a["index_ms"], unit="ms", utc=True))
    symbols = tuple(str(s) for s in a["symbols"])
    if len(dates) != a["opens"].shape[0] or dates[0] != pd.Timestamp("2019-12-31", tz="UTC"):
        raise ValueError("unexpected DATA1 calendar")
    settlements = a["settlements"].astype(float)
    missing = ~np.isfinite(settlements)
    settlements[missing] = 0.0
    closes = a["closes"].astype(float)
    funding_events = pd.read_parquet(require_within_trading_data(parquet))
    return SimpleNamespace(
        index_ms=a["index_ms"], dates=dates, symbols=symbols, n_symbols=len(symbols),
        opens=a["opens"].astype(float), closes=closes,
        mark_closes=pd.DataFrame(closes).ffill().fillna(1.0).to_numpy(),
        tradable=a["tradable"].astype(bool), eligible=a["eligible"].astype(bool),
        settlements=settlements, settlement_nan=missing,
        delist_day=[None if d < 0 else int(d) for d in a["delist_day"]],
        highs=a["highs"].astype(float), lows=a["lows"].astype(float), volume=a["volume"].astype(float),
        qvol_eff=a["qvol_eff"].astype(float), funding=a["funding"].astype(float),
        funding_events=funding_events, quality=quality)


def k3_objects(src):
    """Frozen K3 coin_inputs on DATA1 arrays, plus the signal field set used by k3_pilot."""
    panel, fields = k3_pilot.coin_inputs(src)
    fields["signal_close"] = np.where(panel.tradable, src.closes, np.nan)
    return panel, fields


def cr3_objects(src, panel):
    """CR3 shared-family DynamicPanel. Premium, OI and spot are absent in DATA1 and are not used by funding."""
    cp = CryptoPanel(universe="um", symbols=src.symbols, index_ms=src.index_ms, dates=src.dates,
                     opens=panel.opens, highs=src.highs, lows=src.lows, closes=panel.closes,
                     volume=src.volume, qvol_eff=src.qvol_eff, settlements=panel.settlements,
                     funding=src.funding, btc_2022=float("nan"), btc_2018=None)
    return DynamicPanel(panel=cp, tradable=panel.tradable, mark_opens=panel.opens,
                        mark_closes=panel.closes, delist_day=tuple(src.delist_day),
                        injected=(), coin_meta={})


def _daily_rates(src):
    """Per-day midnight (00 UTC) rate and the sum of other settlement rates, aligned to the panel."""
    shape = (len(src.dates), len(src.symbols))
    mid, other = np.zeros(shape), np.zeros(shape)
    events = src.funding_events
    column = {s: i for i, s in enumerate(src.symbols)}
    day = (events.scheduled_ms.to_numpy() - src.index_ms[0]) // DAY_MS
    at_midnight = events.scheduled_ms.to_numpy() % DAY_MS == 0
    for row, d, midnight in zip(events.itertuples(index=False), day, at_midnight):
        if not 0 <= d < shape[0]:
            continue
        j = column[row.symbol]
        if midnight:
            mid[d, j] += row.last_funding_rate
        else:
            other[d, j] += row.last_funding_rate
    return mid, other


def ir1_panel(src, panel):
    """IR1 field dict built from DATA1 daily rows. Minute-level fields are not available: see report."""
    shape = (len(src.dates), len(src.symbols))
    mid_rate, day_rate = _daily_rates(src)
    open_ = np.where(src.tradable, src.opens, np.nan)
    close = np.where(src.tradable, src.closes, np.nan)
    rate = np.vstack([src.funding, np.full((1, shape[1]), np.nan)])
    p = {
        "open": open_, "close": close, "high": np.vstack([src.highs, np.full((1, shape[1]), np.nan)]),
        "volume": np.vstack([src.qvol_eff, np.full((1, shape[1]), np.nan)]),
        "rate": rate,
        "events": np.vstack([np.isfinite(src.funding).astype(float), np.zeros((1, shape[1]))]),
        "mid_rate": mid_rate, "day_rate": day_rate,
        "mid_cash": panel.settlements[:, 0].copy(),
        "day_cash": panel.settlements[:, 1:].sum(axis=1),
        "delist": panel.retire.astype(float),
        # Assumption, not verified: DATA1 has no per-day minute counts. Used only by strict_open, which IR1 base leaves off.
        "minutes": np.where(src.tradable, 1440.0, np.nan), "first_minute": np.zeros(shape),
    }
    return p, src.symbols.index("BTCUSDT")


def alt_panel(src, panel, eligible_full) -> CoinUniversePanel:
    """BA2 CoinUniversePanel for the frozen ALT_EW simulator, with BTC excluded from the alt set."""
    btc = src.symbols.index("BTCUSDT")
    eligible = eligible_full.copy()
    eligible[:, btc] = False
    nan = np.full(src.closes[:-1].shape, np.nan)
    return CoinUniversePanel(
        mode="with_delisted", symbols=src.symbols, index_ms=src.index_ms, dates=src.dates,
        opens=panel.opens, highs=src.highs, lows=src.lows, closes=panel.closes, volume=src.volume,
        qvol_eff=src.qvol_eff, settlements=panel.settlements, funding=src.funding,
        tradable=panel.tradable, mark_opens=panel.opens, mark_closes=panel.closes,
        delist_day=tuple(src.delist_day),
        is_delisted_symbol=tuple(d is not None for d in src.delist_day), spot_closes=nan,
        eligible=eligible, btc_idx=btc, min_qvol_usd=1_000_000.0,
        provenance={"source": "DATA1 early (UM futures; no spot)", "start": str(src.dates[0].date())})


def btc_gross(src) -> pd.Series:
    """Complete UM BTC closes, 2019-12-31..2020-10-30 (UM proxy; the main reference uses spot)."""
    btc = src.symbols.index("BTCUSDT")
    dates = src.dates[:-1].tz_localize(None)
    return pd.Series(src.closes[:-1, btc], index=dates, name="BTC")


@contextmanager
def early_regime_window():
    """Run the frozen RM1 labeler with its coin start moved to the DATA1 start. Labels and constants are unchanged."""
    original = rm1_regime.WINDOWS
    rm1_regime.WINDOWS = {**original, "coin": (REGIME_START, WINDOWS["coin"][1])}
    try:
        yield
    finally:
        rm1_regime.WINDOWS = original


def regime_labels(gross: pd.Series) -> pd.Series:
    with early_regime_window():
        return rm1_regime.label_regimes(gross, "coin")


def benchmarks(gross: pd.Series, alt_nav_full: np.ndarray, dates: pd.DatetimeIndex):
    """BTC, ALT_EW and BTC/cash 50-50 on the frozen K3 evaluator convention.

    The BA2 static ALT NAV has one entry per panel row; its last entry is the liquidation row.
    """
    btc = _btc_paths(gross.loc[EVAL_START:])
    series = {"BTC": btc["BTC"], "BTC_CASH_50_50": btc["BTC_CASH_50_50"]}
    alt = pd.Series(alt_nav_full[:len(dates)], index=dates.tz_localize(None))
    alt.iloc[-2] = alt.iloc[-1]
    series["ALT_EW"] = alt.iloc[:-1].loc[EVAL_START:]
    for name, nav in series.items():
        validate_nav(nav, "coin")
    return series
