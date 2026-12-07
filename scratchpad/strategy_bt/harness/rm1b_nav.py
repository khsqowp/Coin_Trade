"""RM1B: daily NAV paths for the three RM1 benchmarks that lacked them.

Each path is produced by the frozen BA2 simulator (read-only import). Output is TRAIN-only:
coin <= 2023-10-31 (the 2023-11-01 liquidation row is dropped), US <= 2018-10-26.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent / "orderblock_loop")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ba2_eval as E  # frozen simulators, read-only
from ba2_loaders import load_coin_universe, load_us_etf_universe
from rm1_benchmark import WINDOWS, _btc_paths, validate_nav
from rm1_rescore import load_nav
from research_paths import create_exclusive_data_file, require_trading_data_dir

COIN_WARMUP = 0      # PIT eligibility gates entry; no trading before the first eligible day
US_WARMUP = 253      # same warmup as the US candidates (first NAV 2005-11-18)
OUTPUTS = {
    "coin_alt_ew": "hx_nav/rm1b_coin_alt_ew_nav.csv",
    "coin_btc_cash_50_50": "hx_nav/rm1b_coin_btc_cash_50_50_nav.csv",
    "us_60_40": "hx_nav/rm1b_us_60_40_nav.csv",
    "us_etf_ew": "hx_nav/rm1b_us_etf_ew_nav.csv",
}
MANIFEST = "rm1b_nav_manifest_20261207.json"


def _naive_daily(index) -> pd.DatetimeIndex:
    index = pd.DatetimeIndex(index)
    if index.tz is not None:
        index = index.tz_localize(None)
    return index.normalize()


def _trim_coin(nav: np.ndarray, dates, end: str = WINDOWS["coin"][1]) -> pd.Series:
    # Last element of the simulator output is the 2023-11-01 liquidation row (outside TRAIN).
    series = pd.Series(nav[:-1].astype(float), index=_naive_daily(dates[:-1]))
    return series.loc[:end]


def _recompute(nav: pd.Series, annual: int) -> dict:
    ret = nav.pct_change().dropna()
    log_path = np.r_[0.0, np.log(nav.values[1:] / nav.values[:-1]).cumsum()]
    mdd = float(-np.expm1((log_path - np.maximum.accumulate(log_path)).min()))
    vol = ret.std(ddof=1)
    return {
        "net_return": float(nav.iloc[-1] / nav.iloc[0] - 1),
        "cagr": float((nav.iloc[-1] / nav.iloc[0]) ** (annual / (len(nav) - 1)) - 1),
        "sharpe": float(ret.mean() / vol * np.sqrt(annual)) if vol > 0 else None,
        "mdd": mdd,
    }


def build_paths() -> dict[str, dict]:
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    out: dict[str, dict] = {}

    panel = load_coin_universe("with_delisted")
    keep = np.array([s != "BTCUSDT" for s in panel.symbols])
    alt_panel = E._subset_coin_panel(panel, keep)
    sim = E.simulate_coin_static_ew(alt_panel, COIN_WARMUP)
    alt = _trim_coin(sim["nav"], panel.dates)
    validate_nav(alt, "coin")
    out["coin_alt_ew"] = {"nav": alt, "sim_metrics": sim["metrics"], "failed": sim["failed"],
                          "annual": 365, "n_symbols": int(keep.sum())}

    btc = load_nav("hx_nav/coin_btc_spot.csv", "coin")
    cash_mix = _btc_paths(btc)["BTC_CASH_50_50"]
    validate_nav(cash_mix, "coin")
    out["coin_btc_cash_50_50"] = {"nav": cash_mix, "annual": 365, "sim_metrics": None, "failed": False}

    us = load_us_etf_universe("survivor_only")
    b6040 = E.simulate_us_60_40(us, US_WARMUP)
    s60 = pd.Series(b6040["nav"].astype(float), index=_naive_daily(us.dates)).loc[:WINDOWS["us"][1]]
    validate_nav(s60, "us")
    out["us_60_40"] = {"nav": s60, "sim_metrics": b6040["metrics"], "failed": b6040["failed"], "annual": 252}
    ew = E.simulate_us_static_ew(us, US_WARMUP)
    sew = pd.Series(ew["nav"].astype(float), index=_naive_daily(us.dates)).loc[:WINDOWS["us"][1]]
    validate_nav(sew, "us")
    out["us_etf_ew"] = {"nav": sew, "sim_metrics": ew["metrics"], "failed": ew["failed"], "annual": 252}
    return out


def write_outputs(paths: dict[str, dict]) -> dict:
    manifest = {"status": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": 0,
                "coin_warmup": COIN_WARMUP, "us_warmup": US_WARMUP,
                "costs": {"coin_per_side": E.COIN_BASE_FEE, "us_per_side": E.US_BASE_FEE},
                "coin_panel": "load_coin_universe(with_delisted); BTCUSDT removed via _subset_coin_panel",
                "us_panel": "load_us_etf_universe(survivor_only), approved 11 ETFs", "series": {}}
    for key, rel in OUTPUTS.items():
        item = paths[key]
        nav = item["nav"]
        raw = ("date,nav\n" + "\n".join(f"{d.date()},{v:.12f}" for d, v in nav.items()) + "\n").encode()
        with os.fdopen(create_exclusive_data_file(Path(rel)), "wb") as stream:
            stream.write(raw)
        manifest["series"][key] = {
            "file": rel, "sha256": sha256(raw).hexdigest(), "rows": int(len(nav)),
            "first": str(nav.index[0].date()), "last": str(nav.index[-1].date()),
            "failed_flag": bool(item["failed"]), "recomputed": _recompute(nav, item["annual"]),
            "simulator_metrics": item["sim_metrics"],
        }
    raw = (json.dumps(manifest, ensure_ascii=False, indent=2, default=float, allow_nan=False) + "\n").encode()
    with os.fdopen(create_exclusive_data_file(Path(MANIFEST)), "wb") as stream:
        stream.write(raw)
    return manifest


if __name__ == "__main__":
    write_outputs(build_paths())
    print("written", *OUTPUTS.values(), MANIFEST)
