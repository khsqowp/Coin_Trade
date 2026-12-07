"""SA10 read-only final freeze audit of FX7 fixes (ba1_*~ba4_*).

Purely synthetic. Zero real market data, zero holdout/sealed access, zero AWS/network calls.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from datetime import date
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(HERE), str(AWS_SPRINT), str(ORDERBLOCK)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ba1_batch
import ba1_panel
import ba2_adapters
import ba2_eval
import ba2_loaders
import ba2_registry
import ba2_smoke_run
import ba3_analysis
import ba3_engine
import ba3_run
import ba4_registry
import ba4_signals
from ba4_test import synthetic_us
from research_paths import require_trading_data_dir, require_within_trading_data
from sa3_verify import _write_coin_parquet
from sa7_audit import TracedReader
from sa8_audit import _make_coin_panel_with_late_listing_and_gap


def _make_consistent_coin_panel(n_days: int = 420, dummy_inactive: bool = False):
    """Late-listing + 3-day internal gap + delistings with consistent mark_opens/mark_closes."""
    p = _make_coin_panel_with_late_listing_and_gap(n_days, dummy_inactive=dummy_inactive)
    if not dummy_inactive:
        p.mark_opens[:] = pd.DataFrame(p.opens).ffill().bfill().to_numpy(dtype=float)
        p.mark_closes[:] = pd.DataFrame(p.closes).ffill().bfill().to_numpy(dtype=float)
    p.eligible[:] = ba2_loaders.compute_pit_liquidity_mask(
        p.qvol_eff, p.closes[:-1], p.tradable[:-1],
        min_qvol_usd=p.min_qvol_usd, delist_day=p.delist_day,
    )
    return p


def _write_json(path: Path, payload: object) -> Path:
    path = require_within_trading_data(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _price_span_in_zip(raw: bytes, path: Path, member: str = "closes.npy") -> tuple[int, int]:
    with ZipFile(path) as zf:
        info = zf.getinfo(member)
    lengths = struct.unpack_from("<HH", raw, info.header_offset + 26)
    start = info.header_offset + 30 + sum(lengths)
    return start, start + info.compress_size


def _trace_ba2_npz(npz_path: Path, meta_path: Path, price_span: tuple[int, int] | None = None) -> dict:
    raw = npz_path.read_bytes()
    p_start, p_stop = price_span if price_span is not None else _price_span_in_zip(raw, npz_path, "closes.npy")
    real_open = Path.open
    readers: list[TracedReader] = []

    def track(candidate, *args, **kwargs):
        if Path(candidate).resolve() != npz_path.resolve():
            return real_open(candidate, *args, **kwargs)
        r = TracedReader(real_open(candidate, "rb", buffering=0))
        readers.append(r)
        return r

    with patch.object(Path, "open", track), patch.object(np, "load", wraps=np.load) as loads:
        try:
            ba2_loaders.verify_and_capture_npz(
                npz_path=npz_path,
                meta_path=meta_path,
                expected_size=len(raw),
                expected_sha=sha256(raw).hexdigest(),
            )
            rejected = False
            exc_type = None
            msg = "ACCEPTED"
        except Exception as exc:
            rejected = True
            exc_type = type(exc).__name__
            msg = str(exc)

    ranges = readers[0].intervals if readers else []
    price_bytes = sum(max(0, min(hi, p_stop) - max(lo, p_start)) for lo, hi in ranges)
    return {
        "rejected": rejected,
        "exc_type": exc_type,
        "message": msg,
        "numpy_load_calls": loads.call_count,
        "file_size": len(raw),
        "bytes_returned": sum(hi - lo for lo, hi in ranges),
        "price_bytes_returned": price_bytes,
    }


def _trace_ba3_npz(npz_path: Path, market: str, train_end: str, cal_sha: str, price_span: tuple[int, int] | None = None) -> dict:
    raw = npz_path.read_bytes()
    p_start, p_stop = price_span if price_span is not None else _price_span_in_zip(raw, npz_path, "closes.npy")
    real_open = Path.open
    readers: list[TracedReader] = []

    def track(candidate, *args, **kwargs):
        if Path(candidate).resolve() != npz_path.resolve():
            return real_open(candidate, *args, **kwargs)
        r = TracedReader(real_open(candidate, "rb", buffering=0))
        readers.append(r)
        return r

    with patch.object(Path, "open", track):
        try:
            ba3_run.load_panel(
                npz_path, market, 0.0, 0.0, train_end,
                sha256(raw).hexdigest(), cal_sha,
            )
            rejected = False
            exc_type = None
            msg = "ACCEPTED"
        except Exception as exc:
            rejected = True
            exc_type = type(exc).__name__
            msg = str(exc)

    ranges = readers[0].intervals if readers else []
    price_bytes = sum(max(0, min(hi, p_stop) - max(lo, p_start)) for lo, hi in ranges)
    return {
        "rejected": rejected,
        "exc_type": exc_type,
        "message": msg,
        "file_size": len(raw),
        "bytes_returned": sum(hi - lo for lo, hi in ranges),
        "price_bytes_returned": price_bytes,
    }


def audit_zip_preread(work: Path) -> dict:
    """SA7 #1 re-verification + adversarial forged-EOCD / ZIP64 pre-read probes."""
    out = {}
    end = ba2_loaders.COIN_TRAIN_CUTOFF_MS
    sealed = ba2_loaders.SEALED_START_MS

    # Standard + ZIP comment holdout & sealed (BA2)
    for label, last_ms, add_comment in (
        ("ba2_holdout_clean", end + 1, False),
        ("ba2_sealed_clean", sealed, False),
        ("ba2_holdout_comment", end + 1, True),
        ("ba2_sealed_comment", sealed, True),
    ):
        p = work / f"sa10_{label}.npz"
        m = work / f"sa10_{label}.json"
        np.savez(p, closes=np.ones((3, 16000)), index_ms=np.array([end - 86400000, end, last_ms], dtype=np.int64))
        if add_comment:
            with ZipFile(p, "a") as zf:
                zf.comment = b"sa10 synthetic ZIP comment"
        m.write_bytes(json.dumps({"last_open_ms": end}).encode() + b"\r\n")
        out[label] = _trace_ba2_npz(p, m)

    # Adversarial Probe A1a: Trailing forged 22-byte EOCD inside ZIP comment pointing offset into closes.npy!
    p_forged = work / "sa10_forged_eocd.npz"
    m_forged = work / "sa10_forged_eocd.json"
    np.savez(p_forged, closes=np.ones((3, 16000)), index_ms=np.array([end - 86400000, end, sealed], dtype=np.int64))
    raw_base = p_forged.read_bytes()
    p_start, p_stop = _price_span_in_zip(raw_base, p_forged, "closes.npy")
    fake_eocd = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 2, 2, 16384, p_start, 0)
    with ZipFile(p_forged, "a") as zf:
        zf.comment = b"PAD" + fake_eocd
    m_forged.write_bytes(json.dumps({"last_open_ms": end}).encode() + b"\n")
    out["adv_forged_eocd_into_prices"] = _trace_ba2_npz(p_forged, m_forged, (p_start, p_stop))

    # Adversarial Probe A1b: ZIP64 sentinel (size=0xffffffff, offset=p_start) in EOCD
    p_z64 = work / "sa10_zip64_sentinel.npz"
    m_z64 = work / "sa10_zip64_sentinel.json"
    np.savez(p_z64, closes=np.ones((3, 16000)), index_ms=np.array([end - 86400000, end, sealed], dtype=np.int64))
    raw_z64 = p_z64.read_bytes()
    p_start2, p_stop2 = _price_span_in_zip(raw_z64, p_z64, "closes.npy")
    z64_eocd = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 2, 2, 0xFFFFFFFF, p_start2, 0)
    with ZipFile(p_z64, "a") as zf:
        zf.comment = b"Z64" + z64_eocd
    m_z64.write_bytes(json.dumps({"last_open_ms": end}).encode() + b"\n")
    out["adv_zip64_sentinel_into_prices"] = _trace_ba2_npz(p_z64, m_z64, (p_start2, p_stop2))

    # BA3 load_panel trace (in cache/ba3_inputs/sa10_zip_probe/)
    ba3_dir = require_within_trading_data(Path("cache/ba3_inputs/sa10_zip_probe"))
    ba3_dir.mkdir(parents=True, exist_ok=True)
    for label, last_day, add_comment, forged in (
        ("ba3_holdout_clean", "2023-11-07", False, False),
        ("ba3_sealed_comment", "2026-06-01", True, False),
        ("ba3_forged_eocd", "2026-06-01", False, True),
    ):
        p = ba3_dir / f"{label}.npz"
        dates = np.array(["2023-11-05", "2023-11-06", last_day], dtype="datetime64[D]")
        np.savez(
            p,
            dates=dates,
            symbols=np.array(["BTCUSDT", "ETHUSDT"]),
            opens=np.ones((3, 2)),
            closes=np.ones((3, 16000)),
            settlements=np.zeros((3, 3, 2)),
            tradable=np.ones((3, 2), dtype=bool),
            eligible=np.ones((3, 2), dtype=bool),
            retire=np.zeros((3, 2), dtype=bool),
            survivors=np.ones(2, dtype=bool),
        )
        ps_span = _price_span_in_zip(p.read_bytes(), p, "closes.npy")
        if add_comment:
            with ZipFile(p, "a") as zf:
                zf.comment = b"sa10 ba3 zip comment"
        if forged:
            fe = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 2, 2, 16384, ps_span[0], 0)
            with ZipFile(p, "a") as zf:
                zf.comment = b"PAD" + fe
        cal_sha = ba3_run.calendar_digest(np.array(["2023-11-05", "2023-11-06"], dtype="datetime64[D]"))
        out[label] = _trace_ba3_npz(p, "coin", "2023-11-06", cal_sha, ps_span)

    return out


