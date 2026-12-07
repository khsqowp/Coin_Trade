"""SA3 independent re-verification, regression hunt, integration smoke, and 10M extrapolation.

Strictly read-only against ba1_*, ba2_*, ba3_*, and frozen harness files.
Uses synthetic TRAIN-only panels exclusively (0 bytes of real market, holdout, or sealed data).
All temporary artifacts stay under TRADING_DATA_DIR/cache/sa3_work_20261207 and are cleaned up,
leaving only the summary JSON at TRADING_DATA_DIR/cache/sa3_verify_20261207.json.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time
import tracemalloc
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data
import ba1_batch
import ba1_panel
import ba2_adapters
import ba2_loaders
import ba2_registry
import ba3_analysis
import ba3_engine
import ba3_run
import hx_coin
import hx_us


def _write_coin_parquet(path: Path, n_days: int = 180, last_day: date = date(2023, 6, 30),
                        n_surv: int = 10, n_delist: int = 3, seed: int = 20261207,
                        include_spot: bool = True) -> dict:
    """Build a synthetic BA1-valid rectangular coin parquet with delistings & spot_close."""
    rng = np.random.default_rng(seed)
    surv_names = ["BTCUSDT"] + [f"SIM{i:02d}USDT" for i in range(1, n_surv)]
    delist_names = [f"DEL{i:02d}USDT" for i in range(n_delist)]
    names = surv_names + delist_names
    n_tot = len(names)
    rets = rng.normal(0.0005, 0.028, (n_days, n_tot))
    opens = 100.0 * np.exp(np.cumsum(rets, axis=0))
    closes = opens * np.exp(rng.normal(0.0, 0.015, (n_days, n_tot)))
    highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.005, 0.03, (n_days, n_tot)))
    lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.005, 0.03, (n_days, n_tot)))
    qvols = rng.uniform(3_000_000.0, 40_000_000.0, (n_days, n_tot))
    vols = qvols / closes
    funding = rng.normal(0.0002, 0.0005, (n_days, n_tot))
    spot = closes * np.exp(rng.normal(0.0, 0.004, (n_days, n_tot)))

    delist_days = {}
    for j, sym in enumerate(delist_names):
        col = n_surv + j
        dd = min(n_days - 8, max(55, int(n_days * (0.48 + 0.15 * j))))
        delist_days[sym] = dd
        for k in range(max(1, dd - 4), dd):
            opens[k, col] = closes[k - 1, col] * 0.78
            closes[k, col] = opens[k, col] * 0.72
            highs[k, col] = max(opens[k, col], closes[k, col]) * 1.02
            lows[k, col] = min(opens[k, col], closes[k, col]) * 0.95
            spot[k, col] = closes[k, col] * 1.01
        opens[dd, col] = closes[dd - 1, col] * 0.65

    rows = []
    for day in range(n_days):
        d_val = last_day - timedelta(days=n_days - 1 - day)
        for j, sym in enumerate(names):
            dd = delist_days.get(sym)
            active = dd is None or day < dd
            terminal = dd is not None and day == dd
            op = float(opens[day, j]) if (active or terminal) else None
            cl = float(closes[day, j]) if active else None
            hi = float(highs[day, j]) if active else None
            lo = float(lows[day, j]) if active else None
            vol = float(vols[day, j]) if active else None
            qv = float(qvols[day, j]) if active else None
            fn = float(funding[day, j]) if active else 0.0
            s0 = float(fn / 3.0 * closes[day, j]) if active else 0.0
            s8 = float(fn / 3.0 * closes[day, j]) if active else 0.0
            s16 = float(fn / 3.0 * closes[day, j]) if active else 0.0
            rec = dict(
                date=d_val, symbol=sym, open=op, close=cl, high=hi, low=lo,
                volume=vol, qvol=qv, funding=fn, settle0=s0, settle8=s8, settle16=s16,
                active=int(active), exit=int(terminal),
            )
            if include_spot:
                rec["spot_close"] = float(spot[day, j]) if active else None
            rows.append(rec)
    pq.write_table(pa.Table.from_pylist(rows), path, compression="zstd", row_group_size=2048)
    return {"symbols": names, "delisted": delist_names, "delist_days": delist_days,
            "sha256": ba1_panel.checksum(path), "n_days": n_days}


def _write_us_parquet(path: Path, symbols: tuple[str, ...], n_days: int = 340,
                      last_day: date = date(2018, 10, 26), seed: int = 20261208) -> dict:
    """Build a synthetic BA1-valid rectangular US ETF parquet (<= 2018-10-26)."""
    rng = np.random.default_rng(seed)
    bdays = pd.bdate_range(end=pd.Timestamp(last_day), periods=n_days)
    n_tot = len(symbols)
    rets = rng.normal(0.0004, 0.011, (n_days, n_tot))
    opens = 100.0 * np.exp(np.cumsum(rets, axis=0))
    closes = opens * np.exp(rng.normal(0.0, 0.006, (n_days, n_tot)))
    highs = np.maximum(opens, closes) * 1.005
    lows = np.minimum(opens, closes) * 0.995
    rows = []
    for day, ts in enumerate(bdays):
        d_val = ts.date()
        for j, sym in enumerate(symbols):
            rows.append(dict(
                date=d_val, symbol=sym, open=float(opens[day, j]), close=float(closes[day, j]),
                high=float(highs[day, j]), low=float(lows[day, j]),
                volume=1_000_000.0, qvol=100_000_000.0, funding=0.0,
                settle0=0.0, settle8=0.0, settle16=0.0, active=1, exit=0,
            ))
    pq.write_table(pa.Table.from_pylist(rows), path, compression="zstd", row_group_size=2048)
    return {"symbols": list(symbols), "sha256": ba1_panel.checksum(path), "n_days": n_days,
            "start": bdays[0].date().isoformat(), "end": bdays[-1].date().isoformat()}


def _ba1_panel_to_ba3_npz(panel: ba1_panel.Panel, path: Path) -> str:
    """Export a BA1 synthetic coin Panel into a BA3-valid NPZ with str symbols (allow_pickle=False)."""
    v = panel.values
    active = v["active"].astype(bool)
    exits = v["exit"].astype(bool)
    opens = np.where(active | exits, v["open"], 1.0)
    closes = np.where(active, v["close"], opens)
    # forward-fill post-delist marks so prices stay positive
    opens = pd.DataFrame(opens).ffill().bfill().to_numpy(dtype=float)
    closes = pd.DataFrame(closes).ffill().bfill().to_numpy(dtype=float)
    settlements = np.stack([
        np.where(active | exits, v["settle0"], 0.0),
        np.where(active, v["settle8"], 0.0),
        np.where(active, v["settle16"], 0.0),
    ], axis=1)
    dates = panel.dates.tz_convert("UTC").tz_localize(None).to_numpy(dtype="datetime64[D]")
    survivors = np.array([s not in panel.delisted for s in panel.symbols], dtype=bool)
    np.savez(
        path,
        dates=dates,
        symbols=np.asarray(panel.symbols, dtype=str),
        opens=opens,
        closes=closes,
        settlements=settlements,
        tradable=active,
        eligible=active.copy(),
        retire=exits,
        survivors=survivors,
    )
    return ba1_panel.checksum(path)


# ===========================================================================
# PART 1: Independent re-verification of SA1 BLOCKER (4) & MAJOR (11)
# ===========================================================================
def verify_sa1_fixes(work_dir: Path, ba1_in: Path, ba3_in: Path) -> dict:
    results = {}

    # --- SA1-B01: SignalFrame column order ---
    p_b01 = ba1_in / "sa3_b01.parquet"
    meta_b01 = _write_coin_parquet(p_b01, n_days=40, n_surv=4, n_delist=0, seed=101, include_spot=False)
    # Create stark separation: open=100, close=110, high=140, low=60
    df = pq.read_table(p_b01).to_pandas()
    df["open"] = 100.0
    df["close"] = 110.0
    df["high"] = 140.0
    df["low"] = 60.0
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), p_b01, compression="zstd")
    cfg_b01 = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05, scenarios=[{"cost": 1, "delay": 0}],
        families={"CR-XSREV-DN": {"lookback": [1], "rebal_step": [1]}},
        panel=dict(path=str(p_b01), sha256=ba1_panel.checksum(p_b01), universe="um", delisted={}),
    )
    frame_b01 = ba1_panel.parquet_train(cfg_b01["panel"], "2023-11-06")
    wide = frame_b01.pivot(index="date", columns="symbol", values=[k for k in frame_b01 if k not in ("date", "symbol")]).sort_index()
    pan_b01 = ba1_panel.Panel(
        pd.DatetimeIndex(wide.index, tz="UTC"), tuple(wide["open"].columns),
        {k: wide[k].to_numpy(dtype=float) for k in wide.columns.unique(0)}, (), "um",
    )
    seen_fields = {}
    def _probe_fn(signal, days, a, b):
        seen_fields["opens"] = float(signal.opens[0, 0])
        seen_fields["closes"] = float(signal.closes[0, 0])
        seen_fields["highs"] = float(signal.highs[0, 0])
        seen_fields["lows"] = float(signal.lows[0, 0])
        return np.zeros((len(days), len(signal.symbols)))
    probe_plugin = SimpleNamespace(axis_names=("a", "b"), step=lambda *_: 5, warmup=2, fn=_probe_fn)
    ba1_panel.get_targets(pan_b01, probe_plugin, {"a": 1, "b": 1})
    b01_fixed = (seen_fields == {"opens": 100.0, "closes": 110.0, "highs": 140.0, "lows": 60.0})
    # Also verify pre-fix positional bug would have produced highs=110, lows=140, closes=60
    bad_sig = hx_coin.SignalFrame(
        "um", pan_b01.symbols, pan_b01.dates[:-1],
        *[pan_b01.values[k][:-1] for k in ba1_panel.BAR_FIELDS[:7]], 0
    )
    b01_prefixed_repro = (float(bad_sig.highs[0, 0]) == 110.0 and float(bad_sig.lows[0, 0]) == 140.0
                          and float(bad_sig.closes[0, 0]) == 60.0)
    results["SA1-B01"] = {
        "status": "FIXED" if (b01_fixed and b01_prefixed_repro) else "FAILED",
        "prefixed_bug_reproduced": b01_prefixed_repro,
        "fixed_fields": seen_fields,
    }

    # --- SA1-B02: BA1 100M grid streaming & bounded RAM / part files ---
    cfg_100m = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05, checkpoint_groups=8192,
        scenarios=[{"cost": 1, "delay": 0}, {"cost": 2, "delay": 1}],
        families={"synthetic": {"a": list(range(5000)), "b": list(range(5000))}},
    )
    tracemalloc.start()
    t0 = time.perf_counter()
    n_100m = ba1_batch.grid_size(cfg_100m)
    total_groups = 5000 * 5000
    n_parts_100m = (total_groups + 8192 - 1) // 8192
    last_num, last_rows = next(ba1_batch.chunks(cfg_100m, n_parts_100m - 1, n_parts_100m))
    dt_100m = time.perf_counter() - t0
    _, peak_100m = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    b02_ok = (n_100m == 100_000_000 and n_parts_100m == 3052 and last_num == 3051
              and len(last_rows) == (total_groups - 3051 * 8192) * 4
              and peak_100m < 50 * 1024 * 1024)
    results["SA1-B02"] = {
        "status": "FIXED" if b02_ok else "FAILED",
        "grid_size": n_100m,
        "part_files_at_100m": n_parts_100m,
        "last_part_rows": len(last_rows),
        "peak_ram_bytes_last_chunk": peak_100m,
        "elapsed_s": round(dt_100m, 4),
    }

    # --- SA1-B03: BA3 _trade negative available & open-day insolvency ---
    delta_locked = ba3_engine._trade(
        np.array([[1.0, 0.0]]), np.array([-0.5]), np.ones(2),
        np.array([[0.0, 1.0]]), np.array([True, False]), 0.0006
    )
    delta_reduce = ba3_engine._trade(
        np.array([[1.0, 2.0]]), np.array([-2.5]), np.ones(2),
        np.array([[0.0, 1.0]]), np.array([True, False]), 0.0006
    )
    # Open-day insolvency followed by close rally
    pan_b03 = ba3_run.synthetic("coin", days=15, n=3)
    op = np.full_like(pan_b03.opens, 100.0)
    cl = np.full_like(pan_b03.closes, 100.0)
    cl[2] = 300.0
    st = np.zeros_like(pan_b03.settlements)
    st[2, 0] = 150.0
    pan_b03 = replace(pan_b03, opens=op, closes=cl, settlements=st,
                      retire=np.zeros_like(pan_b03.retire),
                      tradable=np.ones_like(pan_b03.tradable),
                      eligible=np.ones_like(pan_b03.eligible),
                      survivors=np.ones_like(pan_b03.survivors))
    nav_b03, _ = ba3_engine.thresholds(pan_b03, np.full_like(cl, 100.0), [[80., 20., 0., 0.]], 0.0, 1)
    b03_ok = (
        np.allclose(delta_locked, [[0.0, 0.0]])
        and np.allclose(delta_reduce, [[0.0, -2.0]])
        and bool(np.isnan(nav_b03[:, 2:]).all())
    )
    results["SA1-B03"] = {
        "status": "FIXED" if b03_ok else "FAILED",
        "delta_locked_neg_avail": delta_locked.tolist(),
        "delta_reduce_neg_avail": delta_reduce.tolist(),
        "open_insolvency_terminal_nan": bool(np.isnan(nav_b03[:, 2:]).all()),
    }

    # --- SA1-B04: BA3 Surface numeric array, vectorized terrain, PartWriter batching ---
    rng = np.random.default_rng(77)
    arr4 = rng.normal(0.5, 1.0, (5, 5, 3, 2))
    arr4[2, 2, 1, 0] = np.nan
    arr4[1, 3, 0, 1] = -np.inf
    med_v, flg_v = ba3_analysis.terrain(arr4)
    terrain_match = True
    for idx in np.ndindex(arr4.shape):
        nb = np.array([arr4[j] for j in ba3_analysis.neighbors(idx, arr4.shape)])
        nb = np.where(np.isfinite(nb), nb, -np.inf)
        exp_m = np.median(nb)
        inside = all(sz == 1 or 0 < i < sz - 1 for i, sz in zip(idx, arr4.shape))
        exp_f = bool(inside and np.isfinite(arr4[idx]) and arr4[idx] > 0 and exp_m > 0
                     and (nb >= 0.5 * arr4[idx]).mean() >= 0.7)
        if not ((np.isnan(med_v[idx]) and np.isnan(exp_m)) or med_v[idx] == exp_m) or bool(flg_v[idx]) != exp_f:
            terrain_match = False
            break
    pw_dir = work_dir / "sa3_b04_pw"
    pw_dir.mkdir(parents=True, exist_ok=True)
    sch = pa.schema([("x", pa.int64())])
    pw = ba3_run.PartWriter(pw_dir, "sa3_t", sch, group_rows=16, part_groups=2)
    with pw:
        for i in range(70):
            pw.write_table(pa.table({"x": [i]}, schema=sch))
    part_rgs = [pq.ParquetFile(p).metadata.num_row_groups for p in pw.parts]
    part_rows = [pq.ParquetFile(p).metadata.num_rows for p in pw.parts]
    surf = ba3_run.Surface(((1., 2.), (3., 4., 5.), (0.,), (0., 0.1)))
    bytes_per_coord = (surf.values.nbytes + surf.used.nbytes) / math.prod(surf.shape)
    b04_ok = (terrain_match and part_rows == [32, 32, 6] and part_rgs == [2, 2, 1]
              and bytes_per_coord == 33.0)
    results["SA1-B04"] = {
        "status": "FIXED" if b04_ok else "FAILED",
        "terrain_scalar_exact_match": terrain_match,
        "part_writer_rows": part_rows,
        "part_writer_row_groups": part_rgs,
        "surface_bytes_per_coord": bytes_per_coord,
    }

    # --- SA1-M01: BA1 unheld delist phantom rebalance & long/short haircut ---
    p_m01 = ba1_in / "sa3_m01.parquet"
    _write_coin_parquet(p_m01, n_days=30, n_surv=2, n_delist=1, seed=202, include_spot=False)
    df_m01 = pq.read_table(p_m01).to_pandas()
    # Flat prices=100, zero funding, DEL00USDT delists on day 15 at open=100
    df_m01["open"] = np.where(df_m01["active"].astype(bool) | df_m01["exit"].astype(bool), 100.0, np.nan)
    df_m01["close"] = np.where(df_m01["active"].astype(bool), 100.0, np.nan)
    df_m01["high"] = np.where(df_m01["active"].astype(bool), 100.0, np.nan)
    df_m01["low"] = np.where(df_m01["active"].astype(bool), 100.0, np.nan)
    df_m01["funding"] = 0.0
    df_m01["settle0"] = 0.0
    df_m01["settle8"] = 0.0
    df_m01["settle16"] = 0.0
    # Force DEL00USDT exit on day 15
    dates_sorted = sorted(df_m01["date"].unique())
    d15 = dates_sorted[15]
    is_del = df_m01["symbol"] == "DEL00USDT"
    df_m01.loc[is_del, "active"] = (df_m01.loc[is_del, "date"] < d15).astype(int)
    df_m01.loc[is_del, "exit"] = (df_m01.loc[is_del, "date"] == d15).astype(int)
    df_m01.loc[is_del & (df_m01["date"] > d15), ["open", "close", "high", "low", "volume", "qvol"]] = np.nan
    df_m01.loc[is_del & (df_m01["date"] == d15), ["close", "high", "low", "volume", "qvol"]] = np.nan
    df_m01.loc[is_del & (df_m01["date"] <= d15), "open"] = 100.0
    df_m01.loc[is_del & (df_m01["date"] < d15), ["close", "high", "low"]] = 100.0
    df_m01.loc[is_del & (df_m01["date"] < d15), ["volume", "qvol"]] = 10000.0
    pq.write_table(pa.Table.from_pandas(df_m01, preserve_index=False), p_m01, compression="zstd")
    cfg_m01 = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05, scenarios=[{"cost": 1, "delay": 0}],
        families={"CR-XSREV-DN": {"lookback": [1], "rebal_step": [1]}},
        panel=dict(path=str(p_m01), sha256=ba1_panel.checksum(p_m01), universe="um",
                   delisted={"DEL00USDT": "external/crypto/binance_delisted/SA3_SYNTH"}),
    )
    pan_m01 = ba1_panel.prepare_panel(cfg_m01)
    pan_m01_surv = pan_m01.select([s for s in pan_m01.symbols if s != "DEL00USDT"])
    eng_surv = ba1_panel.Execution(pan_m01_surv, "crypto", 0.001, 1, pan_m01_surv.symbols, 0.30)
    eng_full = ba1_panel.Execution(pan_m01, "crypto", 0.001, 1, pan_m01.symbols, 0.30)
    eng_nohc = ba1_panel.Execution(pan_m01, "crypto", 0.001, 1, pan_m01.symbols, 0.0)
    days_m01 = np.array([1])
    w_surv = np.array([[0.5, 0.5]])
    del_idx = pan_m01.symbols.index("DEL00USDT")
    w_unheld = np.insert(w_surv, del_idx, 0.0, axis=1)
    nav_s = eng_surv.run(days_m01, w_surv)
    nav_u, forced_u = eng_full.run(days_m01, w_unheld, details=True)
    # Held long vs held short with haircut=0.30
    w_long = np.zeros((1, 3)); w_long[0, del_idx] = 0.5
    w_short = np.zeros((1, 3)); w_short[0, del_idx] = -0.5
    nav_l_hc, f_l = eng_full.run(days_m01, w_long, details=True)
    nav_l_0 = eng_nohc.run(days_m01, w_long)
    nav_sh_hc, f_sh = eng_full.run(days_m01, w_short, details=True)
    nav_sh_0 = eng_nohc.run(days_m01, w_short)
    m01_ok = (
        np.allclose(nav_s, nav_u, atol=1e-14, rtol=0) and forced_u == 0
        and f_l == 1 and nav_l_hc[-1] < nav_l_0[-1] - 0.14
        and f_sh == 1 and nav_sh_hc[-1] < nav_sh_0[-1] - 0.14
    )
    results["SA1-M01"] = {
        "status": "FIXED" if m01_ok else "FAILED",
        "unheld_delist_nav_diff": float(np.max(np.abs(nav_s - nav_u))),
        "unheld_forced_exits": forced_u,
        "long_haircut_delta_nav": float(nav_l_hc[-1] - nav_l_0[-1]),
        "short_haircut_delta_nav": float(nav_sh_hc[-1] - nav_sh_0[-1]),
    }

    # --- SA1-M02: BA1 sparse circular shift wrap-around & Sharpe null ---
    starts_seen = []
    first_weights_seen = []
    class _SpyClock:
        final = 46
        lag = 1
        def run(self, d, w, fast=False):
            if not fast:
                starts_seen.append(int(d[0]))
                first_weights_seen.append(float(w[0, 0]))
            return 0.0 if fast else np.linspace(1.0, 1.05, 47)
        @staticmethod
        def sharpe(nav, ff, ann):
            return 0.5
    spy_out = ba1_panel.null_scores(
        _SpyClock(), np.array([5, 15, 25, 35]), np.array([[1.], [2.], [3.], [4.]]),
        0.0, 0.0, seed=42, draws=1000, ann=365
    )
    m02_ok = (len(spy_out) == 1000 and all(s == 5 for s in starts_seen)
              and set(first_weights_seen) == {1.0, 2.0, 3.0, 4.0}
              and all(isinstance(pair, tuple) and len(pair) == 2 for pair in spy_out))
    results["SA1-M02"] = {
        "status": "FIXED" if m02_ok else "FAILED",
        "all_shifts_start_at_first_day": all(s == 5 for s in starts_seen),
        "wrapped_initial_weights_seen": sorted(set(first_weights_seen)),
        "returns_net_and_sharpe_null": all(isinstance(p, tuple) and len(p) == 2 for p in spy_out),
    }

    # --- SA1-M03: BA1 shard-count-independent checkpoints & fail-closed incomplete merge ---
    m03_dir = work_dir / "ba1_sa3_m03"
    m03_dir.mkdir(parents=True, exist_ok=True)
    cfg_m03 = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05, checkpoint_groups=2,
        scenarios=[{"cost": 1, "delay": 0}],
        families={"CR-XSREV-DN": {"lookback": [1, 2, 3, 4], "rebal_step": [1, 2]}},
        panel=dict(path=str(p_m01), sha256=ba1_panel.checksum(p_m01), universe="um",
                   delisted={"DEL00USDT": "external/crypto/binance_delisted/SA3_SYNTH"}),
    )
    cfg_m03_path = ba1_in / "sa3_m03_cfg.json"
    cfg_m03_path.write_text(ba1_batch.encode(cfg_m03))
    def _dummy_eval(cell):
        return dict(net=0.10, excess=0.05, sharpe=1.0, mdd=0.05, forced_delist_exits=0,
                    returns=[0.002, -0.001] * 20, null=[0.0] * 1000, null_sharpe_exceed=0,
                    time=[0.02, 0.03], symbols=[0.02, 0.03], concentration=[0.4, 0.5])
    # Run shards 0/4 and 1/4 only (2 of 4 parts)
    ba1_batch.run_shard(cfg_m03, _dummy_eval, m03_dir, 0, 4, "b_m03")
    ba1_batch.run_shard(cfg_m03, _dummy_eval, m03_dir, 1, 4, "b_m03")
    # Merge via CLI while incomplete -> MUST fail closed (non-zero exit) and NOT publish ba1_merge.json
    p_inc = subprocess.run(
        [sys.executable, "-B", str(AWS_SPRINT / "ba1_batch.py"), "merge", str(cfg_m03_path), str(m03_dir)],
        capture_output=True, text=True,
    )
    incomplete_blocked = (p_inc.returncode != 0 and not (m03_dir / "ba1_merge.json").exists())
    # Repartition 4 -> 2 shards and finish; parts 0,1 must NOT be rewritten
    p0_mt = (m03_dir / "ba1_part_00000000.parquet").stat().st_mtime_ns
    p1_mt = (m03_dir / "ba1_part_00000001.parquet").stat().st_mtime_ns
    ba1_batch.run_shard(cfg_m03, _dummy_eval, m03_dir, 0, 2, "b_m03")
    ba1_batch.run_shard(cfg_m03, _dummy_eval, m03_dir, 1, 2, "b_m03")
    reused_after_repart = (
        (m03_dir / "ba1_part_00000000.parquet").stat().st_mtime_ns == p0_mt
        and (m03_dir / "ba1_part_00000001.parquet").stat().st_mtime_ns == p1_mt
    )
    # Merge with count=1 (default) must find all 4 parts
    agg_m03 = ba1_batch.aggregate(cfg_m03, m03_dir, 1, "b_m03")
    # Legacy dir guard
    legacy_dir = m03_dir / "ba1_shard_00000_of_00004"
    legacy_dir.mkdir()
    legacy_blocked = False
    try:
        ba1_batch.aggregate(cfg_m03, m03_dir, 1, "b_m03")
    except ValueError as e:
        legacy_blocked = "legacy" in str(e)
    legacy_dir.rmdir()
    m03_ok = (incomplete_blocked and reused_after_repart
              and agg_m03["status_counts"] == {"ok": 16} and legacy_blocked)
    results["SA1-M03"] = {
        "status": "FIXED" if m03_ok else "FAILED",
        "incomplete_merge_blocked": incomplete_blocked,
        "repartition_reused_existing_parts": reused_after_repart,
        "default_shard_merge_ok_count": agg_m03["status_counts"],
        "legacy_dir_blocked": legacy_blocked,
    }

    # --- SA1-M04: BA_INTERFACE v1 ID alignment, 4-condition SURVIVORSHIP_FLAG, 60/40, bear ---
    p_ba2 = ba2_registry.get_plugin("ba2_coin_funding_carry")
    cfg_m04 = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05, min_qvol_usd=1_000_000.0, delist_haircut=0.30,
        scenarios=[{"cost": 1, "delay": 0}],
        families={p_ba2.name: {k: [v] for k, v in p_ba2.default_params.items()}},
    )
    cells_m04 = list(ba1_batch.iter_cells(cfg_m04))
    id_matches = []
    for cid, cell in cells_m04:
        spec = ba2_registry.make_cell_spec(
            market="coin", plugin=p_ba2.name, universe_mode=cell["mode"],
            params=cell["params"], cost_mult=float(cell["cost"]), lag=1 + cell["delay"],
            min_qvol_usd=1_000_000.0, delist_haircut=0.30,
        )
        id_matches.append(cid == spec.cell_id and cell["pair_id"] == spec.pair_key)
    # Test all 4 SURVIVORSHIP_FLAG triggers
    flag_checks = {}
    for cond_name, s_ovr, f_ovr in [
        ("delta_net_0.05", {"net": 0.20, "sharpe": 1.0, "mdd": 0.10}, {"net": 0.14, "sharpe": 1.0, "mdd": 0.10, "forced_delist_exits": 0}),
        ("delta_sharpe_0.15", {"net": 0.20, "sharpe": 1.20, "mdd": 0.10}, {"net": 0.19, "sharpe": 1.00, "mdd": 0.10, "forced_delist_exits": 0}),
        ("delta_mdd_0.05", {"net": 0.20, "sharpe": 1.0, "mdd": 0.10}, {"net": 0.19, "sharpe": 1.0, "mdd": 0.16, "forced_delist_exits": 0}),
        ("forced_exit_0.02", {"net": 0.20, "sharpe": 1.0, "mdd": 0.10}, {"net": 0.175, "sharpe": 1.0, "mdd": 0.10, "forced_delist_exits": 1}),
        ("clean_pair", {"net": 0.20, "sharpe": 1.0, "mdd": 0.10}, {"net": 0.19, "sharpe": 0.98, "mdd": 0.11, "forced_delist_exits": 0}),
    ]:
        d_sub = work_dir / f"ba1_sa3_m04_{cond_name}"
        d_sub.mkdir(parents=True, exist_ok=True)
        def _ev(c, so=s_ovr, fo=f_ovr):
            base = dict(excess=0.05, returns=[0.002, -0.001] * 20, null=[0.0] * 1000,
                        null_sharpe_exceed=0, time=[0.02, 0.03], symbols=[0.02, 0.03],
                        concentration=[0.4, 0.5])
            base.update(so if c["mode"] == "survivor_only" else fo)
            return base
        ba1_batch.run_shard(cfg_m04, _ev, d_sub, 0, 1, f"b_{cond_name}")
        rep = ba1_batch.aggregate(cfg_m04, d_sub, 1, f"b_{cond_name}")
        flag_checks[cond_name] = rep["pairs"][0]["status"]
    m04_ok = (all(id_matches)
              and flag_checks["delta_net_0.05"] == "SURVIVORSHIP_FLAG"
              and flag_checks["delta_sharpe_0.15"] == "SURVIVORSHIP_FLAG"
              and flag_checks["delta_mdd_0.05"] == "SURVIVORSHIP_FLAG"
              and flag_checks["forced_exit_0.02"] == "SURVIVORSHIP_FLAG"
              and flag_checks["clean_pair"] == "PAIRED")
    results["SA1-M04"] = {
        "status": "FIXED_WITH_CAVEATS" if m04_ok else "FAILED",
        "v1_id_and_pair_key_match": all(id_matches),
        "survivorship_4_conditions": flag_checks,
        "caveat": "US symbol_split_valid=False causes gates['cost_2x'] and gates['delay_1bar'] to be permanently False for US (see REG-4); config['survivorship_gap'] is dead (see REG-6).",
    }

    # --- SA1-M05: BA3 lag=2 pending stop & failed entry ---
    pan_m05 = ba3_run.synthetic("us_etf", days=10, n=1)
    op5 = np.full((10, 1), 100.0)
    cl5 = op5.copy()
    cl5[4] = 85.0
    sig5 = np.full((10, 1), 40.0)
    sig5[[0, 5]] = 90.0
    _, ep_stop = ba3_engine.thresholds(replace(pan_m05, opens=op5, closes=cl5), sig5,
                                       np.array([[80., 20., 0., 0.10]]), 0.0, 2)
    # Untradable failed entry lag=1
    pan_f1 = ba3_run.synthetic("us_etf", days=8, n=1)
    tr1 = pan_f1.tradable.copy(); tr1[1] = False
    sig_f1 = np.full((8, 1), 40.0); sig_f1[0] = 90.0
    _, ep_f1 = ba3_engine.thresholds(replace(pan_f1, tradable=tr1), sig_f1,
                                     np.array([[80., 20., 0., 0.]]), 0.0, 1)
    # Untradable failed entry lag=2 (REGRESSION CHECK!)
    pan_f2 = ba3_run.synthetic("us_etf", days=8, n=1)
    tr2 = pan_f2.tradable.copy(); tr2[2] = False
    sig_f2 = np.full((8, 1), 40.0); sig_f2[0] = 90.0
    _, ep_f2 = ba3_engine.thresholds(replace(pan_f2, tradable=tr2), sig_f2,
                                     np.array([[80., 20., 0., 0.]]), 0.0, 2)
    results["SA1-M05"] = {
        "status": "PARTIAL_REGRESSION" if (ep_stop[0].sum() == 1 and ep_f1[0].sum() == 0 and ep_f2[0].sum() > 0)
                  else ("FIXED" if (ep_stop[0].sum() == 1 and ep_f1[0].sum() == 0 and ep_f2[0].sum() == 0) else "FAILED"),
        "lag2_pending_stop_trades": int(ep_stop[0].sum()),
        "lag1_failed_entry_trades": int(ep_f1[0].sum()),
        "lag2_failed_entry_trades": int(ep_f2[0].sum()),
    }

    # --- SA1-M06: BA3 score_for past eligible masking ---
    pan_m06 = ba3_run.synthetic("us_etf", days=14, n=1)
    cl6 = np.full((14, 1), 100.0); cl6[:5] = 1.0
    el6 = np.ones((14, 1), dtype=bool); el6[:5] = False
    sc6 = ba3_run.score_for(replace(pan_m06, closes=cl6, eligible=el6), "momentum", (5, 1))
    m06_ok = bool(np.isnan(sc6[:10]).all() and np.isfinite(sc6[10:13]).all() and np.isnan(sc6[13]).all())
    results["SA1-M06"] = {
        "status": "FIXED" if m06_ok else "FAILED",
        "score_first_10_all_nan": bool(np.isnan(sc6[:10]).all()),
        "score_day10_val": float(sc6[10, 0]),
    }

    # --- SA1-M07: BA3 DSR sigma floor & cross-family reservoir sampling ---
    daily7 = np.array([0.01, -0.005, 0.015, 0.008, -0.002, 0.012, 0.004, -0.003] * 5)
    dsr_1 = ba3_analysis.dsr(daily7, 1, 0.0)
    dsr_1e9 = ba3_analysis.dsr(daily7, 1_000_000_000, 0.0)
    # Test cross-family reservoir sampling across 3 families in walk()
    pan_m07 = ba3_run.synthetic("coin", days=90, n=6)
    axes_m07 = ((30., 50., 70.), (20., 40., 60.), (0.,), (0.,))
    scores_m07 = {
        "f1": ba3_run.score_for(pan_m07, "momentum", (3, 1)),
        "f2": ba3_run.score_for(pan_m07, "momentum", (5, -1)),
        "f3": ba3_run.score_for(pan_m07, "momentum", (7, 1)),
    }
    w7_dir = work_dir / "sa3_m07_walk"
    w7_dir.mkdir(parents=True, exist_ok=True)
    ts7 = pa.schema([("family", pa.string()), ("fold", pa.int16()), ("stage", pa.string()),
                     *((a, pa.float64()) for a in ba3_engine.AXES), ("sharpe", pa.float64()),
                     ("neighbor_median", pa.float64()), ("plateau", pa.bool_())])
    with ba3_run.PartWriter(w7_dir, "c", ba3_run.ROW) as cw, ba3_run.PartWriter(w7_dir, "t", ts7) as tw:
        _, _, sampled_m07, _ = ba3_run.walk(cw, tw, pan_m07, axes_m07, axes_m07, scores_m07, 16, 2)
    # Check distinct seeds per (family, fold, stage)
    seeds_m07 = {int(ba3_run.digest([f, fold, "coarse"]), 16) for f in ("f1", "f2", "f3") for fold in (0, 1)}
    m07_ok = (dsr_1e9 < dsr_1 and dsr_1e9 < 0.05 and len(seeds_m07) == 6 and len(sampled_m07) > 0)
    results["SA1-M07"] = {
        "status": "FIXED" if m07_ok else "FAILED",
        "dsr_trials_1_sigma0": round(dsr_1, 6),
        "dsr_trials_1e9_sigma0": round(dsr_1e9, 6),
        "unique_family_fold_seeds": len(seeds_m07),
        "reservoir_sample_count": len(sampled_m07),
    }

    # --- SA1-M08: BA3 load_panel path whitelist, SHA-256, cutoff check ---
    m08_checks = {}
    with patch("pathlib.Path.open", side_effect=AssertionError("opened")):
        for label, pth, end_s in [
            ("outside_ba3_inputs", Path("cache/sa3_bad.npz"), "2023-11-06"),
            ("post_cutoff_declared", Path("cache/ba3_inputs/sa3_bad.npz"), "2023-11-07"),
            ("sealed_declared", Path("cache/ba3_inputs/sa3_bad.npz"), "2026-06-01"),
        ]:
            try:
                ba3_run.load_panel(pth, "coin", 0.0, 0.0, end_s, "0" * 64)
                m08_checks[label] = False
            except ValueError:
                m08_checks[label] = True
    # Create a real synthetic NPZ inside cache/ba3_inputs whose internal date exceeds cutoff
    bad_npz = ba3_in / "sa3_m08_postcutoff.npz"
    bad_dates = np.datetime64("2023-11-05") + np.arange(5)  # ends 2023-11-09 > 2023-11-06
    np.savez(bad_npz, dates=bad_dates, symbols=np.array(["BTCUSDT"], dtype=str),
             opens=np.ones((5, 1)), closes=np.ones((5, 1)), settlements=np.zeros((5, 3, 1)),
             tradable=np.ones((5, 1), dtype=bool), eligible=np.ones((5, 1), dtype=bool),
             retire=np.zeros((5, 1), dtype=bool), survivors=np.ones(1, dtype=bool))
    bad_sha = ba1_panel.checksum(bad_npz)
    # Wrong SHA blocked before np.load
    with patch("numpy.load", side_effect=AssertionError("np.load called on bad sha")):
        try:
            ba3_run.load_panel(bad_npz, "coin", 0.0, 0.0, "2023-11-06", "f" * 64)
            m08_checks["bad_sha_before_npload"] = False
        except ValueError:
            m08_checks["bad_sha_before_npload"] = True
    # Valid SHA but internal dates exceed cutoff -> blocked at validate_dates before reading opens/closes
    try:
        ba3_run.load_panel(bad_npz, "coin", 0.0, 0.0, "2023-11-06", bad_sha)
        m08_checks["internal_date_mismatch_blocked"] = False
    except ValueError:
        m08_checks["internal_date_mismatch_blocked"] = True
    results["SA1-M08"] = {
        "status": "PARTIAL_BY_DESIGN" if all(m08_checks.values()) else "FAILED",
        "checks": m08_checks,
        "residual_note": "SHA-256 verification reads raw file bytes before dates check; no independent signed manifest binding SHA->cutoff.",
    }

    # --- SA1-M09: BA3 KR rejection ---
    with patch("pathlib.Path.open", side_effect=AssertionError("opened")):
        try:
            ba3_run.load_panel(Path("cache/ba3_inputs/sa3_kr.npz"), "kr", 0.0, 0.0, "2018-10-26", "0" * 64)
            m09_blocked = False
        except ValueError as e:
            m09_blocked = "asymmetric" in str(e)
    m09_cutoff_ok = (ba3_engine.CUTOFF["kr"] == "2018-10-26" and ba1_batch.CUTOFFS["kr"] == "2018-10-26")
    results["SA1-M09"] = {
        "status": "FIXED" if (m09_blocked and m09_cutoff_ok) else "FAILED",
        "kr_rejected_before_open": m09_blocked,
        "kr_cutoff_2018_10_26": m09_cutoff_ok,
    }

    # --- SA1-M10: BA3 row_id uniqueness & interruption durability ---
    pan_m10 = ba3_run.synthetic("coin", days=30, n=4)
    r_m10 = np.array([[50., 30., 0., 0.]])
    nav10, ep10 = ba3_engine.thresholds(pan_m10, ba3_run.score_for(pan_m10, "momentum"), r_m10, 0.0006, 1)
    row_a = ba3_run.records(pan_m10, "momentum", "with_delisted", r_m10, 1., 1, 0, "coarse", "inner_train_A", nav10, ep10)[0]
    row_b = ba3_run.records(pan_m10, "momentum", "with_delisted", r_m10, 1., 1, 1, "outer", "time_second_full", nav10, ep10)[0]
    m10_dir = work_dir / "sa3_m10_interrupt"
    m10_dir.mkdir(parents=True, exist_ok=True)
    pw10 = ba3_run.PartWriter(m10_dir, "ba3_cells", ba3_run.ROW, group_rows=2, part_groups=2)
    try:
        with pw10:
            for k in range(7):
                ba3_run.write_rows(pw10, [row_a])
                if k == 5:
                    raise RuntimeError("simulated spot preemption")
    except RuntimeError:
        pass
    committed_parts = sorted(m10_dir.glob("ba3_cells_*.parquet"))
    pending_files = sorted(m10_dir.glob("*.pending"))
    readable_rows = pq.read_table(committed_parts[0]).num_rows if committed_parts else 0
    m10_ok = (row_a["cell_id"] == row_b["cell_id"] and row_a["row_id"] != row_b["row_id"]
              and len(committed_parts) == 1 and readable_rows == 4 and len(pending_files) == 1)
    results["SA1-M10"] = {
        "status": "PARTIAL_BY_DESIGN" if m10_ok else "FAILED",
        "cell_id_same_row_id_distinct": row_a["cell_id"] == row_b["cell_id"] and row_a["row_id"] != row_b["row_id"],
        "committed_parts_after_crash": len(committed_parts),
        "committed_rows_readable": readable_rows,
        "pending_leftover_count": len(pending_files),
        "residual_note": "BA3 lacks sharding/merge and CLI auto-resume (out.mkdir(exist_ok=False)).",
    }

    # --- SA1-M11: BA3 SURVIVORSHIP_FLAG wired into all_pass & full-TRAIN annual_relative ---
    pan_m11 = ba3_run.synthetic("coin", days=121, n=8)
    # Give it BTCUSDT so annual_relative actually evaluates
    pan_m11 = replace(pan_m11, symbols=("BTCUSDT", *pan_m11.symbols[1:]))
    sig11 = ba3_run.score_for(pan_m11, "momentum")
    buf11 = pa.BufferOutputStream()
    with pq.ParquetWriter(buf11, ba3_run.ROW, compression="zstd") as w11:
        c11, g11, d11 = ba3_run.infer_gate(w11, (pan_m11, sig11), "momentum", (45., 30., 0., 0.),
                                           0, (0, 61, 121, np.arange(4), np.arange(4, 8)))
    # Also test survivor_only panel
    pan_m11_s = pan_m11.slice(0, 121, np.flatnonzero(pan_m11.survivors))
    sig11_s = ba3_run.score_for(pan_m11_s, "momentum")
    buf11_s = pa.BufferOutputStream()
    with pq.ParquetWriter(buf11_s, ba3_run.ROW, compression="zstd") as w11s:
        _, g11_s, _ = ba3_run.infer_gate(w11s, (pan_m11_s, sig11_s), "momentum", (45., 30., 0., 0.),
                                         0, (0, 61, 121, np.arange(3), np.arange(3, 6)))
    item11 = dict(gates=g11)
    ba3_run.corrections([], [(item11, d11)], c11, 0)
    m11_ok = (
        "survivorship_pass" in g11
        and g11_s["survivorship_pass"] is False
        and g11_s["survivorship_warning"] == "SURVIVOR_ONLY_EXPLORATORY_ONLY"
        and g11["missing_bear_years"] == [2018, 2022]
        and g11["bear_pass"] is False
        and g11["all_pass"] is False
    )
    results["SA1-M11"] = {
        "status": "FIXED" if m11_ok else "FAILED",
        "with_delisted_survivorship_pass": g11["survivorship_pass"],
        "survivor_only_survivorship_pass": g11_s["survivorship_pass"],
        "survivor_only_warning": g11_s["survivorship_warning"],
        "missing_bear_years": g11["missing_bear_years"],
        "bear_pass": g11["bear_pass"],
        "all_pass": g11["all_pass"],
    }
    return results


# ===========================================================================
# PART 2: Regression Hunt (New / Residual Defects in FX1)
# ===========================================================================
def hunt_regressions(work_dir: Path, ba1_in: Path, ba3_in: Path) -> dict:
    findings = {}

    # --- REG-1: BA3 lag=2 failed entry still enters next day via stale pending[slot] ---
    pan_r1 = ba3_run.synthetic("us_etf", days=8, n=1)
    tr_r1 = pan_r1.tradable.copy()
    tr_r1[2] = False  # Block day 0's entry scheduled for day 2
    sig_r1 = np.full((8, 1), 40.0)
    sig_r1[0] = 90.0  # Day 0 >= entry(80); Days 1..7 = 40 < entry(80)
    nav_r1, ep_r1 = ba3_engine.thresholds(replace(pan_r1, tradable=tr_r1), sig_r1,
                                          np.array([[80., 20., 0., 0.]]), 0.0, 2)
    findings["REG-1_ba3_lag2_failed_entry_stale_pending"] = {
        "confirmed_bug": bool(ep_r1[0].sum() > 0),
        "severity": "MAJOR",
        "trades_executed_despite_blocked_entry": int(ep_r1[0].sum()),
        "nav_day3_changed": bool(not np.isclose(nav_r1[0, 3], 1.0)),
    }

    # --- REG-2: BA3 post-insolvency phantom 00:00 funding & zombie trade ---
    pan_r2 = ba3_run.synthetic("coin", days=15, n=3).slice(0, 8, np.array([0]))
    op2 = np.full((8, 1), 100.0)
    cl2 = np.full((8, 1), 100.0)
    st2 = np.zeros((8, 3, 1))
    st2[2, 1, 0] = 200.0   # 08:00 UTC day 2 bankrupts close NAV (nav_close < 0)
    st2[3, 0, 0] = -500.0  # 00:00 UTC day 3 runs BEFORE qty[insolvent]=0 -> flips cash positive!
    pan_r2 = replace(pan_r2, opens=op2, closes=cl2, settlements=st2,
                     retire=np.zeros((8, 1), dtype=bool),
                     tradable=np.ones((8, 1), dtype=bool),
                     eligible=np.ones((8, 1), dtype=bool),
                     survivors=np.ones(1, dtype=bool))
    tape_r2 = np.full((1, 8, 1), np.nan)
    tape_r2[0, 0, 0] = 1.0  # enter day 1
    tape_r2[0, 2, 0] = 1.0  # scheduled day 3 (after day 2 insolvency!)
    tape_r2[0, 4, 0] = 0.0  # exit day 5
    nav_r2, ep_r2 = ba3_engine.fixed_weights(pan_r2, tape_r2, 0.0, 1)
    findings["REG-2_ba3_post_insolvency_zombie_trade"] = {
        "confirmed_bug": bool(ep_r2[0].sum() > 0),
        "severity": "MINOR/MAJOR",
        "nav_from_day2_all_nan": bool(np.isnan(nav_r2[0, 2:]).all()),
        "phantom_closed_episodes_after_bankruptcy": int(ep_r2[0].sum()),
    }

    # --- REG-3: BA3 registered_execution impossible contract for coin with_delisted ---
    ba2_coin = ba2_loaders.make_synthetic_coin_panel(n_days=90, n_survivors=6, n_delisted=2, seed=303, mode="with_delisted")
    arr_ba3 = ba2_adapters.ba2_coin_panel_to_ba3_arrays(ba2_coin, haircut=0.30)
    ba3_coin_pan = ba3_engine.Panel(
        "coin", arr_ba3["dates"], tuple(arr_ba3["symbols"].tolist()),
        arr_ba3["opens"], arr_ba3["closes"], arr_ba3["settlements"],
        arr_ba3["tradable"], arr_ba3["eligible"], arr_ba3["retire"],
        arr_ba3["survivors"], 0.30, ba2_coin.min_qvol_usd,
    ).validate()
    # Check retire index vs ba2_coin.delist_day and Panel.validate contradiction
    dd_col = next(i for i, d in enumerate(ba2_coin.delist_day) if d is not None)
    dd_val = ba2_coin.delist_day[dd_col]
    ba2_tradable_at_dd = bool(ba2_coin.tradable[dd_val, dd_col])
    ba3_adapter_retire_at_dd_plus_1 = bool(ba3_coin_pan.retire[dd_val + 1, dd_col])
    # Try building a BA3 Panel with retire[dd]=True and tradable==ba2_coin.tradable -> Panel.validate MUST fail
    ret_at_dd = np.zeros_like(ba3_coin_pan.retire)
    for col, d in enumerate(ba2_coin.delist_day):
        if d is not None:
            ret_at_dd[d, col] = True
    validate_rejects_retire_at_dd = False
    try:
        replace(ba3_coin_pan, retire=ret_at_dd, tradable=ba2_coin.tradable).validate()
    except ValueError:
        validate_rejects_retire_at_dd = True
    # Also test calling registered_execution with a mock long_only coin plugin against valid ba3_coin_pan
    fake_plug = SimpleNamespace(
        name="sa3_fake_coin", market="coin", long_only=True,
        supported_universe_modes=("survivor_only", "with_delisted"),
        axes={"k": (2,)}, warmup=10, step_fn=lambda p: 5,
        weights_fn=lambda m, d, p: np.zeros((len(d), len(m.symbols))),
    )
    fake_cell = ba2_registry.make_cell_spec(
        market="coin", plugin="sa3_fake_coin", universe_mode="with_delisted",
        params={"k": 2}, cost_mult=1.0, lag=1, min_qvol_usd=ba2_coin.min_qvol_usd, delist_haircut=0.30,
    ).to_dict()
    reg_exec_err = None
    with patch("ba2_registry.get_plugin", return_value=fake_plug):
        try:
            ba3_run.registered_execution(ba3_coin_pan, ba2_coin, fake_cell)
        except ValueError as e:
            reg_exec_err = str(e)
    findings["REG-3_ba3_registered_execution_coin_delist_contradiction"] = {
        "confirmed_bug": bool(ba2_tradable_at_dd and ba3_adapter_retire_at_dd_plus_1
                              and validate_rejects_retire_at_dd and reg_exec_err is not None),
        "severity": "MAJOR",
        "ba2_tradable_at_delist_day": ba2_tradable_at_dd,
        "ba3_adapter_retire_at_dd_plus_1": ba3_adapter_retire_at_dd_plus_1,
        "panel_validate_rejects_retire_at_dd": validate_rejects_retire_at_dd,
        "registered_execution_error": reg_exec_err,
    }

    # --- REG-4: BA1 US symbol_excess crashes on <11 ETFs & gates['cost_2x'/'delay_1bar'] permanently False for US ---
    p_us4 = ba1_in / "sa3_r4_us4.parquet"
    meta_us4 = _write_us_parquet(p_us4, ("SPY", "QQQ", "IEF", "GLD"), n_days=320)
    cfg_us4 = dict(
        market="us", train_end="2018-10-26", universe_modes=["survivor_only"],
        survivorship_gap=0.05, scenarios=[{"cost": 1, "delay": 0}],
        families={"ba2_us_vol_scaling": {"short_win": [20], "long_win": [126], "target_vol": [0.10], "rebal_step": [5]}},
        panel=dict(path=str(p_us4), sha256=meta_us4["sha256"], universe="us_etf", delisted={}),
    )
    ev_us4 = ba1_panel.build_evaluator(cfg_us4)
    cell_us4 = next(iter(ba1_batch.iter_cells(cfg_us4)))[1]
    us4_err = None
    try:
        ev_us4(cell_us4)
    except ValueError as e:
        us4_err = str(e)
    # Test B: US cost_2x / delay_1bar permanently False even when all stress metrics pass!
    cfg_us_gate = dict(
        market="us", train_end="2018-10-26", universe_modes=["survivor_only"],
        survivorship_gap=0.05, scenarios=[{"cost": 1, "delay": 0}, {"cost": 2, "delay": 0}, {"cost": 1, "delay": 1}],
        families={"ba2_us_vol_scaling": {"short_win": [20], "long_win": [126], "target_vol": [0.10], "rebal_step": [5]}},
    )
    d_r4 = work_dir / "ba1_sa3_r4_usgate"
    d_r4.mkdir(parents=True, exist_ok=True)
    def _perfect_us_eval(c):
        return dict(net=0.50, excess=0.20, benchmark=0.30, benchmark_60_40=0.25,
                    sharpe=1.8, mdd=0.05, forced_delist_exits=0,
                    annual_relative={"2018": 0.05, "2022": 0.05}, without_event_year={"2008": 0.15},
                    returns=[0.002, 0.001] * 30, null=[-0.1] * 1000, null_sharpe_exceed=0,
                    time=[0.10, 0.10], symbols=[0.10, 0.10], symbol_split_valid=False,
                    concentration=[0.3, 0.3])
    ba1_batch.run_shard(cfg_us_gate, _perfect_us_eval, d_r4, 0, 1, "b_r4")
    rep_r4 = ba1_batch.aggregate(cfg_us_gate, d_r4, 1, "b_r4")
    g_r4 = rep_r4["cells"][0]["gates"]
    findings["REG-4_ba1_us_symbol_split_and_stress_gate_poisoning"] = {
        "confirmed_bug": bool(us4_err is not None and g_r4["cost_2x"] is False and g_r4["delay_1bar"] is False),
        "severity": "MAJOR",
        "us_4etf_symbol_excess_error": us4_err,
        "us_perfect_metrics_cost_2x_gate": g_r4["cost_2x"],
        "us_perfect_metrics_delay_1bar_gate": g_r4["delay_1bar"],
        "us_perfect_metrics_benchmark_gate": g_r4["benchmark"],
        "us_perfect_metrics_static_60_40_gate": g_r4["static_60_40"],
    }

    # --- REG-5: BA1 symbol_excess passes btc_idx=-1 into ba2_coin_time_seasonality (silent altcoin aliasing) ---
    p_r5 = ba1_in / "sa3_r5_coin.parquet"
    meta_r5 = _write_coin_parquet(p_r5, n_days=110, n_surv=6, n_delist=0, seed=505, include_spot=False)
    cfg_r5 = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05, scenarios=[{"cost": 1, "delay": 0}],
        families={"ba2_coin_time_seasonality": {"pattern": ["weekend_tilt"], "trend_win": [20], "gross": [1.0], "rebal_step": [1]}},
        panel=dict(path=str(p_r5), sha256=meta_r5["sha256"], universe="um", delisted={}),
    )
    frame_r5 = ba1_panel.parquet_train(cfg_r5["panel"], "2023-11-06")
    wide5 = frame_r5.pivot(index="date", columns="symbol", values=[k for k in frame_r5 if k not in ("date", "symbol")]).sort_index()
    pan_r5 = ba1_panel.Panel(pd.DatetimeIndex(wide5.index, tz="UTC"), tuple(wide5["open"].columns),
                             {k: wide5[k].to_numpy(dtype=float) for k in wide5.columns.unique(0)}, (), "um")
    non_btc_syms = [s for s in pan_r5.symbols if s != "BTCUSDT"]
    sub_nobtc = pan_r5.select(non_btc_syms)
    plug_seas = ba2_registry.get_plugin("ba2_coin_time_seasonality")
    # Run registered_targets on sub_nobtc: should silently use btc_idx=-1 (last altcoin!) without error
    days_r5, w_r5 = ba1_panel.registered_targets(sub_nobtc, plug_seas, {"pattern": "weekend_tilt", "trend_win": 20, "gross": 1.0, "rebal_step": 1}, 0.0)
    # Perturb ONLY the last altcoin's close (making it crash so px < ma20) -> watch ALL other altcoins' weights vanish!
    sub_nobtc_crash = pan_r5.select(non_btc_syms)
    sub_nobtc_crash.values["close"] = sub_nobtc_crash.values["close"].copy()
    sub_nobtc_crash.values["close"][40:, -1] = 1.0  # Crash ONLY the last altcoin
    _, w_r5_crash = ba1_panel.registered_targets(sub_nobtc_crash, plug_seas, {"pattern": "weekend_tilt", "trend_win": 20, "gross": 1.0, "rebal_step": 1}, 0.0)
    other_cols_zeroed = bool(np.any(w_r5[:, :-1] != 0) and np.all(w_r5_crash[:, :-1] == 0))
    findings["REG-5_ba1_btc_idx_minus1_silent_altcoin_aliasing"] = {
        "confirmed_bug": other_cols_zeroed,
        "severity": "MAJOR",
        "non_btc_half_nonzero_before_last_alt_crash": int(np.count_nonzero(w_r5[:, :-1])),
        "non_btc_half_nonzero_after_last_alt_crash": int(np.count_nonzero(w_r5_crash[:, :-1])),
    }

    # --- REG-6: BA1 config['survivorship_gap'] validated but ignored in aggregate() ---
    cfg_r6 = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.001, scenarios=[{"cost": 1, "delay": 0}],
        families={"CR-XSREV-DN": {"lookback": [1], "rebal_step": [1]}},
    )
    d_r6 = work_dir / "ba1_sa3_r6_gap"
    d_r6.mkdir(parents=True, exist_ok=True)
    def _ev_r6(c):
        return dict(net=0.12 if c["mode"] == "survivor_only" else 0.10, excess=0.05,
                    sharpe=1.0, mdd=0.05, forced_delist_exits=0,
                    returns=[0.002, -0.001] * 20, null=[0.0] * 1000, null_sharpe_exceed=0,
                    time=[0.02, 0.03], symbols=[0.02, 0.03], concentration=[0.4, 0.5])
    ba1_batch.run_shard(cfg_r6, _ev_r6, d_r6, 0, 1, "b_r6")
    rep_r6 = ba1_batch.aggregate(cfg_r6, d_r6, 1, "b_r6")
    findings["REG-6_ba1_dead_survivorship_gap_config"] = {
        "confirmed_bug": rep_r6["pairs"][0]["status"] == "PAIRED",
        "severity": "MINOR",
        "configured_survivorship_gap": 0.001,
        "observed_gap": round(rep_r6["pairs"][0]["gap"], 6),
        "pair_status": rep_r6["pairs"][0]["status"],
    }

    # --- REG-7: BA1 registered_targets does not enforce ~eligible[days] (only ~active) ---
    # Create a mock BA2 plugin that allocates to an active-but-illiquid symbol (min_qvol_usd=1e99)
    illiquid_plug = SimpleNamespace(
        name="sa3_bad_pit", market="coin", long_only=True,
        supported_universe_modes=("survivor_only", "with_delisted"),
        axes={"k": (1,)}, warmup=10, step_fn=lambda p: 5,
        required_fields=("closes",),
        weights_fn=lambda m, d, p: np.full((len(d), len(m.symbols)), 1.0 / len(m.symbols)),
    )
    pit_breach_accepted = False
    try:
        ba1_panel.registered_targets(pan_r5, illiquid_plug, {"k": 1}, 1e99)
        pit_breach_accepted = True
    except ValueError:
        pit_breach_accepted = False
    findings["REG-7_ba1_registered_targets_misses_pit_eligible_check"] = {
        "confirmed_bug": pit_breach_accepted,
        "severity": "MINOR",
        "illiquid_allocation_accepted_at_min_qvol_1e99": pit_breach_accepted,
    }

    # --- REG-8: ba2_adapters NPZ dtype=object vs ba3_run.load_panel(allow_pickle=False) + bool cost_mult ---
    bad_obj_npz = ba3_in / "sa3_r8_obj_sym.npz"
    np.savez(bad_obj_npz, **arr_ba3)
    obj_err = None
    try:
        ba3_run.load_panel(bad_obj_npz, "coin", 0.30, ba2_coin.min_qvol_usd,
                           str(arr_ba3["dates"][-1]), ba1_panel.checksum(bad_obj_npz))
    except ValueError as e:
        obj_err = str(e)
    # Check boolean cost_mult=True accepted by ba3_run.registered_execution line 272 (mult not in (1., 2.))
    # Check boolean scenario cost/delay accepted by ba1_batch.grid_spec
    cfg_bool = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05, scenarios=[{"cost": True, "delay": False}],
        families={"CR-XSREV-DN": {"lookback": [1], "rebal_step": [1]}},
    )
    bool_scen_accepted = False
    try:
        ba1_batch.grid_spec(cfg_bool)
        bool_scen_accepted = True
    except ValueError:
        bool_scen_accepted = False
    findings["REG-8_ba2_adapter_npz_object_dtype_and_bool_leak"] = {
        "confirmed_bug": bool(obj_err is not None or bool_scen_accepted),
        "severity": "MINOR",
        "ba2_adapters_npz_allow_pickle_error": obj_err,
        "ba1_scenario_accepts_bool_true_false": bool_scen_accepted,
    }

    return findings


# ===========================================================================
# PART 3: End-to-End Integration Smoke (BA1 + BA2 plugins + BA3, 100~1000 cells)
# ===========================================================================
def run_integration_smoke(work_dir: Path, ba1_in: Path, ba3_in: Path) -> dict:
    smoke = {}

    # 3A. Shared synthetic coin panel (180d, 10 surv + 3 delisted, with spot_close)
    coin_pq = ba1_in / "sa3_smoke_coin.parquet"
    coin_meta = _write_coin_parquet(coin_pq, n_days=180, n_surv=10, n_delist=3, seed=20261207, include_spot=True)

    # 3B. BA1 + BA2 Coin plugins: 3 plugins -> 24 param combos x 3 scenarios x 2 modes = 144 cells
    #     checkpoint_groups=6 -> 4 parts x 36 cells = 144 cells
    ba1_cfg = dict(
        market="crypto",
        train_end="2023-11-06",
        universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05,
        min_qvol_usd=1_000_000.0,
        delist_haircut=0.30,
        checkpoint_groups=6,
        prior_trials=0,
        scenarios=[{"cost": 1, "delay": 0}, {"cost": 2, "delay": 0}, {"cost": 1, "delay": 1}],
        families={
            "ba2_coin_funding_carry": {"lb": [3, 7], "k": [3, 5], "rebal_step": [2, 5], "weighting": ["equal"]},
            "ba2_coin_short_reversal": {"lb": [2, 5], "k": [3, 5], "rebal_step": [2, 3], "vol_norm": [False]},
            "ba2_coin_basis": {"lb": [3, 7], "k": [3, 5], "rebal_step": [2, 5], "direction": ["carry"]},
        },
        panel=dict(
            path=str(coin_pq),
            sha256=coin_meta["sha256"],
            universe="um",
            delisted={s: f"external/crypto/binance_delisted/SA3_{s}" for s in coin_meta["delisted"]},
        ),
    )
    ba1_cfg_path = ba1_in / "sa3_smoke_ba1_coin.json"
    ba1_cfg_path.write_text(ba1_batch.encode(ba1_cfg))
    n_planned = ba1_batch.grid_size(ba1_cfg)

    def _run_ba1(cmd, out_dir, shard="0/1"):
        return subprocess.run(
            [sys.executable, "-B", str(AWS_SPRINT / "ba1_batch.py"), cmd,
             str(ba1_cfg_path), str(out_dir), "--shard", shard],
            check=True, capture_output=True, text=True,
        )

    out_single = work_dir / "ba1_sa3_single"
    out_par = work_dir / "ba1_sa3_parallel"
    out_resume = work_dir / "ba1_sa3_resume"

    # Single shard (0/1)
    t0 = time.perf_counter()
    _run_ba1("grid", out_single, "0/1")
    _run_ba1("run", out_single, "0/1")
    _run_ba1("merge", out_single, "0/1")
    t_single = time.perf_counter() - t0

    # Parallel 4 shards (0/4..3/4)
    t0 = time.perf_counter()
    procs = [subprocess.Popen(
        [sys.executable, "-B", str(AWS_SPRINT / "ba1_batch.py"), "run",
         str(ba1_cfg_path), str(out_par), "--shard", f"{i}/4"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) for i in range(4)]
    exit_codes = [p.wait() for p in procs]
    assert exit_codes == [0, 0, 0, 0], f"Parallel shard failed: {exit_codes}"
    # Merge using DEFAULT shard 0/1 (tests SA1-M03 too!)
    _run_ba1("merge", out_par, "0/1")
    t_parallel = time.perf_counter() - t0

    # Byte-for-byte comparison: merge JSON + every Parquet part file
    b_single = (out_single / "ba1_merge.json").read_bytes()
    b_par = (out_par / "ba1_merge.json").read_bytes()
    sha_single = sha256(b_single).hexdigest()
    sha_par = sha256(b_par).hexdigest()
    single_parts = sorted(out_single.glob("ba1_part_*.parquet"))
    par_parts = sorted(out_par.glob("ba1_part_*.parquet"))
    parts_byte_match = (
        [p.name for p in single_parts] == [p.name for p in par_parts]
        and all(a.read_bytes() == b.read_bytes() for a, b in zip(single_parts, par_parts))
    )
    ba1_part_sizes = [p.stat().st_size for p in single_parts]
    ba1_part_rows = [pq.ParquetFile(p).metadata.num_rows for p in single_parts]

    # Restart idempotency on out_par
    mt_before = {p.name: p.stat().st_mtime_ns for p in par_parts}
    _run_ba1("run", out_par, "0/1")
    mt_after = {p.name: p.stat().st_mtime_ns for p in par_parts}
    restart_idempotent = (mt_before == mt_after)

    # Interruption & resume test (run shards 0/4 & 1/4, inject crashed .pending, verify merge fails, resume with 0/2 & 1/2)
    _run_ba1("run", out_resume, "0/4")
    _run_ba1("run", out_resume, "1/4")
    crashed_pending = out_resume / "ba1_part_00000002.pending"
    crashed_pending.write_bytes(b"PARTIAL_CORRUPT_CRASH_BYTES")
    p_fail_merge = subprocess.run(
        [sys.executable, "-B", str(AWS_SPRINT / "ba1_batch.py"), "merge",
         str(ba1_cfg_path), str(out_resume)],
        capture_output=True, text=True,
    )
    interrupt_merge_blocked = (p_fail_merge.returncode != 0 and not (out_resume / "ba1_merge.json").exists())
    res_p0_mt = (out_resume / "ba1_part_00000000.parquet").stat().st_mtime_ns
    res_p1_mt = (out_resume / "ba1_part_00000001.parquet").stat().st_mtime_ns
    # Resume with different shard count (2 shards)
    _run_ba1("run", out_resume, "0/2")
    _run_ba1("run", out_resume, "1/2")
    _run_ba1("merge", out_resume, "0/1")
    res_reused_first_two = (
        (out_resume / "ba1_part_00000000.parquet").stat().st_mtime_ns == res_p0_mt
        and (out_resume / "ba1_part_00000001.parquet").stat().st_mtime_ns == res_p1_mt
        and not crashed_pending.exists()
    )
    sha_resume = sha256((out_resume / "ba1_merge.json").read_bytes()).hexdigest()

    # Check BA2 v1 cell_id parity on every preview cell in ba1_merge.json
    rep_ba1 = json.loads(b_single)
    v1_id_ok = all(
        c["cell_id"] == ba2_registry.make_cell_spec(
            market=c["market"], plugin=c["plugin"], universe_mode=c["universe_mode"],
            params=c["params"], cost_mult=c["cost_mult"], lag=c["lag"],
            min_qvol_usd=c["min_qvol_usd"], delist_haircut=c["delist_haircut"],
        ).cell_id
        for c in rep_ba1["cells"]
    )
    smoke["ba1_plus_ba2_coin"] = {
        "cells_planned": n_planned,
        "status_counts": rep_ba1["status_counts"],
        "single_seconds": round(t_single, 3),
        "parallel_4shard_seconds": round(t_parallel, 3),
        "merge_json_sha256_single": sha_single,
        "merge_json_sha256_parallel": sha_par,
        "merge_json_sha256_resume": sha_resume,
        "single_vs_4shard_json_byte_match": sha_single == sha_par,
        "single_vs_4shard_parts_byte_match": parts_byte_match,
        "restart_idempotent_zero_rewrites": restart_idempotent,
        "interrupt_merge_blocked": interrupt_merge_blocked,
        "resume_reused_completed_parts_and_cleared_pending": res_reused_first_two,
        "resume_vs_single_json_byte_match": sha_resume == sha_single,
        "ba2_v1_cell_id_match_all_preview": v1_id_ok,
        "part_count": len(single_parts),
        "part_rows": ba1_part_rows,
        "part_bytes": ba1_part_sizes,
        "bytes_per_cell_parquet": round(sum(ba1_part_sizes) / sum(ba1_part_rows), 2),
        "gate_pass_counts": rep_ba1["gate_pass_counts"],
    }

    # 3C. BA1 + BA2 US ETF + BA3 registered_execution end-to-end parity (11 ETFs, 340 days)
    us11_pq = ba1_in / "sa3_smoke_us11.parquet"
    us11_meta = _write_us_parquet(us11_pq, tuple(hx_us.SYMBOLS), n_days=340)
    us_cfg = dict(
        market="us", train_end="2018-10-26", universe_modes=["survivor_only"],
        survivorship_gap=0.05, min_qvol_usd=0.0, delist_haircut=0.0,
        scenarios=[{"cost": 1, "delay": 0}, {"cost": 2, "delay": 0}, {"cost": 1, "delay": 1}],
        families={"ba2_us_vol_scaling": {"short_win": [20], "long_win": [126], "target_vol": [0.10], "rebal_step": [5]}},
        panel=dict(path=str(us11_pq), sha256=us11_meta["sha256"], universe="us_etf", delisted={}),
    )
    us_pan_ba1 = ba1_panel.prepare_panel(us_cfg)
    us_plug = ba2_registry.get_plugin("ba2_us_vol_scaling")
    us_cell_ba1 = next(c for _, c in ba1_batch.iter_cells(us_cfg) if c["cost"] == 1 and c["delay"] == 0)
    eng_us, days_us, w_us = ba1_panel.evidence(us_pan_ba1, us_cell_ba1, us_plug, us_pan_ba1.symbols)
    nav_ba1_us = eng_us.run(days_us, w_us)
    # Build matching BA2 UsEtfUniversePanel and BA3 Panel, run ba3_run.registered_execution
    dates_us = us_pan_ba1.dates
    op_df = pd.DataFrame(us_pan_ba1.values["open"], index=dates_us, columns=us_pan_ba1.symbols)
    cl_df = pd.DataFrame(us_pan_ba1.values["close"], index=dates_us, columns=us_pan_ba1.symbols)
    ba2_us_pan = ba2_loaders.UsEtfUniversePanel(
        "survivor_only", us_pan_ba1.symbols, dates_us, op_df, cl_df, op_df, cl_df, False, {}
    )
    ba3_us_arr = ba2_adapters.ba2_us_panel_to_ba3_arrays(ba2_us_pan)
    ba3_us_pan = ba3_engine.Panel(
        "us_etf", ba3_us_arr["dates"], us_pan_ba1.symbols,
        ba3_us_arr["opens"], ba3_us_arr["closes"], ba3_us_arr["settlements"],
        ba3_us_arr["tradable"], ba3_us_arr["eligible"], ba3_us_arr["retire"],
        ba3_us_arr["survivors"], 0.0, 0.0,
    ).validate()
    us_cell_v1 = ba2_registry.make_cell_spec(
        market="us_etf", plugin=us_plug.name, universe_mode="survivor_only",
        params=us_cell_ba1["params"], cost_mult=1.0, lag=1, min_qvol_usd=0.0, delist_haircut=0.0,
    ).to_dict()
    nav_ba3_us, _ = ba3_run.registered_execution(ba3_us_pan, ba2_us_pan, us_cell_v1)
    # Note: BA1 registered_targets uses days = arange(warmup, n-1, step), BA3 registered_execution uses n-lag-1;
    # for lag=1 and step=5 check exact alignment or max_abs_diff across full horizon!
    us_ba1_vs_ba3_max_diff = float(np.max(np.abs(nav_ba1_us - nav_ba3_us[0])))
    smoke["ba1_ba2_ba3_us_parity"] = {
        "plugin": us_plug.name,
        "sessions": len(dates_us),
        "symbols": len(us_pan_ba1.symbols),
        "ba1_final_nav": float(nav_ba1_us[-1]),
        "ba3_registered_final_nav": float(nav_ba3_us[0, -1]),
        "max_abs_nav_diff": us_ba1_vs_ba3_max_diff,
        "parity_pass_1e11": us_ba1_vs_ba3_max_diff < 1e-11,
    }

    # 3D. BA3 full CLI on the SAME shared synthetic coin panel (~500-900 cells)
    ba1_coin_pan = ba1_panel.prepare_panel(ba1_cfg)
    coin_npz = ba3_in / "sa3_smoke_coin.npz"
    coin_npz_sha = _ba1_panel_to_ba3_npz(ba1_coin_pan, coin_npz)
    ba3_cfg = dict(
        market="coin",
        train_npz=str(coin_npz),
        train_end=ba1_coin_pan.dates[-1].date().isoformat(),
        train_npz_sha256=coin_npz_sha,
        delist_haircut=0.30,
        min_qvol_usd=0.0,
        axes=dict(entry=[40, 50, 60], exit=[20, 30, 40], tp=[0, 0.05], sl=[0, 0.02, 0.05]),
        coarse_stride=2,
        families=["momentum", "reversal"],
        folds=2,
        block_size=64,
        prior_trials=0,
        exhaustive=True,
    )
    ba3_cfg_path = ba3_in / "sa3_smoke_ba3_coin.json"
    ba3_cfg_path.write_text(json.dumps(ba3_cfg))
    out_ba3 = work_dir / "ba3_sa3_smoke"
    t0 = time.perf_counter()
    subprocess.run(
        [sys.executable, "-B", str(HERE / "ba3_run.py"), "--config", str(ba3_cfg_path), "--out", str(out_ba3)],
        check=True, capture_output=True, text=True,
    )
    t_ba3 = time.perf_counter() - t0
    ba3_manifest = json.loads((out_ba3 / "ba3_run.json").read_text())
    ba3_cell_parts = sorted(out_ba3.glob("ba3_cells_*.parquet"))
    ba3_terr_parts = sorted(out_ba3.glob("ba3_terrain_*.parquet"))
    ba3_tbl = pa.concat_tables([pq.read_table(p) for p in ba3_cell_parts])
    row_ids = ba3_tbl["row_id"].to_pylist()
    # Verify restart on same --out fails closed (no auto-resume)
    p_ba3_rerun = subprocess.run(
        [sys.executable, "-B", str(HERE / "ba3_run.py"), "--config", str(ba3_cfg_path), "--out", str(out_ba3)],
        capture_output=True, text=True,
    )
    ba3_cell_bytes = sum(p.stat().st_size for p in ba3_cell_parts)
    ba3_terr_bytes = sum(p.stat().st_size for p in ba3_terr_parts)
    ba3_terr_rows = sum(pq.ParquetFile(p).metadata.num_rows for p in ba3_terr_parts)
    smoke["ba3_shared_coin_cli"] = {
        "cells_counted_in_denominator": ba3_manifest["cells_counted_in_denominator"],
        "exhaustive_cells": ba3_manifest["exhaustive_cells"],
        "parquet_total_rows": ba3_tbl.num_rows,
        "denominator_matches_parquet": ba3_tbl.num_rows == ba3_manifest["cells_counted_in_denominator"],
        "unique_row_ids": len(set(row_ids)),
        "all_row_ids_unique": len(set(row_ids)) == ba3_tbl.num_rows,
        "elapsed_s": round(t_ba3, 3),
        "cell_part_count": len(ba3_cell_parts),
        "cell_bytes": ba3_cell_bytes,
        "bytes_per_cell_parquet": round(ba3_cell_bytes / max(1, ba3_tbl.num_rows), 2),
        "terrain_rows": ba3_terr_rows,
        "terrain_bytes": ba3_terr_bytes,
        "rerun_same_out_rejected": p_ba3_rerun.returncode != 0,
    }
    return smoke


# ===========================================================================
# PART 4: Memory & Disk Extrapolation at 10,000,000 (1천만) Leaves
# ===========================================================================
def extrapolate_10m(work_dir: Path, smoke: dict) -> dict:
    # Measure BA3 PartWriter 1 full Row Group (65,536 rows) size & peak RAM empirically!
    pan_bench = ba3_run.synthetic("coin", days=1095, n=54)
    sc_bench = ba3_run.score_for(pan_bench, "momentum")
    # Measure 1000 cells of BA3 on 1095d x 54sym (realistic coin TRAIN size)
    bench_dir = work_dir / "sa3_bench_ba3_1k"
    bench_dir.mkdir(parents=True, exist_ok=True)
    tracemalloc.start()
    t0 = time.perf_counter()
    with ba3_run.PartWriter(bench_dir, "ba3_cells", ba3_run.ROW) as pw:
        b_info = ba3_run.benchmark(pan_bench, pw, 128)
    t_ba3_1k = time.perf_counter() - t0
    _, peak_ba3_1k = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    b_parts = list(bench_dir.glob("ba3_cells_*.parquet"))
    b_bytes = sum(p.stat().st_size for p in b_parts)
    b_rows = sum(pq.ParquetFile(p).metadata.num_rows for p in b_parts)
    ba3_bpr_1095d = b_bytes / max(1, b_rows)

    # Measure BA3 PartWriter RAM & realistic non-repeating Zstd size for 1 full 65,536-row Row Group
    sample_rows_1k = pq.read_table(b_parts[0]).to_pylist()
    rng_ext = np.random.default_rng(909)
    rg64k_dir = work_dir / "sa3_bench_rg64k"
    rg64k_dir.mkdir(parents=True, exist_ok=True)
    # Build 65,536 realistic unique rows (unique IDs + perturbed metrics so Zstd doesn't deduplicate)
    tracemalloc.start()
    with ba3_run.PartWriter(rg64k_dir, "rg", ba3_run.ROW, group_rows=65536, part_groups=16) as pw:
        for blk in range(512):  # 512 x 128 = 65,536 rows
            chunk_rows = []
            for j in range(128):
                idx = blk * 128 + j
                base = dict(sample_rows_1k[idx % len(sample_rows_1k)])
                base["cell_id"] = f"{idx:016x}"
                base["pair_key"] = f"{(idx // 2):016x}"
                base["row_id"] = f"{idx:032x}"
                m = dict(base["metrics"])
                m["net_return"] = float(rng_ext.normal(0.05, 0.35))
                m["sharpe"] = float(rng_ext.normal(0.2, 0.9))
                m["mdd"] = float(rng_ext.uniform(0.05, 0.65))
                m["gross_trade_profit"] = float(rng_ext.uniform(0.0, 2.0))
                m["gross_trade_loss"] = float(rng_ext.uniform(0.0, 2.0))
                base["metrics"] = m
                base["max_year_log_share"] = float(rng_ext.uniform(0.2, 1.0))
                if idx % 1000 == 0:
                    base["daily_returns"] = rng_ext.normal(0.0, 0.02, 1095).astype(np.float32).tolist()
                else:
                    base["daily_returns"] = None
                chunk_rows.append(base)
            pw.write_table(pa.Table.from_pylist(chunk_rows, schema=ba3_run.ROW))
    _, peak_rg64k = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rg64k_parts = list(rg64k_dir.glob("rg_*.parquet"))
    rg64k_bytes = sum(p.stat().st_size for p in rg64k_parts)
    rg64k_rows = sum(pq.ParquetFile(p).metadata.num_rows for p in rg64k_parts)
    ba3_bpr_64k_rg = rg64k_bytes / max(1, rg64k_rows)

    # Measure BA1 realistic non-repeating 49,152-row chunk (8,192 param groups x 6 cells)
    ba1_sample_p = work_dir / "ba1_sa3_single" / "ba1_part_00000000.parquet"
    ba1_sample_rows = [r for r in pq.read_table(ba1_sample_p).to_pylist() if r["status"] == "ok"]
    template_m = json.loads(ba1_sample_rows[0]["evidence"])
    rep_rows = []
    for k in range(49152):
        m = dict(template_m)
        m["net"] = round(float(rng_ext.normal(0.05, 0.35)), 6)
        m["excess"] = round(float(rng_ext.normal(0.0, 0.25)), 6)
        m["sharpe"] = round(float(rng_ext.normal(0.2, 0.9)), 6)
        m["mdd"] = round(float(rng_ext.uniform(0.05, 0.65)), 6)
        m["null_net_exceed"] = int(rng_ext.integers(0, 1001))
        m["null_sharpe_exceed"] = int(rng_ext.integers(0, 1001))
        m["null_exceed"] = max(m["null_net_exceed"], m["null_sharpe_exceed"])
        rep_rows.append(dict(id=f"{k:016x}", status="ok", error=None, metrics=m))
    ba1_chunk_path = work_dir / "ba1_sa3_bench_49k.parquet"
    tracemalloc.start()
    ba1_batch.write_chunk(ba1_chunk_path, rep_rows, "bench49k")
    _, peak_ba1_write49k = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    ba1_49k_bytes = ba1_chunk_path.stat().st_size
    ba1_bpr_49k = ba1_49k_bytes / 49152.0

    # Measure BA1 single-cell wall time on realistic 1095d x 54sym coin panel (2 cells)
    p_1095 = require_within_trading_data(
        require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")) / "cache/ba1_inputs/sa3_work_20261207/sa3_1095d_54s.parquet"
    )
    meta_1095 = _write_coin_parquet(p_1095, n_days=1095, n_surv=45, n_delist=9, seed=777, include_spot=False)
    cfg_1095 = dict(
        market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05, min_qvol_usd=1_000_000.0, delist_haircut=0.30,
        scenarios=[{"cost": 1, "delay": 0}],
        families={"ba2_coin_funding_carry": {"lb": [7], "k": [5], "rebal_step": [2], "weighting": ["equal"]}},
        panel=dict(path=str(p_1095), sha256=meta_1095["sha256"], universe="um",
                   delisted={s: f"external/crypto/binance_delisted/SA3_{s}" for s in meta_1095["delisted"]}),
    )
    ev_1095 = ba1_panel.build_evaluator(cfg_1095)
    t0_b1 = time.perf_counter()
    for _, cell_1095 in ba1_batch.iter_cells(cfg_1095):
        ev_1095(cell_1095)
    t_ba1_2cells_1095d = time.perf_counter() - t0_b1
    ba1_sec_per_cell_1095d = t_ba1_2cells_1095d / 2.0

    # Extrapolation for N = 10,000,000 leaves
    N = 10_000_000
    # BA1 layout: 8,192 param groups x 6 cells (2 modes x 3 scenarios) = 49,152 cells/part
    ba1_parts_10m = math.ceil(N / 49152)
    ba1_disk_10m_gb = (N * ba1_bpr_49k) / (1024 ** 3)
    # BA3 layout: 65,536 rows/RG x 16 RGs/part = 1,048,576 rows/part
    ba3_parts_10m = math.ceil(N / (65536 * 16))
    ba3_disk_10m_gb = (N * ba3_bpr_64k_rg) / (1024 ** 3)
    # BA3 Surface RAM:
    #  - TREE1 multi-family max single family: BA2C02 has 40,500 rule coords -> 40,500 * 33 B = 1.34 MB!
    #  - Worst-case single monolithic 10M-coord fine grid: 10,000,000 * 33 B (Surface) + 10M * 1 B (fine_rules covered) + coarse(10M/16 * 33B) = 360.6 MB!
    ba3_surface_tree1_mb = (40500 * 33) / (1024 ** 2)
    ba3_surface_mono10m_mb = (N * 34 + (N / 16) * 33) / (1024 ** 2)

    rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    return {
        "measured_ba3_1095d_54sym_1000cells": {
            "rows": b_rows,
            "elapsed_s": round(t_ba3_1k, 3),
            "cells_per_sec": round(b_rows / max(1e-6, t_ba3_1k), 2),
            "parquet_bytes": b_bytes,
            "bytes_per_row_1k_rg": round(ba3_bpr_1095d, 2),
            "peak_py_ram_mb": round(peak_ba3_1k / (1024 ** 2), 2),
        },
        "measured_ba3_64k_row_group": {
            "rows": rg64k_rows,
            "parquet_bytes": rg64k_bytes,
            "bytes_per_row_64k_rg": round(ba3_bpr_64k_rg, 2),
            "peak_py_ram_mb": round(peak_rg64k / (1024 ** 2), 2),
        },
        "measured_ba1_49k_chunk": {
            "rows": 49152,
            "parquet_bytes": ba1_49k_bytes,
            "bytes_per_row_49k_chunk": round(ba1_bpr_49k, 2),
            "peak_py_ram_mb": round(peak_ba1_write49k / (1024 ** 2), 2),
        },
        "measured_ba1_1095d_54sym_2cells": {
            "elapsed_s": round(t_ba1_2cells_1095d, 3),
            "sec_per_cell": round(ba1_sec_per_cell_1095d, 3),
            "est_cpu_hours_10M_cells_with_1000_nulls": round((N * ba1_sec_per_cell_1095d) / 3600.0, 1),
        },
        "extrapolation_10M_leaves": {
            "ba1_parts_count": ba1_parts_10m,
            "ba1_lock_files": 64,
            "ba1_total_disk_gb": round(ba1_disk_10m_gb, 3),
            "ba1_est_peak_ram_mb_per_worker": round(max(180.0, peak_ba1_write49k / (1024 ** 2) + 120.0), 1),
            "ba3_cell_parts_count": ba3_parts_10m,
            "ba3_row_groups_count": math.ceil(N / 65536),
            "ba3_total_disk_gb_64k_rg": round(ba3_disk_10m_gb, 3),
            "ba3_total_disk_gb_upper_1k_rg": round((N * ba3_bpr_1095d) / (1024 ** 3), 3),
            "ba3_surface_ram_tree1_max_family_mb": round(ba3_surface_tree1_mb, 2),
            "ba3_surface_ram_monolithic_10m_coords_mb": round(ba3_surface_mono10m_mb, 1),
            "ba3_est_peak_ram_mb_tree1": round(peak_rg64k / (1024 ** 2) + ba3_surface_tree1_mb + 180.0, 1),
            "ba3_est_peak_ram_mb_monolithic_10m": round(peak_rg64k / (1024 ** 2) + ba3_surface_mono10m_mb + 200.0, 1),
            "ba3_est_wall_hours_single_proc_1095d_54sym": round((N / max(1e-6, b_rows / t_ba3_1k)) / 3600.0, 2),
        },
        "process_max_rss_mb": round(rss_mb, 1),
    }


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    work_dir = require_within_trading_data(root / "cache/sa3_work_20261207")
    ba1_in = require_within_trading_data(root / "cache/ba1_inputs/sa3_work_20261207")
    ba3_in = require_within_trading_data(root / "cache/ba3_inputs/sa3_work_20261207")
    for d in (work_dir, ba1_in, ba3_in):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    try:
        t_start = time.perf_counter()
        sa1_reverify = verify_sa1_fixes(work_dir, ba1_in, ba3_in)
        regressions = hunt_regressions(work_dir, ba1_in, ba3_in)
        smoke = run_integration_smoke(work_dir, ba1_in, ba3_in)
        extrap = extrapolate_10m(work_dir, smoke)
        out_payload = {
            "lane": "SA3",
            "scope_label": "SYNTHETIC_VERIFICATION_ONLY",
            "real_market_data_bytes_read": 0,
            "holdout_or_sealed_bytes_read": 0,
            "cells_counted_in_denominator": 0,
            "spend_usd": 0,
            "elapsed_s": round(time.perf_counter() - t_start, 3),
            "sa1_reverification": sa1_reverify,
            "regressions_found": regressions,
            "integration_smoke": smoke,
            "extrapolation_10m": extrap,
        }
        out_json = require_within_trading_data(root / "cache/sa3_verify_20261207.json")
        out_json.write_text(json.dumps(out_payload, indent=2, ensure_ascii=False) + "\n")
        raw = out_json.read_bytes()
        print(json.dumps({
            "json_path": str(out_json),
            "json_bytes": len(raw),
            "json_sha256": sha256(raw).hexdigest(),
            "elapsed_s": out_payload["elapsed_s"],
            "sa1_statuses": {k: v["status"] for k, v in sa1_reverify.items()},
            "confirmed_regressions": {k: v["confirmed_bug"] for k, v in regressions.items()},
        }, indent=2, ensure_ascii=False))
    finally:
        for d in (work_dir, ba1_in, ba3_in):
            if d.exists():
                shutil.rmtree(d)


if __name__ == "__main__":
    main()
