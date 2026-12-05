"""Synthetic, isolation, path-guard, lock, atomic-ledger, and §6-5 tests for CR-SPOTFLOW-XS-V2.

All filesystem operations are strictly confined to trading_data/cache/orderblock/test-tmp/<case>/.
No real market data, real TRAIN_TRIALS.csv, real .CR-SPOTFLOW-XS-V2.attempted marker, or shared
.train_trials.writer.lock is ever accessed by these tests.
"""

from __future__ import annotations

import ast
from contextlib import contextmanager
import csv
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

LOOP_DIR = Path(__file__).resolve().parents[1]
if str(LOOP_DIR) not in sys.path:
    sys.path.insert(0, str(LOOP_DIR))

import cr_common_v1 as cc
import cr_engine_v1 as ce
import cr_spotflow_xs_v1 as sf1
import cr_spotflow_xs_v2 as v2
import ledger_writer_lock as lwl
from research_paths import REPO_ROOT, require_trading_data_dir, require_within_trading_data


def _isolated_case_dir(name: str) -> Path:
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = require_within_trading_data(root / "cache/orderblock/test-tmp" / name)
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _make_panel(
    symbol: str,
    *,
    spot_tb_ratio: float = 0.5,
    um_tb_ratio: float = 0.5,
    base_price: float = 100.0,
    drift_per_bar: float = 0.0,
    funding_rate: float = 0.0001,
) -> cc.SymbolPanel:
    um_comp = np.ones(cc.N_BARS, dtype=bool)
    sp_comp = np.ones(cc.N_BARS, dtype=bool)
    prices = base_price * np.exp(drift_per_bar * np.arange(cc.N_BARS, dtype=np.float64))
    um_qv = np.full(cc.N_BARS, 1000.0, dtype=np.float64)
    sp_qv = np.full(cc.N_BARS, 1000.0, dtype=np.float64)
    l1_ts = np.array([cc.GRID_MS[i] + 239 * cc.MINUTE_MS for i in range(cc.N_BARS)], dtype=np.int64)
    dlc = {cc.GRID_MS[i] // cc.DAY_MS: float(prices[i]) for i in range(cc.N_BARS)}
    f_ts: list[int] = []
    f_evs: list[cc.FundingEventRec] = []
    ts = cc.GRID_START_MS
    while ts <= cc.TRAIN_CLOSE_MS:
        b_idx = min(cc.N_BARS - 1, max(0, (ts - cc.GRID_START_MS) // cc.BAR_MS))
        f_ts.append(ts)
        f_evs.append(cc.FundingEventRec(ts, funding_rate, float(prices[b_idx]), coverage_gap=False))
        ts += 8 * 3_600_000
    return cc.SymbolPanel(
        symbol=symbol,
        um_complete=um_comp,
        spot_complete=sp_comp,
        um_cum_complete=np.cumsum(um_comp, dtype=np.int32),
        um_exec_open=prices.copy(),
        spot_exec_open=prices.copy(),
        um_open=prices.copy(),
        um_high=prices.copy(),
        um_low=prices.copy(),
        um_close=prices.copy(),
        spot_open=prices.copy(),
        spot_high=prices.copy(),
        spot_low=prices.copy(),
        spot_close=prices.copy(),
        um_qv=um_qv,
        um_tbq=um_qv * um_tb_ratio,
        spot_qv=sp_qv,
        spot_tbq=sp_qv * spot_tb_ratio,
        basis_4h=np.zeros(cc.N_BARS, dtype=np.float64),
        um_bar_last_1m_ts=l1_ts,
        um_bar_last_1m_close=prices.copy(),
        um_day_last_close=dict(dlc),
        spot_day_last_close=dict(dlc),
        funding_ts=tuple(f_ts),
        funding_events=tuple(f_evs),
        cadence_transitions=0,
        mark_fallback_count=0,
        coverage_gap_count=0,
    )


def _make_dataset(n_syms: int = 10) -> cc.LoadedTrainData:
    syms = tuple(f"SYM{i:02d}USDT" for i in range(n_syms))
    panels = {
        s: _make_panel(s, spot_tb_ratio=0.5 + 0.01 * i, um_tb_ratio=0.5)
        for i, s in enumerate(syms)
    }
    return cc.LoadedTrainData(syms, panels, "b" * 64, 40, 0, 0, 0, "complete")


def _write_klines(path: Path, ot: np.ndarray, prices: np.ndarray, tb_ratio: float) -> None:
    qv = np.full(len(ot), 1000.0, dtype=np.float64)
    pq.write_table(
        pa.table({
            "open_time": pa.array(ot, type=pa.int64()),
            "open": pa.array(prices, type=pa.float64()),
            "high": pa.array(prices + 1.0, type=pa.float64()),
            "low": pa.array(prices - 1.0, type=pa.float64()),
            "close": pa.array(prices, type=pa.float64()),
            "quote_volume": pa.array(qv, type=pa.float64()),
            "taker_buy_quote_volume": pa.array(qv * tb_ratio, type=pa.float64()),
        }),
        path,
    )


@contextmanager
def _isolated_lock_opener(case_dir: Path, initial_bytes: bytes = b"header\n"):
    """Provide a flock-backed isolated ledger FD opener under test-tmp/<case>/."""
    lock_file = require_within_trading_data(case_dir / ".test.lock")
    ledger_file = require_within_trading_data(case_dir / "ledger.csv")
    ledger_file.write_bytes(initial_bytes)
    held_lock_fds: list[int] = []

    def _open_fd(*, nonblocking: bool = True) -> int:
        lfd = os.open(lock_file, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        fcntl.flock(lfd, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
        held_lock_fds.append(lfd)
        fd = os.open(ledger_file, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW)
        fcntl.flock(fd, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
        return fd

    try:
        yield ledger_file, _open_fd
    finally:
        for lfd in held_lock_fds:
            os.close(lfd)


def _build_corr_payload(
    *,
    family: str,
    prereg_sha: str,
    code_sha: str,
    daily_adv: object,
    daily_sig: object,
    selected: object = None,
    discard: object = "X2",
) -> dict[str, object]:
    row_24_24 = {
        "trial_id": f"{family}-08",
        "setting": [24, 24],
        "interior": True,
        "x5_fail": False,
        "base": {
            "adverse_only": {"cum_net": 0.5, "daily_pnl": daily_adv},
            "signed_strict": {"cum_net": 0.6, "daily_pnl": daily_sig},
        },
    }
    return {
        "family": family,
        "prereg_sha256": prereg_sha,
        "code_sha256": code_sha,
        "discard": discard,
        "selected_candidate": selected,
        "rows": [row_24_24],
    }


class TestCrSpotflowXsV2(unittest.TestCase):
    def test_prereg_sha_bundle_format_and_no_basis_import(self) -> None:
        _, actual_sha = v2.verify_prereg_document_v2()
        self.assertEqual(actual_sha, v2.PREREG_SHA256_V2)
        self.assertEqual(v2.N_EFF_V2, 6248)
        self.assertEqual(len(v2.CODE_BUNDLE_FILES_V2), 7)
        self.assertEqual(list(v2.CODE_BUNDLE_FILES_V2), sorted(v2.CODE_BUNDLE_FILES_V2))
        self.assertNotIn("scratchpad/strategy_bt/orderblock_loop/cr_basis_xs_v1.py", v2.CODE_BUNDLE_FILES_V2)

        # Independently verify PREREG §7 bundle JSON serialization digest
        entries = []
        for rel in sorted(v2.CODE_BUNDLE_FILES_V2):
            entries.append([rel, hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()])
        expected_bundle = hashlib.sha256(
            json.dumps(entries, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        ).hexdigest()
        self.assertEqual(v2.code_bundle_sha256_v2(), expected_bundle)

        # Confirm cr_spotflow_xs_v2.py does not import cr_basis_xs_v1
        tree = ast.parse((LOOP_DIR / "cr_spotflow_xs_v2.py").read_text(encoding="utf-8"))
        imported_mods: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_mods.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_mods.add(node.module)
        self.assertNotIn("cr_basis_xs_v1", imported_mods)

    def test_input_fingerprint_empty_and_latched_incomplete(self) -> None:
        self.assertEqual(cc._compute_input_fingerprint([]), (0, None, "empty"))
        valid_hex = "a" * 64
        # Same rel_path fails first, then succeeds -> final valid entry hashed, incomplete latched
        cnt, digest, status = cc._compute_input_fingerprint([
            ("rel/2020-01.parquet", -1, None),
            ("rel/2020-01.parquet", 42, valid_hex),
        ])
        expected_sha = hashlib.sha256(
            json.dumps([["rel/2020-01.parquet", 42, valid_hex]], separators=(",", ":"), ensure_ascii=True).encode()
        ).hexdigest()
        self.assertEqual((cnt, digest, status), (1, expected_sha, "incomplete_read_error"))
        # RunInvalid QA failure preserves incomplete_read_error and empty; only complete -> partial_qa_failed
        err_inc = cc.RunInvalid("io", fp_entries=[("rel/2020-01.parquet", -1, None), ("rel/2020-01.parquet", 42, valid_hex)])
        self.assertEqual(err_inc.input_fingerprint_status, "incomplete_read_error")
        self.assertEqual(err_inc.input_fingerprint_sha256, expected_sha)
        err_empty = cc.RunInvalid("none", fp_entries=[])
        self.assertEqual(err_empty.input_fingerprint_status, "empty")
        self.assertIsNone(err_empty.input_fingerprint_sha256)
        err_qa = cc.RunInvalid("qa", fp_entries=[("rel/2020-01.parquet", 42, valid_hex)])
        self.assertEqual(err_qa.input_fingerprint_status, "partial_qa_failed")

    def test_month_bounds_2019_12_boundary_and_mark_defensive_branches(self) -> None:
        tmp_dir = _isolated_case_dir("v2_month_bounds")
        try:
            base = tmp_dir / "external/crypto/binance"
            sym = "AAAUSDT"
            for ds in ("um_klines_1m", "spot_klines_1m", "um_fundingRate", "um_markPriceKlines_1m"):
                (base / ds / sym).mkdir(parents=True, exist_ok=True)

            # 2019-12 boundary across UM klines, UM funding, and UM mark (including 2019-12-31T23:59Z mark for 2020-01-01T00:00Z funding)
            dec_19_1600 = cc.GRID_START_MS - 8 * 3_600_000  # 2019-12-31T16:00Z
            dec_19_1559 = dec_19_1600 - cc.MINUTE_MS
            dec_19_2359 = cc.GRID_START_MS - cc.MINUTE_MS
            _write_klines(
                base / "um_klines_1m" / sym / "2019-12.parquet",
                np.array([dec_19_1559, dec_19_2359], dtype=np.int64),
                np.array([94.0, 95.0]),
                0.5,
            )
            pq.write_table(
                pa.table({
                    "calc_time": pa.array([dec_19_1600], type=pa.int64()),
                    "last_funding_rate": pa.array([0.0001], type=pa.float64()),
                    "funding_interval_hours": pa.array([8], type=pa.int64()),
                }),
                base / "um_fundingRate" / sym / "2019-12.parquet",
            )
            pq.write_table(
                pa.table({
                    "open_time": pa.array([dec_19_1559, dec_19_2359], type=pa.int64()),
                    "close": pa.array([94.5, 96.5]),
                }),
                base / "um_markPriceKlines_1m" / sym / "2019-12.parquet",
            )
            # 2020-01 first 4h bar for spot & UM, plus 2020-01-01T00:00Z funding settlement
            jan_ot = np.array([cc.GRID_START_MS + m * cc.MINUTE_MS for m in range(240)], dtype=np.int64)
            _write_klines(base / "um_klines_1m" / sym / "2020-01.parquet", jan_ot, np.full(240, 100.0), 0.5)
            _write_klines(base / "spot_klines_1m" / sym / "2020-01.parquet", jan_ot, np.full(240, 100.0), 0.6)
            pq.write_table(
                pa.table({
                    "calc_time": pa.array([cc.GRID_START_MS], type=pa.int64()),
                    "last_funding_rate": pa.array([0.0002], type=pa.float64()),
                    "funding_interval_hours": pa.array([8], type=pa.int64()),
                }),
                base / "um_fundingRate" / sym / "2020-01.parquet",
            )
            # Poison files that MUST NEVER be opened:
            # 1) spot 2017-12.parquet with V1 off-minute ms (1512367221820)
            _write_klines(base / "spot_klines_1m" / sym / "2017-12.parquet", np.array([1512367221820], dtype=np.int64), np.array([10.0]), 0.5)
            # 2) mark 2020-02.parquet (not in required_by_month) with corrupt bytes
            (base / "um_markPriceKlines_1m" / sym / "2020-02.parquet").write_bytes(b"NOT_A_PARQUET")
            # 3) 2023-12.parquet > TRAIN_MAX_MONTH in all 4 datasets with corrupt bytes
            for ds in ("um_klines_1m", "spot_klines_1m", "um_fundingRate", "um_markPriceKlines_1m"):
                (base / ds / sym / "2023-12.parquet").write_bytes(b"POST_CUTOFF_POISON")

            with mock.patch.object(cc, "require_trading_data_dir", return_value=tmp_dir), \
                 mock.patch.object(cc, "require_within_trading_data", side_effect=lambda p: Path(p)):
                loaded = cc.load_train_data([sym], max_workers=1)
                # Opened files: um 2019-12, um 2020-01, spot 2020-01, funding 2019-12, funding 2020-01, mark 2019-12 => exact 6
                self.assertEqual(loaded.opened_file_count, 6)
                self.assertEqual(loaded.input_fingerprint_status, "complete")
                panel = loaded.panels[sym]
                self.assertEqual(panel.mark_fallback_count, 0)
                ev_prev = next(ev for ev in panel.funding_events if ev.timestamp == dec_19_1600)
                self.assertEqual(ev_prev.mark_price, 94.5)
                ev0 = next(ev for ev in panel.funding_events if ev.timestamp == cc.GRID_START_MS)
                self.assertEqual(ev0.mark_price, 96.5)

            # Isolated defensive branch 1: mark_ts >= TRAIN_CLOSE_MS (cr_common_v1.py:502-503)
            b_dir = _isolated_case_dir("v2_mark_defense")
            try:
                b_base = b_dir / "external/crypto/binance"
                for ds in ("um_fundingRate", "um_markPriceKlines_1m"):
                    (b_base / ds / sym).mkdir(parents=True, exist_ok=True)
                pq.write_table(
                    pa.table({
                        "calc_time": pa.array([cc.TRAIN_CLOSE_MS], type=pa.int64()),
                        "last_funding_rate": pa.array([0.0001], type=pa.float64()),
                        "funding_interval_hours": pa.array([8], type=pa.int64()),
                    }),
                    b_base / "um_fundingRate" / sym / "2023-11.parquet",
                )
                um_ot = np.array([cc.TRAIN_CLOSE_MS - cc.BAR_MS], dtype=np.int64)
                um_c = np.array([100.0], dtype=np.float64)
                with mock.patch.object(cc, "require_within_trading_data", side_effect=lambda p: Path(p)):
                    with mock.patch.object(cc, "MINUTE_MS", -60_000):
                        with self.assertRaises(cc.RunInvalid) as ctx_ts:
                            cc._load_funding_checked(b_dir, sym, int(um_ot[0]), um_ot, um_c)
                    self.assertIn("mark timestamp >= cutoff", str(ctx_ts.exception))

                    # Isolated defensive branch 2: month > TRAIN_MAX_MONTH (cr_common_v1.py:505-506)
                    with mock.patch.object(cc, "_month_from_ms", return_value="2023-12"):
                        with self.assertRaises(cc.RunInvalid) as ctx_mo:
                            cc._load_funding_checked(b_dir, sym, int(um_ot[0]), um_ot, um_c)
                    self.assertIn("mark month > TRAIN_MAX_MONTH", str(ctx_mo.exception))
            finally:
                if b_dir.exists():
                    shutil.rmtree(b_dir)
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)

    def test_mixed_month_cutoff_funding_boundary_and_intrabar_isolation(self) -> None:
        tmp_dir = _isolated_case_dir("v2_cutoff_intrabar")
        try:
            syms = tuple(f"SYM{i:02d}USDT" for i in range(10))
            base = tmp_dir / "external/crypto/binance"
            for sym in syms:
                for ds in ("um_klines_1m", "spot_klines_1m", "um_fundingRate", "um_markPriceKlines_1m"):
                    (base / ds / sym).mkdir(parents=True, exist_ok=True)

            n_pre_bars = 204
            start_ms = cc.TRAIN_CLOSE_MS - n_pre_bars * cc.BAR_MS
            oct_end_ms = 1698796800000  # 2023-11-01T00:00:00Z
            pre_ot = np.arange(start_ms, cc.TRAIN_CLOSE_MS, cc.MINUTE_MS, dtype=np.int64)
            oct_ot = pre_ot[pre_ot < oct_end_ms]
            nov_pre_ot = pre_ot[pre_ot >= oct_end_ms]
            nov_post_ot = np.arange(cc.TRAIN_CLOSE_MS, cc.TRAIN_CLOSE_MS + 10 * cc.MINUTE_MS, cc.MINUTE_MS, dtype=np.int64)
            nov_all_ot = np.concatenate([nov_pre_ot, nov_post_ot])

            def _write_fixture(post_price: float, post_rate: float, mutate_intrabar_m1: bool) -> None:
                for i, sym in enumerate(syms):
                    um_px_oct = np.full(len(oct_ot), 100.0 + 0.2 * i, dtype=np.float64)
                    sp_px_oct = np.full(len(oct_ot), 100.0, dtype=np.float64)
                    _write_klines(base / "um_klines_1m" / sym / "2023-10.parquet", oct_ot, um_px_oct, 0.5)
                    _write_klines(base / "spot_klines_1m" / sym / "2023-10.parquet", oct_ot, sp_px_oct, 0.5 + 0.02 * i)
                    pq.write_table(
                        pa.table({"open_time": pa.array(oct_ot, type=pa.int64()), "close": pa.array(um_px_oct)}),
                        base / "um_markPriceKlines_1m" / sym / "2023-10.parquet",
                    )

                    ot_nov = nov_all_ot
                    if mutate_intrabar_m1 and sym == syms[0]:
                        exit_bar_start = cc.GRID_MS[8424]
                        ot_nov = ot_nov[~((ot_nov > exit_bar_start) & (ot_nov < exit_bar_start + cc.BAR_MS))]
                    um_px_nov = np.where(ot_nov < cc.TRAIN_CLOSE_MS, 100.0 + 0.2 * i, post_price)
                    sp_px_nov = np.where(ot_nov < cc.TRAIN_CLOSE_MS, 100.0, post_price)
                    _write_klines(base / "um_klines_1m" / sym / "2023-11.parquet", ot_nov, um_px_nov, 0.5)
                    _write_klines(base / "spot_klines_1m" / sym / "2023-11.parquet", ot_nov, sp_px_nov, 0.5 + 0.02 * i)
                    pq.write_table(
                        pa.table({"open_time": pa.array(ot_nov, type=pa.int64()), "close": pa.array(um_px_nov)}),
                        base / "um_markPriceKlines_1m" / sym / "2023-11.parquet",
                    )

                    f_all = np.arange(
                        ((start_ms + 8 * 3_600_000 - 1) // (8 * 3_600_000)) * (8 * 3_600_000),
                        cc.TRAIN_CLOSE_MS + 1,
                        8 * 3_600_000,
                        dtype=np.int64,
                    )
                    f_oct = f_all[f_all < oct_end_ms]
                    f_nov_pre = f_all[f_all >= oct_end_ms].copy()
                    # Boundary jitter +500ms at TRAIN_CLOSE_MS MUST normalize to TRAIN_CLOSE_MS and be included!
                    self.assertEqual(int(f_nov_pre[-1]), cc.TRAIN_CLOSE_MS)
                    f_nov_pre[-1] = cc.TRAIN_CLOSE_MS + 500
                    # Boundary +1001ms MUST be excluded by raw PyArrow filter <= TRAIN_CLOSE_MS + 1000!
                    f_nov = np.concatenate([
                        f_nov_pre,
                        np.array([cc.TRAIN_CLOSE_MS + 1001, cc.TRAIN_CLOSE_MS + 8 * 3_600_000], dtype=np.int64),
                    ])
                    r_nov = np.array([0.0001] * len(f_nov_pre) + [post_rate, post_rate], dtype=np.float64)
                    pq.write_table(
                        pa.table({
                            "calc_time": pa.array(f_oct, type=pa.int64()),
                            "last_funding_rate": pa.array([0.0001] * len(f_oct), type=pa.float64()),
                            "funding_interval_hours": pa.array([8] * len(f_oct), type=pa.int64()),
                        }),
                        base / "um_fundingRate" / sym / "2023-10.parquet",
                    )
                    pq.write_table(
                        pa.table({
                            "calc_time": pa.array(f_nov, type=pa.int64()),
                            "last_funding_rate": pa.array(r_nov, type=pa.float64()),
                            "funding_interval_hours": pa.array([8] * len(f_nov), type=pa.int64()),
                        }),
                        base / "um_fundingRate" / sym / "2023-11.parquet",
                    )

            with mock.patch.object(cc, "require_trading_data_dir", return_value=tmp_dir), \
                 mock.patch.object(cc, "require_within_trading_data", side_effect=lambda p: Path(p)):
                _write_fixture(100.0, 0.0003, False)
                d1 = cc.load_train_data(syms, max_workers=1)
                _write_fixture(999.0, 0.5, False)
                d2 = cc.load_train_data(syms, max_workers=1)

                self.assertNotEqual(d1.input_fingerprint_sha256, d2.input_fingerprint_sha256)
                for sym in syms:
                    p1, p2 = d1.panels[sym], d2.panels[sym]
                    # Verify boundary +500ms normalized to TRAIN_CLOSE_MS included, +1001ms excluded
                    self.assertEqual(p1.funding_ts[-1], cc.TRAIN_CLOSE_MS)
                    self.assertEqual(p1.funding_events[-1].rate, 0.0001)
                    self.assertEqual(p1.funding_events, p2.funding_events)
                    np.testing.assert_array_equal(p1.um_exec_open, p2.um_exec_open)
                    np.testing.assert_array_equal(p1.um_complete, p2.um_complete)
                    np.testing.assert_array_equal(p1.spot_complete, p2.spot_complete)
                    np.testing.assert_array_equal(p1.um_open, p2.um_open)
                    np.testing.assert_array_equal(p1.um_high, p2.um_high)
                    np.testing.assert_array_equal(p1.um_low, p2.um_low)
                    np.testing.assert_array_equal(p1.um_close, p2.um_close)
                    np.testing.assert_array_equal(p1.spot_qv, p2.spot_qv)
                    np.testing.assert_array_equal(p1.spot_tbq, p2.spot_tbq)
                    np.testing.assert_array_equal(p1.um_qv, p2.um_qv)
                    np.testing.assert_array_equal(p1.um_tbq, p2.um_tbq)
                # Direct comparison of signals and simulated closed legs before/after post-cutoff mutation
                sig1 = sf1.build_spotflow_signals(d1, 6)
                sig2 = sf1.build_spotflow_signals(d2, 6)
                for sym in syms:
                    np.testing.assert_array_equal(sig1[sym], sig2[sym])
                sels1 = ce.build_selections_from_matrix(sig1, syms, horizon=12, delay=0, reverse_for_basis=False)
                sels2 = ce.build_selections_from_matrix(sig2, syms, horizon=12, delay=0, reverse_for_basis=False)
                sim_d1 = ce._simulate_legs(d1, sels1, horizon=12, delay=0)
                sim_d2 = ce._simulate_legs(d2, sels2, horizon=12, delay=0)
                self.assertGreaterEqual(len(sim_d1["closed"]), 6)
                self.assertEqual(sim_d1["closed"], sim_d2["closed"])
                res1 = v2.run_family_v2(d1, run_nulls_on_x3_pass=False)
                res2 = v2.run_family_v2(d2, run_nulls_on_x3_pass=False)
                self.assertEqual(res1["n_eff"], 6248)
                self.assertEqual(res1["rows"], res2["rows"])
                self.assertEqual(res1["discard"], res2["discard"])

                # Intrabar m=1..239 deletion on exit slot 8424 keeps exec_open & fill invariant, sets complete=False & OHLC=NaN
                _write_fixture(100.0, 0.0003, True)
                d3 = cc.load_train_data(syms, max_workers=1)
                slot = 8424
                p0_1, p0_3 = d1.panels[syms[0]], d3.panels[syms[0]]
                self.assertEqual(p0_1.um_exec_open[slot], p0_3.um_exec_open[slot])
                self.assertFalse(bool(p0_3.um_complete[slot]))
                self.assertFalse(bool(p0_3.spot_complete[slot]))
                for arr in (
                    p0_3.um_open, p0_3.um_high, p0_3.um_low, p0_3.um_close,
                    p0_3.spot_open, p0_3.spot_high, p0_3.spot_low, p0_3.spot_close,
                ):
                    self.assertTrue(np.isnan(arr[slot]))
                sels = ce.build_selections_from_matrix(
                    sf1.build_spotflow_signals(d1, 6), syms, horizon=12, delay=0, reverse_for_basis=False
                )
                sim1 = ce._simulate_legs(d1, sels, horizon=12, delay=0)
                sim3 = ce._simulate_legs(d3, sels, horizon=12, delay=0)
                exits1 = [lg for lg in sim1["closed"] if lg.symbol == syms[0] and lg.actual_exit_idx == slot]
                exits3 = [lg for lg in sim3["closed"] if lg.symbol == syms[0] and lg.actual_exit_idx == slot]
                self.assertEqual(len(exits1), 1)
                self.assertEqual(exits1, exits3)
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)

    def test_rejection_cases_have_zero_side_effects_and_zero_shared_lock_calls(self) -> None:
        case_dir = _isolated_case_dir("v2_reject_zero_side_effects")
        runs_dir = require_within_trading_data(case_dir / "runs")
        runs_dir.mkdir(parents=True, exist_ok=True)
        good_sha = v2.code_bundle_sha256_v2()
        try:
            with mock.patch.object(lwl, "acquire_process_writer_lock") as spy_proc_lock, \
                 mock.patch.object(lwl, "open_locked_append_fd") as spy_real_fd, \
                 mock.patch.object(v2, "_get_canonical_runs_dir", return_value=runs_dir), \
                 mock.patch.object(v2, "_open_canonical_ledger_fd") as spy_open_fd, \
                 mock.patch.object(v2, "_load_canonical_train_data") as spy_load:
                # 1) Unapproved static / code flags
                for sa, ca in ((False, True), (True, False), (False, False)):
                    with self.assertRaises(cc.RunInvalid):
                        v2.execute_approved_v2(code_sha=good_sha, static_approved=sa, code_approved=ca)
                # 2) Code bundle SHA mismatch
                with self.assertRaises(cc.RunInvalid):
                    v2.execute_approved_v2(code_sha="0" * 64, static_approved=True, code_approved=True)
                # 3) PREREG SHA mismatch
                with mock.patch.object(v2, "PREREG_SHA256_V2", "1" * 64):
                    with self.assertRaises(cc.RunInvalid):
                        v2.execute_approved_v2(code_sha=good_sha, static_approved=True, code_approved=True)
                # 4) Invalid TRADING_DATA_DIR
                with mock.patch.dict(os.environ, {"TRADING_DATA_DIR": "/tmp/outside_repo"}):
                    with self.assertRaises(RuntimeError):
                        v2.execute_approved_v2(code_sha=good_sha, static_approved=True, code_approved=True)
                # 5) Existing marker pre-lock rejection
                marker = require_within_trading_data(runs_dir / f".{v2.FAMILY}.attempted")
                marker.write_text("existing\n", encoding="utf-8")
                with self.assertRaises(cc.RunInvalid):
                    v2.execute_approved_v2(code_sha=good_sha, static_approved=True, code_approved=True)

                self.assertEqual(spy_proc_lock.call_count, 0)
                self.assertEqual(spy_real_fd.call_count, 0)
                self.assertEqual(spy_open_fd.call_count, 0)
                self.assertEqual(spy_load.call_count, 0)
                self.assertEqual([p.name for p in runs_dir.iterdir()], [marker.name])
                marker.unlink()

            # 6) Second defense inside lock (O_CREAT|O_EXCL|O_NOFOLLOW) when marker races in after pre-lock check
            with _isolated_lock_opener(case_dir) as (ledger_file, opener):
                def _racing_open(*, nonblocking: bool = True) -> int:
                    fd = opener(nonblocking=nonblocking)
                    (runs_dir / f".{v2.FAMILY}.attempted").write_text("raced\n", encoding="utf-8")
                    return fd

                with mock.patch.object(lwl, "acquire_process_writer_lock") as spy_proc_lock, \
                     mock.patch.object(v2, "_get_canonical_runs_dir", return_value=runs_dir), \
                     mock.patch.object(v2, "_open_canonical_ledger_fd", side_effect=_racing_open), \
                     mock.patch.object(v2, "_load_canonical_train_data") as spy_load:
                    with self.assertRaises(cc.RunInvalid):
                        v2.execute_approved_v2(code_sha=good_sha, static_approved=True, code_approved=True)
                    self.assertEqual(spy_proc_lock.call_count, 0)
                    self.assertEqual(spy_load.call_count, 0)
                    self.assertEqual(ledger_file.read_bytes(), b"header\n")
        finally:
            if case_dir.exists():
                shutil.rmtree(case_dir)

    def test_isolated_execution_ledger_atomic_rollback_and_code_drift(self) -> None:
        case_dir = _isolated_case_dir("v2_exec_atomic")
        runs_dir = require_within_trading_data(case_dir / "runs")
        good_sha = v2.code_bundle_sha256_v2()
        synth_data = _make_dataset(10)
        try:
            # 1) Full isolated execution: N_eff=6248, 12x11 ledger rows, marker & JSON created, zero real lock calls
            with _isolated_lock_opener(case_dir) as (ledger_file, opener):
                with mock.patch.object(lwl, "acquire_process_writer_lock") as spy_proc_lock, \
                     mock.patch.object(lwl, "open_locked_append_fd") as spy_real_fd, \
                     mock.patch.object(v2, "_get_canonical_runs_dir", return_value=runs_dir), \
                     mock.patch.object(v2, "_open_canonical_ledger_fd", side_effect=opener), \
                     mock.patch.object(v2, "_load_canonical_train_data", return_value=synth_data):
                    res, out_path = v2.execute_approved_v2(
                        code_sha=good_sha, static_approved=True, code_approved=True, max_workers=1
                    )
                self.assertEqual(spy_proc_lock.call_count, 0)
                self.assertEqual(spy_real_fd.call_count, 0)
                self.assertEqual(res["n_eff"], 6248)
                self.assertAlmostEqual(float(res["bonferroni_alpha"]), 0.05 / 6248, places=15)
                self.assertTrue(out_path.is_file())
                self.assertTrue((runs_dir / f".{v2.FAMILY}.attempted").is_file())
                lines = ledger_file.read_text(encoding="utf-8").splitlines()
                self.assertEqual(len(lines), 13)  # header + 12 settings
                parsed = list(csv.reader(io.StringIO("\n".join(lines[1:]))))
                self.assertEqual(len(parsed), 12)
                self.assertTrue(all(len(r) == 11 for r in parsed))
                self.assertEqual(parsed[0][0], "CR-SPOTFLOW-XS-V2-01")
                self.assertEqual(parsed[-1][0], "CR-SPOTFLOW-XS-V2-12")
                self.assertEqual(parsed[0][1], "CR-SPOTFLOW-XS-V2")
                self.assertEqual(parsed[0][6], good_sha)
                m0 = json.loads(parsed[0][8])
                self.assertEqual(m0["n_eff"], 6248)
                self.assertEqual(m0["prereg_sha256"], v2.PREREG_SHA256_V2)

            # 2) Code drift during TRAIN execution aborts before JSON or ledger writes
            drift_runs = require_within_trading_data(case_dir / "runs_drift")
            with _isolated_lock_opener(case_dir) as (ledger_file, opener):
                with mock.patch.object(v2, "_get_canonical_runs_dir", return_value=drift_runs), \
                     mock.patch.object(v2, "_open_canonical_ledger_fd", side_effect=opener), \
                     mock.patch.object(v2, "_load_canonical_train_data", return_value=synth_data), \
                     mock.patch.object(v2, "code_bundle_sha256_v2", side_effect=[good_sha, "f" * 64]):
                    with self.assertRaises(cc.RunInvalid) as ctx_drift:
                        v2.execute_approved_v2(
                            code_sha=good_sha, static_approved=True, code_approved=True, max_workers=1
                        )
                self.assertIn("code drift", str(ctx_drift.exception))
                self.assertEqual(ledger_file.read_bytes(), b"header\n")
                self.assertFalse((drift_runs / f"{v2.FAMILY}-{good_sha[:8]}-result.json").exists())

            # 3) ENOSPC mid-ledger append triggers ftruncate rollback AND unlinks result JSON
            enospc_runs = require_within_trading_data(case_dir / "runs_enospc")
            with _isolated_lock_opener(case_dir) as (ledger_file, opener):
                real_write = os.write
                write_calls = {"n": 0}

                def _partial_enospc(fd_num: int, buf: memoryview | bytes) -> int:
                    # Only fail on ledger append (after JSON is written)
                    if os.fstat(fd_num).st_ino == ledger_file.stat().st_ino:
                        write_calls["n"] += 1
                        if write_calls["n"] == 1:
                            return real_write(fd_num, bytes(buf[:16]))
                        raise OSError("ENOSPC during ledger append")
                    return real_write(fd_num, buf)

                with mock.patch.object(v2, "_get_canonical_runs_dir", return_value=enospc_runs), \
                     mock.patch.object(v2, "_open_canonical_ledger_fd", side_effect=opener), \
                     mock.patch.object(v2, "_load_canonical_train_data", return_value=synth_data), \
                     mock.patch.object(os, "write", side_effect=_partial_enospc):
                    with self.assertRaises(OSError):
                        v2.execute_approved_v2(
                            code_sha=good_sha, static_approved=True, code_approved=True, max_workers=1
                        )
                self.assertEqual(ledger_file.read_bytes(), b"header\n")
                self.assertFalse((enospc_runs / f"{v2.FAMILY}-{good_sha[:8]}-result.json").exists())
                self.assertTrue((enospc_runs / f".{v2.FAMILY}.attempted").exists())
        finally:
            if case_dir.exists():
                shutil.rmtree(case_dir)

    def test_section_6_5_reference_correlation_validation_and_undetermined_handling(self) -> None:
        case_dir = _isolated_case_dir("v2_corr_diag")
        good_sha = v2.code_bundle_sha256_v2()
        try:
            vec_a = [0.001 * ((i % 7) - 3) for i in range(cc.N_DAYS)]
            vec_b = [0.002 * ((i % 7) - 3) for i in range(cc.N_DAYS)]
            basis_obj = _build_corr_payload(
                family=v2.BASIS_V1_FAMILY,
                prereg_sha=v2.BASIS_V1_PREREG_SHA256,
                code_sha=v2.BASIS_V1_CODE_SHA256,
                daily_adv=vec_a,
                daily_sig=vec_a,
            )
            basis_path = require_within_trading_data(case_dir / "basis.json")
            basis_bytes = json.dumps(basis_obj).encode("utf-8")
            basis_path.write_bytes(basis_bytes)
            basis_sha = hashlib.sha256(basis_bytes).hexdigest()

            v2_obj = _build_corr_payload(
                family=v2.FAMILY,
                prereg_sha=v2.PREREG_SHA256_V2,
                code_sha=good_sha,
                daily_adv=vec_b,
                daily_sig=vec_b,
            )
            v2_path = require_within_trading_data(case_dir / "v2.json")
            v2_bytes = json.dumps(v2_obj).encode("utf-8")
            v2_path.write_bytes(v2_bytes)
            v2_sha = hashlib.sha256(v2_bytes).hexdigest()

            # 1) BASIS bytes SHA-256 mismatch MUST raise RunInvalid without touching completed V2 JSON or ledger!
            runs_dir = require_within_trading_data(case_dir / "completed_runs")
            with _isolated_lock_opener(case_dir) as (ledger_file, opener):
                with mock.patch.object(v2, "_get_canonical_runs_dir", return_value=runs_dir), \
                     mock.patch.object(v2, "_open_canonical_ledger_fd", side_effect=opener), \
                     mock.patch.object(v2, "_load_canonical_train_data", return_value=_make_dataset(10)):
                    _, completed_v2_path = v2.execute_approved_v2(
                        code_sha=good_sha, static_approved=True, code_approved=True, max_workers=1
                    )
                v2_before = completed_v2_path.read_bytes()
                ledger_before = ledger_file.read_bytes()
                with self.assertRaises(cc.RunInvalid) as ctx_sha:
                    v2.validate_and_correlate_with_basis_v1(
                        completed_v2_path, basis_path, expected_v2_code_sha=good_sha
                    )
                self.assertIn("SHA-256 mismatch", str(ctx_sha.exception))
                self.assertEqual(completed_v2_path.read_bytes(), v2_before)
                self.assertEqual(ledger_file.read_bytes(), ledger_before)

            # 2) Valid correlation + expected_v2_bytes_sha match + X5 selected_candidate rejection
            with mock.patch.object(v2, "BASIS_V1_RESULT_BYTES_SHA256", basis_sha):
                out = v2.validate_and_correlate_with_basis_v1(
                    v2_path, basis_path, expected_v2_code_sha=good_sha, expected_v2_bytes_sha=v2_sha
                )
                self.assertEqual(out["independent_candidate_count"], 0)
                self.assertEqual(out["cluster_mode"], "none")
                self.assertEqual(out["reference_correlation"]["status_adv"], "ok")
                self.assertAlmostEqual(float(out["reference_correlation"]["adverse_only"]), 1.0, places=9)

                # X5 cell pointed to by selected_candidate MUST NOT be used as representative -> undetermined!
                x5_sel_obj = _build_corr_payload(
                    family=v2.FAMILY,
                    prereg_sha=v2.PREREG_SHA256_V2,
                    code_sha=good_sha,
                    daily_adv=vec_b,
                    daily_sig=vec_b,
                    selected=[24, 24],
                    discard=None,
                )
                x5_sel_obj["rows"][0]["x5_fail"] = True
                x5_sel_path = require_within_trading_data(case_dir / "v2_x5_sel.json")
                x5_sel_path.write_text(json.dumps(x5_sel_obj), encoding="utf-8")
                res_x5 = v2.validate_and_correlate_with_basis_v1(
                    x5_sel_path, basis_path, expected_v2_code_sha=good_sha
                )
                self.assertEqual(res_x5["independent_candidate_count"], 0)
                self.assertEqual(res_x5["cluster_mode"], "none")
                self.assertIsNone(res_x5["reference_correlation"]["adverse_only"])
                self.assertEqual(res_x5["reference_correlation"]["status_adv"], "undetermined")
                self.assertEqual(res_x5["reference_correlation"]["status_sig"], "undetermined")

                # Malformed daily_pnl vectors MUST yield undetermined with zero exceptions:
                # null, bool, NaN, Inf, 400-digit int (OverflowError), 5000-digit int (int_max_str_digits),
                # wrong length, zero variance
                bad_cases: list[tuple[str, str]] = [
                    ("null", json.dumps([None] + vec_b[1:])),
                    ("bool", json.dumps([True] + vec_b[1:])),
                    ("nan", "[NaN," + ",".join("0.0" for _ in range(cc.N_DAYS - 1)) + "]"),
                    ("inf", "[Infinity," + ",".join("0.0" for _ in range(cc.N_DAYS - 1)) + "]"),
                    ("huge_int_400", "[" + ("9" * 400) + "," + ",".join("0.0" for _ in range(cc.N_DAYS - 1)) + "]"),
                    ("huge_int_5000", "[" + ("9" * 5000) + "," + ",".join("0.0" for _ in range(cc.N_DAYS - 1)) + "]"),
                    ("wrong_len", json.dumps(vec_b[:-1])),
                    ("zero_var", json.dumps([0.0] * cc.N_DAYS)),
                ]
                for label, raw_vec_json in bad_cases:
                    raw_doc = (
                        '{"family":"' + v2.FAMILY
                        + '","prereg_sha256":"' + v2.PREREG_SHA256_V2
                        + '","code_sha256":"' + good_sha
                        + '","discard":"X2","selected_candidate":null,"rows":[{"setting":[24,24],'
                        + '"interior":true,"x5_fail":false,"base":{'
                        + '"adverse_only":{"cum_net":0.5,"daily_pnl":' + raw_vec_json + '},'
                        + '"signed_strict":{"cum_net":0.6,"daily_pnl":' + json.dumps(vec_b) + '}'
                        + '}}]}'
                    )
                    bad_v2_path = require_within_trading_data(case_dir / f"v2_{label}.json")
                    bad_v2_path.write_text(raw_doc, encoding="utf-8")
                    res_bad = v2.validate_and_correlate_with_basis_v1(
                        bad_v2_path, basis_path, expected_v2_code_sha=good_sha
                    )
                    corr = res_bad["reference_correlation"]
                    self.assertIsNone(corr["adverse_only"], msg=f"case={label}")
                    self.assertEqual(corr["status_adv"], "undetermined", msg=f"case={label}")
                    self.assertEqual(corr["status_sig"], "ok", msg=f"case={label}")
                    self.assertFalse(corr["independent_lt_0_5"], msg=f"case={label}")
        finally:
            if case_dir.exists():
                shutil.rmtree(case_dir)


if __name__ == "__main__":
    unittest.main()