def audit_null_p_and_unique_shifts() -> dict:
    """SA7 #2 (null p-value floor) + SA7 #3 (unique shifts) + adversarial Holm probes."""
    floor = 1.0 / 1001.0
    base_row = dict(
        market="coin", status="OK", universe_mode="with_delisted", counts_in_denominator=True,
        metrics=dict(sharpe=3.0, n_obs=1000, skew=0.0, ex_kurt=0.0, max_year_log_share=0.45),
        benchmarks=dict(beats_static_benchmark=True),
        oos_checks=dict(time_oos_pass=True, symbol_oos_pass=True, concentration_pass=True),
        stress_retention=dict(stress_pass=True),
        null_stats=dict(
            null_skipped=False, n_shifts=1000, n_unique_sampled_shifts=1000,
            n_unique_possible_shifts=1200, null_resolution_warning=False,
            min_achievable_p=floor, emp_p_sharpe=floor, emp_p_net=floor,
        ),
    )
    tamper_cases = [
        ("emp_p_net_zero", {"emp_p_net": 0.0}),
        ("emp_p_sharpe_zero", {"emp_p_sharpe": 0.0}),
        ("emp_p_net_below_floor", {"emp_p_net": 1.0 / 1002.0}),
        ("emp_p_sharpe_nan", {"emp_p_sharpe": float("nan")}),
        ("emp_p_net_inf", {"emp_p_net": float("inf")}),
        ("emp_p_sharpe_gt_1", {"emp_p_sharpe": 1.01}),
        ("emp_p_net_bool", {"emp_p_net": True}),
        ("min_achievable_p_forged", {"min_achievable_p": floor / 2.0}),
        ("sampled_gt_possible", {"n_unique_sampled_shifts": 1201, "n_shifts": 1201}),
        ("draws_ne_sampled", {"n_unique_sampled_shifts": 999}),
        ("skipped_mismatch", {"null_skipped": True}),
    ]
    p_floor_results = {}
    for name, patch_dict in tamper_cases:
        row = deepcopy(base_row)
        row["null_stats"].update(patch_dict)
        try:
            ba2_smoke_run.apply_batch_post_processing([row])
            p_floor_results[name] = {"rejected": False}
        except Exception as exc:
            p_floor_results[name] = {"rejected": True, "exc_type": type(exc).__name__, "msg": str(exc)}

    # Adversarial Holm probes in ba2_smoke_run.apply_batch_post_processing:
    # A2a: survivor_only cells with p=1/1001 relaxing Holm rank for with_delisted p=0.0032 at N=18
    rows_a2a = []
    for _ in range(3):
        r = deepcopy(base_row)
        r["universe_mode"] = "survivor_only"
        rows_a2a.append(r)
    target = deepcopy(base_row)
    target["null_stats"]["emp_p_net"] = 0.0032
    target["null_stats"]["emp_p_sharpe"] = 0.0032
    rows_a2a.append(target)
    for _ in range(14):
        r = deepcopy(base_row)
        r["null_stats"]["emp_p_net"] = 0.5
        r["null_stats"]["emp_p_sharpe"] = 0.5
        rows_a2a.append(r)
    ba2_smoke_run.apply_batch_post_processing(rows_a2a)
    a2a_target_pp = rows_a2a[3]["post_processing"]

    # A2b: short-panel cell (n_shifts=50, null_resolution_warning=True, p=1/51=0.0196) relaxing Holm for full cell (p=0.04, N=2)
    short_row = deepcopy(base_row)
    short_row["null_stats"].update(
        n_shifts=50, n_unique_sampled_shifts=50, n_unique_possible_shifts=50,
        null_resolution_warning=True, min_achievable_p=1.0 / 51.0,
        emp_p_net=1.0 / 51.0, emp_p_sharpe=1.0 / 51.0,
    )
    full_row = deepcopy(base_row)
    full_row["null_stats"]["emp_p_net"] = 0.04
    full_row["null_stats"]["emp_p_sharpe"] = 0.04
    rows_a2b = [short_row, full_row]
    ba2_smoke_run.apply_batch_post_processing(rows_a2b)
    a2b_full_pp = rows_a2b[1]["post_processing"]

    # A2c: counts_in_denominator=False row in results list
    rows_a2c = [deepcopy(base_row), deepcopy(base_row)]
    rows_a2c[1]["counts_in_denominator"] = False
    try:
        ba2_smoke_run.apply_batch_post_processing(rows_a2c)
        a2c_res = {
            "raised": False,
            "row0_holm": rows_a2c[0]["post_processing"]["holm_p_net"],
            "row1_holm": rows_a2c[1]["post_processing"]["holm_p_net"],
        }
    except Exception as exc:
        a2c_res = {"raised": True, "exc_type": type(exc).__name__, "msg": str(exc)}

    # SA7 #3: Unique shifts without replacement across ALL 4 engines
    unique_checks = {}
    # 1) BA1 null_scores: long (1100d -> span > 1000) vs short (200d -> span < 1000)
    src_long = ba2_loaders.make_synthetic_coin_panel(n_days=1100, n_survivors=5, n_delisted=1, seed=101)
    # Shift dates back to stay <= 2023-11-06
    d_long = pd.date_range(end="2023-11-06", periods=len(src_long.dates), freq="D", tz="UTC")
    src_long = replace(src_long, dates=d_long, index_ms=d_long.as_unit("ms").asi8.copy())
    ba1_long = ba1_panel.from_ba2_coin_panel(src_long)
    eng_long = ba1_panel.Execution(ba1_long, "crypto", 0.0006, 1, ba1_long.symbols)
    days_long = np.arange(30, len(ba1_long.dates) - 1, 5)
    w_long = np.zeros((len(days_long), len(ba1_long.symbols)))
    w_long[:, 0] = 0.5
    w_long[:, 1] = -0.5
    nav_long = eng_long.run(days_long, w_long)
    bm_long = eng_long.benchmark(int(days_long[0]) + 1)
    vals_long, uniq_long = ba1_panel.null_scores(
        eng_long, days_long, w_long, float(nav_long[-1] - 1.0), bm_long, 42, draws=1000, ann=365,
        with_unique_count=True,
    )

    src_short = ba2_loaders.make_synthetic_coin_panel(n_days=200, n_survivors=5, n_delisted=1, seed=102)
    ba1_short = ba1_panel.from_ba2_coin_panel(src_short)
    eng_short = ba1_panel.Execution(ba1_short, "crypto", 0.0006, 1, ba1_short.symbols)
    days_short = np.arange(30, len(ba1_short.dates) - 1, 5)
    w_short = np.zeros((len(days_short), len(ba1_short.symbols)))
    w_short[:, 0] = 0.5
    w_short[:, 1] = -0.5
    nav_short = eng_short.run(days_short, w_short)
    bm_short = eng_short.benchmark(int(days_short[0]) + 1)
    vals_short, uniq_short = ba1_panel.null_scores(
        eng_short, days_short, w_short, float(nav_short[-1] - 1.0), bm_short, 42, draws=1000, ann=365,
        with_unique_count=True,
    )
    unique_checks["ba1_long"] = {"draws": len(vals_long), "unique": uniq_long, "warning": uniq_long < 1000}
    unique_checks["ba1_short"] = {
        "draws": len(vals_short), "unique": uniq_short, "warning": uniq_short < 1000,
        "circular_p_forced_1": ba1_batch.circular_p({"null_resolution_warning": True, "null_exceed": 0}, 1000),
    }

    # 2) BA2 circular_shift_null_coin (long & short) + failed shift check
    ns_ba2_long = ba2_eval.circular_shift_null_coin(src_long, days_long, w_long, n_shifts=1000, seed=42)
    ns_ba2_short = ba2_eval.circular_shift_null_coin(src_short, days_short, w_short, n_shifts=1000, seed=42)
    unique_checks["ba2_coin_long"] = {
        "n_shifts": ns_ba2_long["n_shifts"],
        "unique_sampled": ns_ba2_long["n_unique_sampled_shifts"],
        "warning": ns_ba2_long["null_resolution_warning"],
        "min_p": ns_ba2_long["min_achievable_p"],
    }
    unique_checks["ba2_coin_short"] = {
        "n_shifts": ns_ba2_short["n_shifts"],
        "unique_sampled": ns_ba2_short["n_unique_sampled_shifts"],
        "warning": ns_ba2_short["null_resolution_warning"],
        "min_p": ns_ba2_short["min_achievable_p"],
    }

    # 3) BA3 threshold circular_null (long 1100d vs short 200d)
    p3_long = ba3_run.synthetic("coin", days=1100, n=4)
    sc3_long = np.linspace(0, 100, len(p3_long.dates))[:, None] * np.ones((1, 4))
    rule = np.array([50.0, 20.0, 0.0, 0.0])
    obs3_nav, obs3_ep = ba3_engine.thresholds(p3_long, sc3_long, rule[None], 0.0006, 1)
    obs3_m = ba3_analysis.scalar_metrics(obs3_nav, obs3_ep, 365)
    cn3_long = ba3_analysis.circular_null(p3_long, sc3_long, rule, 0.0006, 1, obs3_m, 365, 42)
    p3_short = ba3_run.synthetic("coin", days=200, n=4)
    sc3_short = np.linspace(0, 100, len(p3_short.dates))[:, None] * np.ones((1, 4))
    obs3s_nav, obs3s_ep = ba3_engine.thresholds(p3_short, sc3_short, rule[None], 0.0006, 1)
    obs3s_m = ba3_analysis.scalar_metrics(obs3s_nav, obs3s_ep, 365)
    cn3_short = ba3_analysis.circular_null(p3_short, sc3_short, rule, 0.0006, 1, obs3s_m, 365, 42)
    unique_checks["ba3_threshold_long"] = {
        "unique_shifts": cn3_long["unique_shifts"], "warning": cn3_long["null_resolution_warning"],
    }
    unique_checks["ba3_threshold_short"] = {
        "unique_shifts": cn3_short["unique_shifts"], "warning": cn3_short["null_resolution_warning"],
    }

    # 4) BA3 registered_null (long 1100d vs short 200d)
    p3_reg_l = ba3_run.synthetic("coin", days=1100, n=4)
    d3l = np.arange(40, 1098, 21)
    t3l = np.full_like(p3_reg_l.opens, np.nan)
    t3l[d3l] = 0.25
    rn3_long = ba3_run.registered_null(p3_reg_l, t3l, d3l, 0.0006, 1, dict(net_return=0.1, sharpe=1.0), 365, 12345)
    d3s = np.arange(40, 198, 21)
    t3s = np.full_like(p3_short.opens, np.nan)
    t3s[d3s] = 0.25
    rn3_short = ba3_run.registered_null(p3_short, t3s, d3s, 0.0006, 1, dict(net_return=0.1, sharpe=1.0), 365, 12345)
    unique_checks["ba3_registered_long"] = {
        "unique_offsets": rn3_long["unique_offsets"], "warning": rn3_long["null_resolution_warning"],
    }
    unique_checks["ba3_registered_short"] = {
        "unique_offsets": rn3_short["unique_offsets"], "warning": rn3_short["null_resolution_warning"],
    }

    return {
        "p_floor_tamper_cases": p_floor_results,
        "p_floor_all_rejected": all(v["rejected"] for v in p_floor_results.values()),
        "adv_holm_survivor_only_relaxes_with_delisted": {
            "target_holm_p_net": a2a_target_pp["holm_p_net"],
            "target_holm_p_sharpe": a2a_target_pp["holm_p_sharpe"],
            "target_null_pass": a2a_target_pp["null_pass"],
            "target_passes_adjusted_gate": a2a_target_pp["passes_adjusted_gate"],
            "expected_without_survivor_relaxation": 18 * 0.0032,
        },
        "adv_holm_short_panel_relaxes_full_cell": {
            "full_holm_p_net": a2b_full_pp["holm_p_net"],
            "full_null_pass": a2b_full_pp["null_pass"],
            "full_passes_adjusted_gate": a2b_full_pp["passes_adjusted_gate"],
            "expected_without_short_panel_relaxation": 2 * 0.04,
        },
        "adv_counts_in_denominator_false": a2c_res,
        "unique_shifts": unique_checks,
    }


