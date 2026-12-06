"""Read-only early UM panel, terminated at the final October close."""
import json
from hashlib import sha256

import numpy as np
import pandas as pd

from CR2_panel import CryptoPanel, FIELDS
from h10_delisted_panel import DynamicPanel
from research_paths import require_within_trading_data
import t1_data as T1


def load_early():
    root = T1.binance_root()
    cache = T1.t1_cache_dir()
    prefix = "t1_um2020_04e1f1487d6b0822"
    meta_path = require_within_trading_data(cache / f"{prefix}.meta.json")
    path = require_within_trading_data(cache / f"{prefix}.npz")
    meta = json.loads(meta_path.read_text())
    end = T1.OOS_END_OPEN
    if meta["end_open_ms"] != end or not meta["include_d1_delisted"]:
        raise ValueError("Unexpected early UM cache provenance")
    index = np.arange(T1.START_UM_2020, end + 1, T1.DAY)
    dates = pd.to_datetime(index, unit="ms", utc=True)
    schema = FIELDS
    records = {}
    coverage = {}
    for symbol in T1.C1.discover_binance_universes()["all_um"]:
        for kind in ("um_klines_1m", "um_fundingRate", "um_markPriceKlines_1m"):
            for month in pd.period_range("2020-01", "2020-10", freq="M"):
                require_within_trading_data(root / kind / symbol / f"{month}.parquet")
        rec = T1._load_single_um_from_2020(root, symbol, index, "2020-10")
        if rec["present"]:
            rec["delist_day"] = None  # A missing November row is administrative censoring.
            records[symbol] = rec
            coverage[symbol] = [month for month in dates[:-1].strftime("%Y-%m").unique()
                                if (root / "um_fundingRate" / symbol / f"{month}.parquet").is_file()]
    with np.load(path, allow_pickle=False) as data:
        for symbol in meta["injected"]:
            j = meta["all_symbols"].index(symbol)
            records[symbol] = {key: data[key][..., j] for key in schema}
            records[symbol]["delist_day"] = meta["delist_days"][j]
    arr = {key: np.stack([r[key] for r in records.values()], axis=-1) for key in FIELDS}
    tradable = arr.pop("tradable")
    tradable[-1] = False
    arr["settlements"][-1] = 0
    mark_opens, mark_closes = (pd.DataFrame(arr.pop(k)).ffill().to_numpy(copy=True)
                               for k in ("mark_opens", "mark_closes"))
    mark_opens[-1] = mark_closes[-1] = mark_closes[-2]
    arr["opens"][-1] = arr["closes"][-1] = mark_closes[-2]
    # Missing archived funding cannot be used as a zero funding signal.
    month_labels = dates[:-1].strftime("%Y-%m")
    for j, symbol in enumerate(records):
        has_funding = (month_labels.isin(coverage[symbol]) if symbol in coverage
                       else np.any(arr["settlements"][:-1, :, j] != 0, axis=1))
        arr["funding"][~has_funding, j] = np.nan
    panel = CryptoPanel(universe="um", symbols=tuple(records), index_ms=index, dates=dates,
                        btc_2022=None, btc_2018=None, **arr)
    dp = DynamicPanel(panel, tradable, mark_opens, mark_closes,
                      tuple(r["delist_day"] for r in records.values()), tuple(meta["injected"]), {})
    return dp, {p.name: sha256(p.read_bytes()).hexdigest() for p in (meta_path, path)}
