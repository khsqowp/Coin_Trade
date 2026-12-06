"""Read-only combination of existing D1 and C1 TRAIN inputs."""
import json
from hashlib import sha256

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

import c1_universe as C1
from h10_delisted_panel import DynamicPanel
from hx_coin import CryptoPanel
from research_paths import require_within_trading_data

FIRST = "2020-11-01"
STOP = "2023-11-01"
DAY = 86_400_000
FIELDS = ("opens", "closes", "highs", "lows", "qvol_eff", "volume", "settlements",
          "funding", "tradable", "mark_opens", "mark_closes")


def load_panel():
    root = C1.trading_data_root()
    d1 = require_within_trading_data(root / "d1_daily_panels_20261206.npz")
    meta_path = require_within_trading_data(root / "d1_panel_20261206.json")
    meta = json.loads(meta_path.read_text())
    if meta["last_price_date"] != "2023-10-31" or meta["archive_month_max"] != "2023-10":
        raise ValueError("Unexpected D1 provenance")
    cohort = C1.discover_binance_universes()["all_um"]
    extra = tuple(s for s in cohort if s not in C1.USED_UM_SYMBOLS)
    tag = C1._cache_key("um", extra, False)
    c1 = require_within_trading_data(C1.c1_cache_dir() / f"c1_panel_um_{tag}.npz")
    c1_meta = require_within_trading_data(C1.c1_cache_dir() / f"c1_panel_um_{tag}.meta.json")
    provenance = json.loads(c1_meta.read_text())
    if (provenance["symbols"] != list(extra) or provenance["last_open_ms"] != C1.LAST_OPEN
            or provenance["bridge_kline_gaps_with_mark"] or len(cohort) != 35):
        raise ValueError("Unexpected local UM roster or C1 provenance")
    dates = pd.date_range(FIRST, STOP, tz="UTC")
    index = dates.as_unit("ms").asi8
    n = len(index) - 1
    with np.load(d1, allow_pickle=False) as d, np.load(c1, allow_pickle=False) as c:
        if not np.array_equal(d["um_index_ms"], index):
            raise ValueError("D1 grid mismatch")
        symbols = tuple(d["um_symbols"]) + extra
        if set(symbols) != set(cohort) | set(meta["cohorts"]["um"]) or len(set(symbols)) != len(symbols):
            raise ValueError("Duplicate or missing UM contract")
        arrays = {key: np.concatenate((d[f"um_{key}"][:n], c[key][:n]), axis=-1)
                  for key in FIELDS}
        final = np.where(arrays["tradable"][-1], arrays["closes"][-1], arrays["mark_closes"][-1])
        for key in ("opens", "closes", "mark_opens", "mark_closes"):
            arrays[key] = np.vstack((arrays[key], final))
        arrays["settlements"] = np.concatenate((arrays["settlements"], np.zeros_like(arrays["settlements"][:1])))
        valid = np.vstack((arrays.pop("tradable"), np.zeros((1, len(symbols)), dtype=bool)))
        end_days = tuple(None if i < 0 else int(i) for i in d["um_delist_day"]) + (None,) * len(extra)
        mark_opens, mark_closes = arrays.pop("mark_opens"), arrays.pop("mark_closes")
        spot_grid = d["spot_index_ms"]
        offset = int(np.searchsorted(spot_grid, index[0]))
        if not np.array_equal(spot_grid[offset:offset + n + 1], index):
            raise ValueError("D1 spot grid does not cover the UM calendar")
        btc_spot_idx = list(d["spot_symbols"]).index("BTCUSDT")
        btc_open = float(d["spot_opens"][offset, btc_spot_idx])
        spot = pd.DataFrame(d["spot_closes"][offset:offset + n], columns=d["spot_symbols"]).reindex(columns=symbols)
    for prices in (mark_opens, mark_closes):
        # Carry valuation through internal missing bars without permitting fills.
        prices[:] = pd.DataFrame(prices).ffill().to_numpy()
    panel = CryptoPanel(universe="um", symbols=symbols, index_ms=index, dates=dates,
                        btc_2022=None, btc_2018=None, **arrays)
    dynamic = DynamicPanel(panel, valid, mark_opens, mark_closes, end_days,
                           tuple(meta["cohorts"]["um"]), meta["cohorts"]["um"])
    sources = {str(p.relative_to(root)): sha256(p.read_bytes()).hexdigest()
               for p in (d1, meta_path, c1, c1_meta)}
    return dynamic, spot, btc_open, sources


def read_auxiliary(panel):
    """Use exact 23:50 UTC observations and retain gaps in the optional data."""
    root = C1.binance_root()
    dates = panel.dates[:-1]
    samples = dates + pd.Timedelta(hours=23, minutes=50)
    anchors = samples.as_unit("ms").asi8
    stamps = samples.strftime("%Y-%m-%d %H:%M:%S")
    premium = pd.DataFrame(np.nan, index=range(len(dates)), columns=panel.symbols)
    oi = premium.copy()
    months = dates.strftime("%Y-%m")
    for month in months.unique():
        mask = months == month
        for symbol in panel.symbols:
            for kind, field, time, targets, dest in (
                ("um_premiumIndexKlines_1m", "close", "open_time", anchors, premium),
                ("um_metrics", "sum_open_interest", "create_time", stamps, oi),
            ):
                path = require_within_trading_data(root / kind / symbol / f"{month}.parquet")
                if not path.is_file():
                    continue
                selected = list(targets[mask])
                if time == "open_time":
                    selected = [int(t) for t in selected]
                tbl = pq.read_table(path, columns=[time, field], partitioning=None,
                                    filters=[(time, "in", selected)]).to_pandas()
                tbl = tbl.drop_duplicates()
                if not tbl[time].is_unique or not tbl[time].isin(selected).all():
                    raise ValueError(f"Invalid TRAIN observation in {kind}/{symbol}/{path.name}")
                dest.loc[mask, symbol] = tbl.set_index(time)[field].reindex(selected).to_numpy()
    return premium, oi.where(oi > 0)