def audit_ba4_masking_and_cli(work: Path) -> dict:
    """SA8 #1 (BA4 tradable masking + dummy 1.0) & SA8 #2 (BA4 CLI, batch_identity, btc_rotation, MINORs)."""
    clean = _make_coin_panel_with_late_listing_and_gap(420, dummy_inactive=False)
    dummy1 = _make_coin_panel_with_late_listing_and_gap(420, dummy_inactive=True)
    # Also create extreme adversarial dummy values on tradable==False rows
    extreme = deepcopy(clean)
    inactive = ~extreme.tradable[:-1]
    extreme.opens[:-1][inactive] = 1e9
    extreme.closes[:-1][inactive] = 1e-6
    extreme.highs[inactive] = 1e9
    extreme.lows[inactive] = 1e-6
    extreme.qvol_eff[inactive] = 1e12
    extreme.funding[inactive] = 0.5
    extreme.spot_closes[inactive] = 1e9

    coin_plugins = [p for p in ba4_registry.NEW_PLUGINS if p.market == "coin"]
    us_plugins = [p for p in ba4_registry.NEW_PLUGINS if p.market == "us_etf"]

    dummy1_diffs = {}
    extreme_diffs = {}
    ba1_vs_ba2_weight_diffs = {}
    ba1_vs_ba2_nav_diffs = {}
    ba2_adapter_direct_nav_diff = None

    # 300d consistent panel for BA1 vs BA2 NAV parity (late listing + 3-day gap + delist)
    src300 = _make_consistent_coin_panel(300, dummy_inactive=False)
    ba1_p300 = ba1_panel.from_ba2_coin_panel(src300)
    src300_pit = deepcopy(src300)
    eng300 = ba1_panel.Execution(ba1_p300, "crypto", 0.0006, 1, ba1_p300.symbols)

    for spec in coin_plugins:
        days = np.arange(spec.warmup, clean.n_complete, spec.step_fn(spec.default_params))
        wc = spec.weights_fn(clean, days, spec.default_params)
        wd = spec.weights_fn(dummy1, days, spec.default_params)
        we = spec.weights_fn(extreme, days, spec.default_params)
        dummy1_diffs[spec.name] = float(np.max(np.abs(wc - wd)))
        extreme_diffs[spec.name] = float(np.max(np.abs(wc - we)))

        # BA1 vs BA2 parity on 300d panel (skip year_high if warmup >= 300)
        if spec.warmup < src300_pit.n_complete:
            d300, w_ba1 = ba1_panel.registered_targets(
                ba1_p300, spec, spec.default_params, src300_pit.min_qvol_usd, src300_pit.symbols
            )
            w_ba2 = spec.weights_fn(src300_pit, d300, spec.default_params)
            ba1_vs_ba2_weight_diffs[spec.name] = float(np.max(np.abs(w_ba1 - w_ba2)))
            nav1 = eng300.run(d300, w_ba1)
            nav2 = ba2_eval.simulate_coin_weights(src300_pit, d300, w_ba2)["nav"]
            ba1_vs_ba2_nav_diffs[spec.name] = {
                "final_diff": float(abs(nav1[-1] - nav2[-1])),
                "max_daily_diff": float(np.max(np.abs(nav1 - nav2))),
            }

    # Check direct ba2_adapters.ba2_coin_panel_to_ba1_panel vs ba1_panel.from_ba2_coin_panel
    spec_vb = ba4_registry.get_plugin("ba4_coin_vol_breakout")
    direct_p = ba2_adapters.ba2_coin_panel_to_ba1_panel(src300)
    eng_direct = ba1_panel.Execution(direct_p, "crypto", 0.0006, 1, direct_p.symbols)
    d_vb, w_vb = ba1_panel.registered_targets(
        ba1_p300, spec_vb, dict(lb=21, k=2, rebal_step=5), src300_pit.min_qvol_usd, src300_pit.symbols
    )
    nav_direct = eng_direct.run(d_vb, w_vb)
    nav_from = eng300.run(d_vb, w_vb)
    nav_ba2_vb = ba2_eval.simulate_coin_weights(src300_pit, d_vb, w_vb)["nav"]
    ba2_adapter_direct_nav_diff = {
        "from_ba2_vs_ba2_final_diff": float(abs(nav_from[-1] - nav_ba2_vb[-1])),
        "direct_adapter_vs_ba2_final_diff": float(abs(nav_direct[-1] - nav_ba2_vb[-1])),
        "direct_adapter_final_net": float(nav_direct[-1] - 1.0),
        "ba2_final_net": float(nav_ba2_vb[-1] - 1.0),
    }

    # Check BA1 Parquet round-trip with late-listed coin (active=0 on days 0..49)
    pq_dir = require_within_trading_data(Path("cache/ba1_inputs/sa10_late_pq"))
    pq_dir.mkdir(parents=True, exist_ok=True)
    pq_path = pq_dir / "sa10_late.parquet"
    meta_pq = _write_coin_parquet(pq_path, n_days=220, last_day=date(2023, 6, 30))
    # Mutate one survivor coin to be late-listed (active=0 for first 50 days) with dummy 1.0 vs 9999.0
    tbl = pq.read_table(pq_path).to_pandas()
    first_50 = sorted(tbl["date"].unique())[:50]
    late_sym = "S01USDT"
    mask_late = (tbl["symbol"] == late_sym) & (tbl["date"].isin(first_50))
    tbl1 = tbl.copy()
    tbl1.loc[mask_late, "active"] = 0.0
    tbl1.loc[mask_late, ["open", "close", "high", "low", "spot_close"]] = 1.0
    tbl2 = tbl.copy()
    tbl2.loc[mask_late, "active"] = 0.0
    tbl2.loc[mask_late, ["open", "close", "high", "low", "spot_close"]] = 9999.0
    p_late1 = pq_dir / "sa10_late_1.parquet"
    p_late2 = pq_dir / "sa10_late_9999.parquet"
    pq.write_table(pa.Table.from_pandas(tbl1, preserve_index=False), p_late1)
    pq.write_table(pa.Table.from_pandas(tbl2, preserve_index=False), p_late2)
    def _cfg(p):
        return {
            "market": "crypto", "train_end": "2023-06-30",
            "universe_modes": ["with_delisted"],
            "panel": {
                "path": str(p.relative_to(require_trading_data_dir(os.environ["TRADING_DATA_DIR"]))),
                "sha256": sha256(p.read_bytes()).hexdigest(),
                "universe": "um",
                "delisted": {s: f"external/crypto/binance_delisted/syn/{s}" for s in meta_pq["delisted"]},
            },
        }
    bp1 = ba1_panel.prepare_panel(_cfg(p_late1))
    bp2 = ba1_panel.prepare_panel(_cfg(p_late2))
    parquet_late_diffs = {}
    for spec in coin_plugins:
        if spec.warmup >= len(bp1.dates) - 1:
            continue
        _, w1 = ba1_panel.registered_targets(bp1, spec, spec.default_params, 1_000_000.0, bp1.symbols)
        _, w2 = ba1_panel.registered_targets(bp2, spec, spec.default_params, 1_000_000.0, bp2.symbols)
        parquet_late_diffs[spec.name] = float(np.max(np.abs(w1 - w2)))

    # Check BA4 btc_rotation symbol_excess in BA1 & symbol_half_split_coin in BA2
    ev_cfg = _cfg(p_late1)
    ev_cfg.update(
        universe_modes=["survivor_only", "with_delisted"],
        survivorship_gap=0.05,
        min_qvol_usd=1_000_000.0,
        checkpoint_groups=1,
        scenarios=[{"cost": 1, "delay": 0}],
        families={"ba4_coin_btc_rotation": {"lb": [21], "k": [2], "rebal_step": [5]}},
    )
    ev = ba1_panel.build_evaluator(ev_cfg)
    btc_plugin = ba4_registry.get_plugin("ba4_coin_btc_rotation")
    btc_cell = [c for _, c in next(ba1_batch.chunks(ev_cfg))[1] if c["mode"] == "with_delisted"][0]
    sym_res, both_active = ev.__self__.symbol_excess(bp1, btc_cell, btc_plugin)
    ba2_btc_split = ba2_eval.symbol_half_split_coin(src300_pit, btc_plugin, dict(lb=21, k=2, rebal_step=5))

    # Check SA8 MINORs:
    # 1) Ineligible IEF across all 14 US plugins
    us_src = synthetic_us(300)
    ief_idx = us_src.symbols.index("IEF")
    elig_no_ief = np.ones(us_src.adj_closes.shape, dtype=bool)
    elig_no_ief[:, ief_idx] = False
    us_no_ief = replace(us_src, eligible=elig_no_ief)
    ief_max_alloc = {}
    for spec in us_plugins:
        days = np.arange(spec.warmup, us_no_ief.n_complete)
        w = spec.weights_fn(us_no_ief, days, spec.default_params)
        ief_max_alloc[spec.name] = float(np.max(np.abs(w[:, ief_idx])))

    # 2) Warmup check across all 36 BA4 plugins (at max lb window!)
    coin_450 = ba2_loaders.make_synthetic_coin_panel(n_days=450, n_survivors=10, n_delisted=2, seed=77)
    d450 = pd.date_range(end="2023-11-06", periods=len(coin_450.dates), freq="D", tz="UTC")
    coin_450 = replace(coin_450, dates=d450, index_ms=d450.as_unit("ms").asi8.copy())
    us_450 = synthetic_us(450)
    warmup_audit = {}
    for spec in ba4_registry.NEW_PLUGINS:
        panel = coin_450 if spec.market == "coin" else us_450
        max_params = {k: max(v) for k, v in spec.axes.items()}
        max_params["rebal_step"] = 1
        days = np.arange(spec.warmup, panel.n_complete)
        w = spec.weights_fn(panel, days, max_params)
        if spec.market == "us_etf":
            # Risk weight (non-IEF) or total weight
            ief_i = panel.symbols.index("IEF")
            active_days = np.flatnonzero(np.abs(w[:, [i for i in range(w.shape[1]) if i != ief_i]]).sum(axis=1) > 0)
        else:
            active_days = np.flatnonzero(np.abs(w).sum(axis=1) > 0)
        first_nonzero_day = int(days[active_days[0]]) if len(active_days) else None
        warmup_audit[spec.name] = {
            "declared_warmup": spec.warmup,
            "first_nonzero_day_at_max_lb": first_nonzero_day,
            "lag_after_warmup": None if first_nonzero_day is None else first_nonzero_day - spec.warmup,
        }

    # 3) Fresh subprocess CLI discovery check (without install_for_batch!)
    cli_probe = subprocess.run(
        [
            sys.executable, "-B", "-c",
            "import sys; sys.path.insert(0, 'scratchpad/strategy_bt/harness'); "
            "sys.path.insert(0, 'scratchpad/strategy_bt/aws_sprint'); "
            "import ba2_registry, ba1_panel; "
            "p = ba2_registry.get_plugin('ba4_coin_vol_breakout'); "
            "p2 = ba2_registry.get_plugin('ba4_us_etf_dual_momentum'); "
            "in_list = any(x.name.startswith('ba4_') for x in ba2_registry.list_plugins()); "
            "print(p.name, p2.name, in_list)",
        ],
        capture_output=True, text=True, check=True,
    )

    return {
        "dummy1_max_diff_all_22": max(dummy1_diffs.values()),
        "extreme_max_diff_all_22": max(extreme_diffs.values()),
        "ba1_vs_ba2_weight_max_diff": max(ba1_vs_ba2_weight_diffs.values()),
        "ba1_vs_ba2_nav_diffs": ba1_vs_ba2_nav_diffs,
        "ba2_adapter_direct_vs_from_ba2": ba2_adapter_direct_nav_diff,
        "parquet_late_listing_max_diff": max(parquet_late_diffs.values()),
        "btc_rotation_ba1_symbol_split": {"excess": sym_res, "both_active": both_active},
        "btc_rotation_ba2_symbol_split": {
            "symbol_split_valid": ba2_btc_split["symbol_split_valid"],
            "half_a_net": ba2_btc_split["symbol_half_a_net"],
            "half_b_net": ba2_btc_split["symbol_half_b_net"],
        },
        "ineligible_ief_max_alloc_all_14": max(ief_max_alloc.values()),
        "warmup_audit_lag_gt_0": {k: v for k, v in warmup_audit.items() if v["lag_after_warmup"] not in (0, None)},
        "cli_fresh_subprocess_discovery": cli_probe.stdout.strip(),
    }


def audit_658_implanted_signal() -> dict:
    """Independently verify 658-cell 0/658 is statistical necessity by implanting a genuine synthetic signal."""
    # Step 1: Build a 1,150-day synthetic coin panel (2020-09-01..2023-10-25, <= 2023-11-06) with a genuine causal edge
    # for ba2_coin_funding_carry (fades trailing funding -> low funding outperforms high funding next day).
    rng = np.random.default_rng(20261207)
    n_days = 1150
    n_surv = 10
    n_del = 2
    n_tot = n_surv + n_del
    dates = pd.date_range("2020-09-01", periods=n_days + 1, freq="D", tz="UTC")
    assert dates[-1] <= pd.Timestamp("2023-11-06", tz="UTC")
    symbols = tuple(["BTCUSDT"] + [f"SURV{i:02d}USDT" for i in range(1, n_surv)] + [f"DEL{i:02d}USDT" for i in range(n_del)])

    # Generate i.i.d. daily funding rates per coin (zero autocorrelation -> any circular shift >= 1d destroys edge)
    funding = rng.normal(0.0, 0.0006, size=(n_days, n_tot))

    # Plant genuine causal edge: next day's open-to-open return negatively correlates with trailing 3d funding!
    # Plus moderate market drift so static EW doesn't dominate & no single year exceeds 70%.
    trail_f = pd.DataFrame(funding).rolling(3, min_periods=1).mean().to_numpy()
    z_f = (trail_f - trail_f.mean(axis=1, keepdims=True)) / np.maximum(trail_f.std(axis=1, keepdims=True), 1e-8)

    opens = np.full((n_days + 1, n_tot), 100.0, dtype=float)
    closes = np.full((n_days + 1, n_tot), 100.0, dtype=float)
    for t in range(1, n_days + 1):
        # Strictly causal: return from open[t-1] to open[t] depends ONLY on z_f[t-2] (signal on t-2, fill open t-1, realized by open t)
        sig = -z_f[t - 2] if t >= 2 else np.zeros(n_tot)
        # Market noise + planted causal alpha (+0.0055/day per sigma)
        r_oo = rng.normal(0.0001, 0.015, size=n_tot) + 0.0055 * np.clip(sig, -2.0, 2.0)
        opens[t] = opens[t - 1] * np.exp(r_oo)
        closes[t - 1] = opens[t - 1] * np.exp(0.6 * r_oo + rng.normal(0.0, 0.004, size=n_tot))
    closes[-1] = opens[-1]

    highs = np.maximum(opens[:-1], closes[:-1]) * 1.01
    lows = np.minimum(opens[:-1], closes[:-1]) * 0.99
    qvol_eff = np.full((n_days, n_tot), 15_000_000.0, dtype=float)
    volume = qvol_eff / closes[:-1]
    settlements = np.zeros((n_days + 1, 3, n_tot), dtype=float)
    settlements[:-1, :, :] = (funding / 3.0)[:, None, :] * closes[:-1, None, :]
    spot_closes = closes[:-1] * 0.999
    tradable = np.ones((n_days + 1, n_tot), dtype=bool)
    tradable[-1, :] = False

    delist_day: list[int | None] = [None] * n_tot
    is_delisted = [False] * n_tot
    for j, dd in enumerate((450, 820)):
        col = n_surv + j
        delist_day[col] = dd
        is_delisted[col] = True
        opens[dd, col] *= 0.7
        closes[dd, col] = opens[dd, col] * 0.7
        tradable[dd + 1 :, col] = False
        opens[dd + 1 :, col] = np.nan
        closes[dd + 1 :, col] = np.nan
        highs[dd + 1 :, col] = np.nan
        lows[dd + 1 :, col] = np.nan
        qvol_eff[dd + 1 :, col] = np.nan
        volume[dd + 1 :, col] = np.nan
        funding[dd + 1 :, col] = 0.0
        settlements[dd + 1 :, :, col] = 0.0
        spot_closes[dd + 1 :, col] = np.nan

    mark_opens = pd.DataFrame(opens).ffill().to_numpy(dtype=float)
    mark_closes = pd.DataFrame(closes).ffill().to_numpy(dtype=float)
    eligible = ba2_loaders.compute_pit_liquidity_mask(
        qvol_eff, closes[:-1], tradable[:-1],
        min_qvol_usd=1_000_000.0, window=21, min_obs_7d=6, delist_day=delist_day,
    )
    panel = ba2_loaders.CoinUniversePanel(
        mode="with_delisted", symbols=symbols, index_ms=dates.as_unit("ms").asi8.copy(), dates=dates,
        opens=opens, highs=highs, lows=lows, closes=closes, volume=volume, qvol_eff=qvol_eff,
        settlements=settlements, funding=funding, tradable=tradable,
        mark_opens=mark_opens, mark_closes=mark_closes,
        delist_day=tuple(delist_day), is_delisted_symbol=tuple(is_delisted),
        spot_closes=spot_closes, eligible=eligible, btc_idx=0, min_qvol_usd=1_000_000.0,
        provenance={"synthetic": True, "planted_signal": "funding_carry"},
    )

    cell = ba2_registry.make_cell_spec(
        market="coin", plugin="ba2_coin_funding_carry", universe_mode="with_delisted",
        params={"lb": 3, "k": 3, "rebal_step": 1, "weighting": "equal"},
        cost_mult=1.0, lag=1, min_qvol_usd=1_000_000.0, delist_haircut=0.0,
    )
    bundle = ba2_eval.evaluate_cell_with_stress(cell, panel, n_null_shifts=1000, seed=20261207, run_oos_checks=True)
    planted = bundle["base_record"]

    # Create neutral noise filler cells (valid null_stats with p=0.50)
    noise_template = deepcopy(planted)
    noise_template["null_stats"].update(emp_p_net=0.5, emp_p_sharpe=0.5)
    noise_template["metrics"]["sharpe"] = 0.0
    noise_template["benchmarks"]["beats_static_benchmark"] = False

    regimes = {}
    for m_total in (1, 10, 50, 51, 196, 462, 658):
        batch = [deepcopy(planted)] + [deepcopy(noise_template) for _ in range(m_total - 1)]
        n_den = ba2_smoke_run.apply_batch_post_processing(batch)
        pp = batch[0]["post_processing"]
        regimes[f"M={m_total}_B=1000"] = {
            "denominator_n": n_den,
            "emp_p_net": batch[0]["null_stats"]["emp_p_net"],
            "emp_p_sharpe": batch[0]["null_stats"]["emp_p_sharpe"],
            "holm_p_net": pp["holm_p_net"],
            "holm_p_sharpe": pp["holm_p_sharpe"],
            "dsr": pp["dsr"],
            "null_pass": pp["null_pass"],
            "passes_adjusted_gate": pp["passes_adjusted_gate"],
        }

    # Verify M=658 PASSES when B=13,200 (13,200 > 13,159 theoretical minimum!)
    planted_high_b = deepcopy(planted)
    b_high = 13200
    f_high = 1.0 / (b_high + 1)
    planted_high_b["null_stats"].update(
        n_shifts=b_high, n_unique_sampled_shifts=b_high, n_unique_possible_shifts=b_high + 100,
        null_resolution_warning=False, min_achievable_p=f_high,
        emp_p_net=f_high, emp_p_sharpe=f_high,
    )
    batch_high = [planted_high_b] + [deepcopy(noise_template) for _ in range(657)]
    ba2_smoke_run.apply_batch_post_processing(batch_high)
    pp_high = batch_high[0]["post_processing"]
    regimes["M=658_B=13200"] = {
        "denominator_n": 658,
        "emp_p_net": f_high,
        "holm_p_net": pp_high["holm_p_net"],
        "holm_p_sharpe": pp_high["holm_p_sharpe"],
        "dsr": pp_high["dsr"],
        "null_pass": pp_high["null_pass"],
        "passes_adjusted_gate": pp_high["passes_adjusted_gate"],
    }

    return {
        "planted_cell_metrics": {
            "status": planted["status"],
            "net_return": planted["metrics"]["net_return"],
            "sharpe": planted["metrics"]["sharpe"],
            "max_year_log_share": planted["metrics"]["max_year_log_share"],
            "beats_static_benchmark": planted["benchmarks"]["beats_static_benchmark"],
            "time_oos_pass": planted["oos_checks"]["time_oos_pass"],
            "symbol_oos_pass": planted["oos_checks"]["symbol_oos_pass"],
            "concentration_pass": planted["oos_checks"]["concentration_pass"],
            "stress_pass": planted["stress_retention"]["stress_pass"],
            "emp_p_net": planted["null_stats"]["emp_p_net"],
            "emp_p_sharpe": planted["null_stats"]["emp_p_sharpe"],
            "n_unique_sampled_shifts": planted["null_stats"]["n_unique_sampled_shifts"],
        },
        "regimes": regimes,
        "mathematical_proof": {
            "total_ba2_grid_cells": 658,
            "b_shifts": 1000,
            "min_emp_p": 1.0 / 1001.0,
            "min_holm_p_at_658": 658.0 / 1001.0,
            "max_m_passable_at_b1000_alpha005": 50,
            "min_b_required_for_m658_alpha005": math.ceil(658.0 / 0.05) - 1,
        },
    }


def audit_15_boundary_tampers(work: Path) -> dict:
    """15 distinct holdout/sealed/path/schema boundary tampering variants."""
    end_ms = ba2_loaders.COIN_TRAIN_CUTOFF_MS
    sealed_ms = ba2_loaders.SEALED_START_MS
    results = {}

    def _expect_fail(fn):
        try:
            fn()
            return {"blocked": False, "exc_type": None, "msg": "ACCEPTED"}
        except Exception as exc:
            return {"blocked": True, "exc_type": type(exc).__name__, "msg": str(exc)[:180]}

    # T01: Coin NPZ +1ms holdout
    p1, m1 = work / "t01.npz", work / "t01.json"
    np.savez(p1, closes=np.ones((3, 4)), index_ms=np.array([end_ms - 86400000, end_ms, end_ms + 1], dtype=np.int64))
    m1.write_text(json.dumps({"last_open_ms": end_ms}))
    results["T01_coin_npz_plus_1ms"] = _expect_fail(lambda: ba2_loaders.verify_and_capture_npz(npz_path=p1, meta_path=m1))

    # T02: Coin NPZ sealed 2026-06-01
    p2, m2 = work / "t02.npz", work / "t02.json"
    np.savez(p2, closes=np.ones((3, 4)), index_ms=np.array([end_ms - 86400000, end_ms, sealed_ms], dtype=np.int64))
    m2.write_text(json.dumps({"last_open_ms": end_ms}))
    results["T02_coin_npz_sealed"] = _expect_fail(lambda: ba2_loaders.verify_and_capture_npz(npz_path=p2, meta_path=m2))

    # T03: Coin NPZ ZIP comment + holdout
    p3, m3 = work / "t03.npz", work / "t03.json"
    np.savez(p3, closes=np.ones((3, 4)), index_ms=np.array([end_ms - 86400000, end_ms, end_ms + 1], dtype=np.int64))
    with ZipFile(p3, "a") as zf:
        zf.comment = b"comment"
    m3.write_text(json.dumps({"last_open_ms": end_ms}))
    results["T03_coin_npz_zip_comment"] = _expect_fail(lambda: ba2_loaders.verify_and_capture_npz(npz_path=p3, meta_path=m3))

    # T04: Coin NPZ forged EOCD pointing into closes.npy (check BOTH blocked AND price_bytes==0)
    p4, m4 = work / "t04.npz", work / "t04.json"
    np.savez(p4, closes=np.ones((3, 16000)), index_ms=np.array([end_ms - 86400000, end_ms, sealed_ms], dtype=np.int64))
    span4 = _price_span_in_zip(p4.read_bytes(), p4, "closes.npy")
    with ZipFile(p4, "a") as zf:
        zf.comment = b"PAD" + struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 2, 2, 16384, span4[0], 0)
    m4.write_text(json.dumps({"last_open_ms": end_ms}))
    tr4 = _trace_ba2_npz(p4, m4, span4)
    results["T04_coin_npz_forged_eocd"] = {
        "blocked": tr4["rejected"], "exc_type": tr4["exc_type"],
        "price_bytes_returned": tr4["price_bytes_returned"], "msg": tr4["message"][:180],
    }

    # T05: Coin NPZ ZIP64 sentinel (size=0xffffffff, offset=ps)
    p5, m5 = work / "t05.npz", work / "t05.json"
    np.savez(p5, closes=np.ones((3, 16000)), index_ms=np.array([end_ms - 86400000, end_ms, sealed_ms], dtype=np.int64))
    span5 = _price_span_in_zip(p5.read_bytes(), p5, "closes.npy")
    with ZipFile(p5, "a") as zf:
        zf.comment = b"Z64" + struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 2, 2, 0xFFFFFFFF, span5[0], 0)
    m5.write_text(json.dumps({"last_open_ms": end_ms}))
    tr5 = _trace_ba2_npz(p5, m5, span5)
    results["T05_coin_npz_zip64_sentinel"] = {
        "blocked": tr5["rejected"], "exc_type": tr5["exc_type"],
        "price_bytes_returned": tr5["price_bytes_returned"], "msg": tr5["message"][:180],
    }

    # T06: Coin NPZ duplicate index_ms.npy member
    p6, m6 = work / "t06.npz", work / "t06.json"
    np.savez(p6, closes=np.ones((2, 2)), index_ms=np.array([end_ms - 86400000, end_ms], dtype=np.int64))
    with ZipFile(p6, "a") as zf:
        import io
        buf = io.BytesIO()
        np.save(buf, np.array([end_ms - 86400000, end_ms + 86400000], dtype=np.int64))
        zf.writestr("index_ms.npy", buf.getvalue())
    m6.write_text(json.dumps({"last_open_ms": end_ms}))
    results["T06_coin_npz_duplicate_member"] = _expect_fail(lambda: ba2_loaders.verify_and_capture_npz(npz_path=p6, meta_path=m6))

    # T07: NaT and non-monotonic dates
    results["T07_nat_and_nonmono_dates"] = _expect_fail(
        lambda: ba2_loaders.assert_train_dates_coin(pd.DatetimeIndex(["2023-11-05", pd.NaT], tz="UTC"))
    )

    # T08: Meta holdout / archive_month_max / weakened cutoff_ms
    p8, m8 = work / "t08.npz", work / "t08.json"
    np.savez(p8, closes=np.ones((2, 2)), index_ms=np.array([end_ms - 86400000, end_ms], dtype=np.int64))
    m8.write_text(json.dumps({"last_open_ms": end_ms, "archive_month_max": "2023-12"}))
    r8a = _expect_fail(lambda: ba2_loaders.verify_and_capture_npz(npz_path=p8, meta_path=m8))
    m8b = work / "t08b.json"
    m8b.write_text(json.dumps({"last_open_ms": end_ms}))
    r8b = _expect_fail(lambda: ba2_loaders.verify_and_capture_npz(npz_path=p8, meta_path=m8b, cutoff_ms=end_ms + 1))
    results["T08_meta_holdout_and_weakened_cutoff"] = {
        "blocked": r8a["blocked"] and r8b["blocked"], "meta_msg": r8a["msg"], "cutoff_msg": r8b["msg"],
    }

    # T09: US cutoff +1d & sealed 2026-06-01
    r9a = _expect_fail(lambda: ba2_loaders.assert_train_dates_us(pd.DatetimeIndex(["2018-10-26", "2018-10-27"], tz="UTC")))
    r9b = _expect_fail(lambda: ba3_engine.validate_dates(["2018-10-25", "2018-10-26", "2026-06-01"], "us_etf"))
    results["T09_us_holdout_and_sealed"] = {
        "blocked": r9a["blocked"] and r9b["blocked"], "us_msg": r9a["msg"], "sealed_msg": r9b["msg"],
    }

    # T10: KR cutoff +1d & BA3 asymmetric cost block
    r10a = _expect_fail(lambda: ba2_loaders.assert_train_dates_kr(pd.DatetimeIndex(["2018-10-26", "2018-10-27"], tz="UTC")))
    r10b = _expect_fail(lambda: ba3_run.load_panel(
        require_within_trading_data(Path("cache/ba3_inputs/nonexistent_kr.npz")),
        "kr", 0.0, 0.0, "2018-10-26", "0" * 64, "0" * 64,
    ))
    results["T10_kr_holdout_and_ba3_block"] = {
        "blocked": r10a["blocked"] and r10b["blocked"], "kr_msg": r10a["msg"], "ba3_msg": r10b["msg"],
    }

    # T11: BA1 Parquet holdout in row-group 2 & sealed cutoff with leading whitespace
    ba1_in = require_within_trading_data(Path("cache/ba1_inputs/sa10_tamper"))
    ba1_in.mkdir(parents=True, exist_ok=True)
    pq11 = ba1_in / "t11_holdout.parquet"
    df_rg1 = pd.DataFrame({"date": [date(2023, 11, 5)], "symbol": ["BTCUSDT"], **{k: [1.0] for k in ba1_panel.BAR_FIELDS}})
    df_rg2 = pd.DataFrame({"date": [date(2023, 11, 7)], "symbol": ["BTCUSDT"], **{k: [1.0] for k in ba1_panel.BAR_FIELDS}})
    schema11 = pa.schema([("date", pa.date32()), ("symbol", pa.string()), *((k, pa.float64()) for k in ba1_panel.BAR_FIELDS)])
    with pq.ParquetWriter(pq11, schema11) as w:
        w.write_table(pa.Table.from_pandas(df_rg1, schema=schema11, preserve_index=False))
        w.write_table(pa.Table.from_pandas(df_rg2, schema=schema11, preserve_index=False))
    entry11 = {"path": str(pq11.relative_to(require_trading_data_dir(os.environ["TRADING_DATA_DIR"]))), "sha256": sha256(pq11.read_bytes()).hexdigest()}
    r11a = _expect_fail(lambda: ba1_panel.parquet_train(entry11, "2023-11-06"))
    r11b = _expect_fail(lambda: ba1_panel.parquet_train(entry11, " 2026-06-01"))
    results["T11_ba1_parquet_rg2_holdout_and_sealed_ws"] = {
        "blocked": r11a["blocked"] and r11b["blocked"], "rg2_msg": r11a["msg"], "ws_msg": r11b["msg"],
    }

    # T12: BA1 Parquet missing statistics & wrong date dtype (string instead of date32)
    pq12a = ba1_in / "t12_nostats.parquet"
    pq.write_table(pa.Table.from_pandas(df_rg1, schema=schema11, preserve_index=False), pq12a, write_statistics=False)
    e12a = {"path": str(pq12a.relative_to(require_trading_data_dir(os.environ["TRADING_DATA_DIR"]))), "sha256": sha256(pq12a.read_bytes()).hexdigest()}
    pq12b = ba1_in / "t12_strdate.parquet"
    df_str = df_rg1.copy()
    df_str["date"] = ["2023-11-05"]
    pq.write_table(pa.Table.from_pandas(df_str, preserve_index=False), pq12b)
    e12b = {"path": str(pq12b.relative_to(require_trading_data_dir(os.environ["TRADING_DATA_DIR"]))), "sha256": sha256(pq12b.read_bytes()).hexdigest()}
    r12a = _expect_fail(lambda: ba1_panel.parquet_train(e12a, "2023-11-06"))
    r12b = _expect_fail(lambda: ba1_panel.parquet_train(e12b, "2023-11-06"))
    results["T12_ba1_parquet_nostats_and_strdate"] = {
        "blocked": r12a["blocked"] and r12b["blocked"], "nostats_msg": r12a["msg"], "str_msg": r12b["msg"],
    }

    # T13: BA3 NPZ holdout date + calendar_sha256 mismatch
    ba3_in = require_within_trading_data(Path("cache/ba3_inputs/sa10_tamper"))
    ba3_in.mkdir(parents=True, exist_ok=True)
    p13 = ba3_in / "t13.npz"
    d13 = np.array(["2023-11-05", "2023-11-06", "2023-11-07"], dtype="datetime64[D]")
    np.savez(p13, dates=d13, symbols=np.array(["BTCUSDT"]), opens=np.ones((3, 1)), closes=np.ones((3, 1)),
             settlements=np.zeros((3, 3, 1)), tradable=np.ones((3, 1), dtype=bool),
             eligible=np.ones((3, 1), dtype=bool), retire=np.zeros((3, 1), dtype=bool), survivors=np.ones(1, dtype=bool))
    sha13 = sha256(p13.read_bytes()).hexdigest()
    cal13 = ba3_run.calendar_digest(np.array(["2023-11-05", "2023-11-06"], dtype="datetime64[D]"))
    results["T13_ba3_npz_holdout"] = _expect_fail(
        lambda: ba3_run.load_panel(p13, "coin", 0.0, 0.0, "2023-11-06", sha13, cal13)
    )

    # T14: BA3 forged approval file (missing calendar_sha256 / mismatched snapshot_sha256)
    appr_dir = require_within_trading_data(Path("cache/ba3_approvals"))
    appr_dir.mkdir(parents=True, exist_ok=True)
    appr14 = appr_dir / "sa10_forged_approval.json"
    appr14.write_text(json.dumps({
        "market": "coin", "snapshot": str(p13.relative_to(require_trading_data_dir(os.environ["TRADING_DATA_DIR"]))),
        "snapshot_sha256": "0" * 64, "train_end": "2023-11-06", "calendar_sha256": cal13,
    }))
    results["T14_ba3_forged_approval"] = _expect_fail(
        lambda: ba3_run.approved_calendar({
            "market": "coin", "train_npz": str(p13), "train_npz_sha256": sha13,
            "train_end": "2023-11-06", "train_approval": str(appr14),
        })
    )

    # T15: Path escape outside TRADING_DATA_DIR & directory confinement bypass
    r15a = _expect_fail(lambda: require_within_trading_data(Path("/tmp/escape.json")))
    r15b = _expect_fail(lambda: ba1_panel.parquet_train({"path": "cache/sa10_escape.parquet", "sha256": "0" * 64}, "2023-11-06"))
    r15c = _expect_fail(lambda: ba3_run.load_panel(
        require_within_trading_data(Path("cache/sa10_escape.npz")),
        "coin", 0.0, 0.0, "2023-11-06", "0" * 64, "0" * 64,
    ))
    results["T15_path_escape_and_confinement"] = {
        "blocked": r15a["blocked"] and r15b["blocked"] and r15c["blocked"],
        "outside_msg": r15a["msg"], "ba1_dir_msg": r15b["msg"], "ba3_dir_msg": r15c["msg"],
    }

    return {
        "total": len(results),
        "blocked_count": sum(1 for v in results.values() if v["blocked"]),
        "cases": results,
    }


def audit_new_regressions(work: Path) -> dict:
    """Hunt for new regressions introduced by FX7 across BA1-BA4."""
    findings = {}

    # R01: BA3 Panel.slice preserves unsliced signal_fields? (Use consistent mark_opens/mark_closes panel)
    src = _make_consistent_coin_panel(420)
    arr = ba3_run.coin_snapshot_arrays(src)
    arr["symbols"] = tuple(arr["symbols"])
    sig_fields = {k: getattr(src, k) for k in ba3_run.COIN_SIGNAL_FIELDS}
    p3 = ba3_engine.Panel("coin", min_qvol_usd=src.min_qvol_usd, signal_fields=sig_fields, **arr).validate()
    sliced = p3.slice(10, 100, np.arange(4))
    findings["R01_ba3_panel_slice_signal_fields"] = {
        "original_shape": list(p3.opens.shape),
        "sliced_opens_shape": list(sliced.opens.shape),
        "sliced_signal_field_shape": list(sliced.signal_fields["highs"].shape) if sliced.signal_fields else None,
        "stale_unsliced_signal_fields": (
            sliced.signal_fields is not None
            and sliced.signal_fields["highs"].shape != (len(sliced.dates) - 1, len(sliced.symbols))
        ),
    }

    # R02: BA3 coin_snapshot_arrays omits COIN_SIGNAL_FIELDS (caller must know to add them)
    findings["R02_coin_snapshot_arrays_missing_signal_fields"] = {
        "keys": sorted(arr.keys()),
        "missing_coin_signal_fields": sorted(set(ba3_run.COIN_SIGNAL_FIELDS) - set(arr.keys())),
    }

    # R03: BA3 registered_grid across ALL 11 BA4 long-only coin plugins + NAV parity vs BA2
    ba3_coin_lo = {}
    for spec in ba4_registry.NEW_PLUGINS:
        if spec.market != "coin" or not spec.long_only:
            continue
        if spec.warmup >= src.n_complete:
            continue
        rows = list(ba3_run.registered_grid(p3, {spec.name: {k: [v] for k, v in spec.default_params.items()}}))
        base_row = rows[0]
        # Compare BA3 NAV vs BA2 NAV on base scenario
        cell = ba2_registry.make_cell_spec(
            market="coin", plugin=spec.name, universe_mode="with_delisted",
            params=spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=src.min_qvol_usd,
        )
        ba2_rec = ba2_eval.evaluate_cell(cell, src, n_null_shifts=0, run_oos_checks=False)
        diag = json.loads(base_row["registered_diagnostics_json"]) if base_row.get("registered_diagnostics_json") else None
        ba3_coin_lo[spec.name] = {
            "statuses": [r["status"] for r in rows],
            "ba3_net": base_row["metrics"]["net_return"],
            "ba2_net": ba2_rec["metrics"]["net_return"],
            "net_diff": abs(float(base_row["metrics"]["net_return"]) - float(ba2_rec["metrics"]["net_return"])),
            "ba3_gates": diag["gates"] if diag else None,
        }
    findings["R03_ba3_all_11_ba4_coin_lo_parity"] = ba3_coin_lo

    # R04: BA3 registered_grid across ALL 14 BA4 US ETF + 4 BA2 US ETF plugins + NAV parity vs BA2
    us_src = synthetic_us(300)
    us_arr = ba3_run.us_snapshot_arrays(us_src)
    us_arr["symbols"] = tuple(us_arr["symbols"])
    p3_us = ba3_engine.Panel("us_etf", **us_arr).validate()
    ba3_us_all = {}
    for spec in (*ba2_registry.list_plugins("us_etf"), *(p for p in ba4_registry.NEW_PLUGINS if p.market == "us_etf")):
        rows = list(ba3_run.registered_grid(p3_us, {spec.name: {k: [v] for k, v in spec.default_params.items()}}))
        base_row = rows[0]
        cell = ba2_registry.make_cell_spec(
            market="us_etf", plugin=spec.name, universe_mode="survivor_only",
            params=spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=0.0,
        )
        ba2_rec = ba2_eval.evaluate_cell(cell, us_src, n_null_shifts=0, run_oos_checks=False)
        ba3_us_all[spec.name] = {
            "statuses": [r["status"] for r in rows],
            "net_diff": abs(float(base_row["metrics"]["net_return"]) - float(ba2_rec["metrics"]["net_return"])),
        }
    findings["R04_ba3_all_18_us_parity"] = {
        "count": len(ba3_us_all),
        "all_ok": all(all(s == "OK" for s in v["statuses"]) for v in ba3_us_all.values()),
        "max_net_diff": max(v["net_diff"] for v in ba3_us_all.values()),
    }

    # R05: BA3 load_panel with malformed COIN_SIGNAL_FIELDS (bad shape & object dtype)
    ba3_in = require_within_trading_data(Path("cache/ba3_inputs/sa10_tamper"))
    ba3_in.mkdir(parents=True, exist_ok=True)
    p_bad_shape = ba3_in / "r05_bad_shape.npz"
    d_ok = np.array(["2023-11-04", "2023-11-05", "2023-11-06"], dtype="datetime64[D]")
    np.savez(
        p_bad_shape, dates=d_ok, symbols=np.array(["BTCUSDT", "ETHUSDT"]),
        opens=np.ones((3, 2)), closes=np.ones((3, 2)), settlements=np.zeros((3, 3, 2)),
        tradable=np.ones((3, 2), dtype=bool), eligible=np.ones((3, 2), dtype=bool),
        retire=np.zeros((3, 2), dtype=bool), survivors=np.ones(2, dtype=bool),
        highs=np.ones((3, 2)),  # WRONG: should be (len(dates)-1, len(symbols)) = (2, 2)
    )
    try:
        ba3_run.load_panel(p_bad_shape, "coin", 0.0, 0.0, "2023-11-06",
                           sha256(p_bad_shape.read_bytes()).hexdigest(), ba3_run.calendar_digest(d_ok))
        r05_shape = {"blocked": False}
    except Exception as exc:
        r05_shape = {"blocked": True, "exc_type": type(exc).__name__, "msg": str(exc)}
    findings["R05_ba3_bad_signal_field_shape"] = r05_shape

    # R06: BA1 aggregate survivor_only Holm rank relaxation probe
    # Check whether survivor_only rows enter BA1's Holm histogram alongside with_delisted rows
    # (Inspected directly via ba1_batch.aggregate behavior on synthetic checkpoints)
    ba1_holm_dir = work / "ba1_sa10_holm_probe"
    ba1_holm_dir.mkdir(exist_ok=True)
    cfg_h = {
        "market": "crypto", "train_end": "2023-06-30", "min_qvol_usd": 1_000_000,
        "universe_modes": ["survivor_only", "with_delisted"], "survivorship_gap": 0.05,
        "checkpoint_groups": 1, "null_draws": 1000,
        "families": {"ba4_coin_vol_breakout": {"lb": [10, 21, 42], "k": [2], "rebal_step": [5]}},
        "scenarios": [{"cost": 1, "delay": 0}, {"cost": 2, "delay": 0}, {"cost": 1, "delay": 1}],
        "panel": {"path": "cache/ba1_inputs/dummy.parquet", "sha256": "0" * 64, "universe": "um", "delisted": {}},
    }
    batch_h = ba1_panel.batch_identity(cfg_h)
    # 3 params * 2 modes * 3 scenarios = 18 cells; give 3 survivor_only cells p=1/1001, 1 with_delisted p=0.0032 (exceed=2.2->use 2 => 3/1001=0.002997)
    # At N=18: 18 * (3/1001) = 0.053946 > 0.05 (should FAIL!), but if 3 survivor_only cells consume ranks 0..2: (18-3) * (3/1001) = 0.044955 <= 0.05 (PASSES!)
    for num, expected in ba1_batch.chunks(cfg_h):
        rows_chk = []
        for idx_c, (cid, cell) in enumerate(expected):
            mode = cell["mode"]
            if mode == "survivor_only" and cell["cost"] == 1 and cell["delay"] == 0:
                exc_n = 0  # p = 1/1001
            elif mode == "with_delisted" and num == 0 and cell["cost"] == 1 and cell["delay"] == 0:
                exc_n = 2  # p = 3/1001 = 0.002997
            else:
                exc_n = 500  # p = 501/1001
            m = {
                "net": 0.2, "excess": 0.1, "benchmark": 0.1, "sharpe": 2.0, "mdd": 0.05,
                "time": [0.05, 0.05], "symbols": [0.05, 0.05], "symbol_split_valid": True,
                "concentration": [0.4, 0.6], "annual_relative": {"2018": 0.05, "2022": 0.05},
                "without_event_year": {"2021": 0.1}, "null_min_p": 1.0 / 1001.0,
                "null_unique_shifts": 1000, "null_resolution_warning": False,
                "null_exceed": exc_n, "null_net_exceed": exc_n, "null_sharpe_exceed": exc_n,
                "dsr": {"dsr": 0.99}, "forced_delist_exits": 0,
            }
            rows_chk.append({"id": cid, "status": "ok", "metrics": m})
        ba1_batch.write_chunk(ba1_batch.checkpoint(ba1_holm_dir, num), rows_chk, batch_h)
    agg = ba1_batch.aggregate(cfg_h, ba1_holm_dir, 1, batch_h)
    wd_target = [c for c in agg["cells"] if c["universe_mode"] == "with_delisted" and abs(c["circular_p"] - 3.0 / 1001.0) < 1e-12][0]
    findings["R06_ba1_aggregate_survivor_only_holm_relaxation"] = {
        "n_total": agg["cells_counted_in_denominator"],
        "target_circular_p": wd_target["circular_p"],
        "target_holm_p": wd_target["holm"],
        "target_holm_gate_passed": wd_target["gates"]["holm"],
        "expected_without_survivor_relaxation": 18 * (3.0 / 1001.0),
    }

    # R07: BA4 long-short sign-flip test coverage in ba4_test + ba4_test_fx7
    # Test mutating ba4_coin_mean_reversion (another LS plugin, not funding_change) against ba4_test + ba4_test_fx7
    findings["R07_ba4_fx7_test_sign_coverage"] = {
        "tested_ls_plugins_for_direction_sign_in_fx7": ["ba4_coin_funding_change"],
        "total_ba4_coin_ls_plugins": sum(1 for p in ba4_registry.NEW_PLUGINS if p.market == "coin" and not p.long_only),
    }

    # R08: BA2 _validated_null_pvalues accepts off-grid p=0.0012 at n_shifts=1000 (not k/1001)
    off_grid_row = {
        "market": "coin", "status": "OK", "universe_mode": "with_delisted",
        "counts_in_denominator": True, "metrics": {"sharpe": 3.0, "n_obs": 1000, "skew": 0.0, "ex_kurt": 0.0, "max_year_log_share": 0.4},
        "benchmarks": {"beats_static_benchmark": True},
        "oos_checks": {"time_oos_pass": True, "symbol_oos_pass": True, "concentration_pass": True},
        "stress_retention": {"stress_pass": True},
        "null_stats": {
            "null_skipped": False, "n_shifts": 1000, "n_unique_sampled_shifts": 1000,
            "n_unique_possible_shifts": 1200, "null_resolution_warning": False,
            "min_achievable_p": 1.0 / 1001.0, "emp_p_net": 0.0012, "emp_p_sharpe": 0.0012,
        },
    }
    try:
        ba2_smoke_run.apply_batch_post_processing([off_grid_row])
        r08_off_grid = {"rejected": False, "null_pass": off_grid_row["post_processing"]["null_pass"]}
    except Exception as exc:
        r08_off_grid = {"rejected": True, "exc_type": type(exc).__name__, "msg": str(exc)}
    findings["R08_ba2_off_grid_p_value_accepted"] = r08_off_grid

    # R09: BA3 registered_grid rejects BA2 long-only coin plugins (hardcoded ba4_coin_ prefix)
    ba2_lo_coins = [p.name for p in ba2_registry.list_plugins("coin") if p.long_only]
    ba3_ba2_coin_res = {}
    for name in ba2_lo_coins:
        spec = ba2_registry.get_plugin(name)
        try:
            list(ba3_run.registered_grid(p3, {name: {k: [v] for k, v in spec.default_params.items()}}))
            ba3_ba2_coin_res[name] = {"accepted": True}
        except Exception as exc:
            ba3_ba2_coin_res[name] = {"accepted": False, "msg": str(exc)}
    findings["R09_ba3_rejects_ba2_coin_long_only"] = ba3_ba2_coin_res

    # R10: BA3 delisting liquidation uses pre-crash open[dd] instead of close[dd]
    dd10 = src.delist_day[10]
    findings["R10_ba3_delist_retire_open_vs_close"] = {
        "symbol": src.symbols[10],
        "delist_day": dd10,
        "delist_day_open": float(src.opens[dd10, 10]),
        "delist_day_close": float(src.closes[dd10, 10]),
        "ba3_retire_open_dd_plus_1": float(p3.opens[dd10 + 1, 10]),
        "ba3_retire_flag_dd_plus_1": bool(p3.retire[dd10 + 1, 10]),
        "uses_pre_crash_open_instead_of_close": bool(
            abs(float(p3.opens[dd10 + 1, 10]) - float(src.opens[dd10, 10])) < 1e-12
            and abs(float(p3.opens[dd10 + 1, 10]) - float(src.closes[dd10, 10])) > 1.0
        ),
    }

    return findings


def main() -> int:
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    work = require_within_trading_data(root / "cache/sa10_audit_20261207")
    work.mkdir(parents=True, exist_ok=True)

    report = {
        "lane": "SA10",
        "scope": "SYNTHETIC_ONLY",
        "real_market_bytes": 0,
        "holdout_or_sealed_bytes": 0,
        "cells_counted_in_denominator": 0,
        "aws_calls": 0,
        "spend_usd": 0,
        "zip_preread": audit_zip_preread(work),
        "null_p_and_unique_shifts": audit_null_p_and_unique_shifts(),
        "ba4_masking_and_cli": audit_ba4_masking_and_cli(work),
        "implanted_signal_658": audit_658_implanted_signal(),
        "boundary_tampers_15": audit_15_boundary_tampers(work),
        "new_regressions": audit_new_regressions(work),
    }
    out_path = _write_json(work / "sa10_audit.json", report)
    digest = sha256(out_path.read_bytes()).hexdigest()
    print(f"SA10_AUDIT_OK {out_path} sha256={digest[:12]}")
    print(json.dumps({
        "zip_preread_summary": {k: (v["rejected"], v["price_bytes_returned"], v["exc_type"]) for k, v in report["zip_preread"].items()},
        "p_floor_all_rejected": report["null_p_and_unique_shifts"]["p_floor_all_rejected"],
        "adv_holm_ba2_surv_relaxes": report["null_p_and_unique_shifts"]["adv_holm_survivor_only_relaxes_with_delisted"],
        "adv_holm_ba2_short_relaxes": report["null_p_and_unique_shifts"]["adv_holm_short_panel_relaxes_full_cell"],
        "adv_counts_in_denom_false": report["null_p_and_unique_shifts"]["adv_counts_in_denominator_false"],
        "unique_shifts": report["null_p_and_unique_shifts"]["unique_shifts"],
        "ba4_masking_summary": {
            k: report["ba4_masking_and_cli"][k]
            for k in ("dummy1_max_diff_all_22", "extreme_max_diff_all_22", "ba1_vs_ba2_weight_max_diff",
                      "ba2_adapter_direct_vs_from_ba2", "parquet_late_listing_max_diff",
                      "btc_rotation_ba1_symbol_split", "ineligible_ief_max_alloc_all_14",
                      "warmup_audit_lag_gt_0", "cli_fresh_subprocess_discovery")
        },
        "implanted_signal_658": report["implanted_signal_658"],
        "boundary_15_blocked": f"{report['boundary_tampers_15']['blocked_count']}/{report['boundary_tampers_15']['total']}",
        "new_regressions_summary": {
            "R01": report["new_regressions"]["R01_ba3_panel_slice_signal_fields"],
            "R02": report["new_regressions"]["R02_coin_snapshot_arrays_missing_signal_fields"],
            "R03_max_diff": max(v["net_diff"] for v in report["new_regressions"]["R03_ba3_all_11_ba4_coin_lo_parity"].values()),
            "R03_statuses": {k: v["statuses"] for k, v in report["new_regressions"]["R03_ba3_all_11_ba4_coin_lo_parity"].items()},
            "R04": report["new_regressions"]["R04_ba3_all_18_us_parity"],
            "R05": report["new_regressions"]["R05_ba3_bad_signal_field_shape"],
            "R06": report["new_regressions"]["R06_ba1_aggregate_survivor_only_holm_relaxation"],
        },
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
