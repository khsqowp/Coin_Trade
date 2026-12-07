"""FX6 regression test suite for SA5-REG-1..6 and SA6 BA2 NPZ partial-read order.

Uses strictly synthetic / in-memory / temporary-cache inputs only:
  - 0 bytes of real market, holdout, or sealed data read
  - 0 strategy evaluation JSONs written
  - 0 increase to cells_counted_in_denominator
"""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ba2_adapters
import ba2_eval
import ba2_loaders
import ba2_registry
import ba2_smoke_run
import ba2_test_fx2_regressions as fx2_tests

END_MS = 1_699_228_800_000       # 2023-11-06T00:00:00Z
DAY_MS = 86_400_000
SEALED_MS = 1_780_272_000_000    # 2026-06-01T00:00:00Z
OCT31_MS = 1_698_710_400_000     # 2023-10-31T00:00:00Z


def _write_npz_and_meta(
    tdir: Path,
    name: str,
    arrays: dict[str, np.ndarray],
    meta: dict | str,
    *,
    meta_newline: str | None = None,
) -> tuple[Path, Path, str, int, str, int]:
    npz_path = tdir / f"{name}.npz"
    meta_path = tdir / f"{name}.meta.json"
    np.savez(npz_path, **arrays)
    if isinstance(meta, str):
        raw_meta = meta.replace("\n", meta_newline) if meta_newline else meta
        meta_bytes = raw_meta.encode("utf-8")
    else:
        meta_bytes = json.dumps(meta).encode("utf-8")
    meta_path.write_bytes(meta_bytes)
    npz_bytes = npz_path.read_bytes()
    return (
        npz_path,
        meta_path,
        sha256(npz_bytes).hexdigest(),
        len(npz_bytes),
        sha256(meta_bytes).hexdigest(),
        len(meta_bytes),
    )


def _write_dup_zip_npz(
    tdir: Path,
    name: str,
    closes: np.ndarray,
    first_idx: np.ndarray,
    second_idx: np.ndarray,
    meta: dict,
) -> tuple[Path, Path, str, int]:
    npz_path = tdir / f"{name}.npz"
    meta_path = tdir / f"{name}.meta.json"

    def _to_npy_bytes(arr: np.ndarray) -> bytes:
        buf = io.BytesIO()
        np.save(buf, arr, allow_pickle=False)
        return buf.getvalue()

    with zipfile.ZipFile(npz_path, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("closes.npy", _to_npy_bytes(closes))
        zf.writestr("index_ms.npy", _to_npy_bytes(first_idx))
        zf.writestr("index_ms.npy", _to_npy_bytes(second_idx))
    meta_path.write_bytes(json.dumps(meta).encode("utf-8"))
    raw = npz_path.read_bytes()
    return npz_path, meta_path, sha256(raw).hexdigest(), len(raw)


def _zip_member_data_range(npz_path: Path, member: str) -> tuple[int, int]:
    """Return exact [start, end) file byte offsets of a ZIP_STORED member's payload."""
    raw = npz_path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
        info = zf.getinfo(member)
        off = info.header_offset
        # Local file header: 30 bytes + fname_len + extra_len
        fname_len, extra_len = struct.unpack_from("<HH", raw, off + 26)
        data_start = off + 30 + fname_len + extra_len
        data_end = data_start + info.compress_size
        return data_start, data_end


class TestFX6SA5AndSA6Regressions(unittest.TestCase):
    # ------------------------------------------------------------------
    # SA5-REG-1: Daily-clock circular shift null resolves all 658 cells
    # without relaxing post-processing resolution or min-shifts gates.
    # ------------------------------------------------------------------
    def test_SA5_REG1_daily_clock_null_1095d_rebal_step2_passes_without_gate_relaxation(self) -> None:
        flat = fx2_tests._make_flat_coin_panel(n_days=1095, n_syms=4, price=100.0)
        opens_s = flat.opens.copy()
        closes_s = flat.closes.copy()
        days_533 = np.arange(30, 1095, 2, dtype=int)
        targets_533 = np.zeros((len(days_533), 4), dtype=float)
        rng_a = np.random.default_rng(77)
        sig = rng_a.choice([-1.0, 1.0], size=len(days_533))
        targets_533[:, 0] = 0.5 * sig
        targets_533[:, 1] = -0.5 * sig
        for k, d in enumerate(days_533):
            fill_d = int(d) + 1
            if fill_d + 1 < len(closes_s):
                r = 0.015 * sig[k]
                closes_s[fill_d:, 0] *= (1.0 + r)
                opens_s[fill_d + 1 :, 0] *= (1.0 + r)
                closes_s[fill_d:, 1] *= (1.0 - r)
                opens_s[fill_d + 1 :, 1] *= (1.0 - r)
        p_alpha = replace(
            flat,
            opens=opens_s,
            closes=closes_s,
            mark_opens=opens_s.copy(),
            mark_closes=closes_s.copy(),
        )
        obs = ba2_eval.simulate_coin_weights(p_alpha, days_533, targets_533, fee=0.0006, lag=1)
        null = ba2_eval.circular_shift_null_coin(
            p_alpha, days_533, targets_533, fee=0.0006, lag=1, n_shifts=1000, seed=7
        )
        # Daily signal clock gives 1094 - 30 - 1 = 1063 unique shifts >= 1000!
        self.assertGreaterEqual(null["n_unique_possible_shifts"], 1000)
        self.assertEqual(null["n_unique_sampled_shifts"], 1000)
        self.assertAlmostEqual(null["min_achievable_p"], 1.0 / 1001.0, places=12)
        self.assertFalse(null["null_resolution_warning"])
        self.assertLessEqual(null["emp_p_net"], 0.01)
        self.assertLessEqual(null["emp_p_sharpe"], 0.01)

        rec = {
            "market": "coin",
            "universe_mode": "with_delisted",
            "status": "OK",
            "counts_in_denominator": True,
            "metrics": {**obs["metrics"], "max_year_log_share": 0.40},
            "benchmarks": {"beats_static_benchmark": True},
            "oos_checks": {"time_oos_pass": True, "symbol_oos_pass": True, "concentration_pass": True},
            "null_stats": null,
            "stress_retention": {"stress_pass": True},
        }
        ba2_smoke_run.apply_batch_post_processing([rec])
        pp = rec["post_processing"]
        self.assertTrue(pp["null_min_shifts_pass"])
        self.assertTrue(pp["null_resolution_pass"])
        self.assertTrue(pp["null_pass"])
        self.assertTrue(pp["passes_adjusted_gate"])

    def test_SA5_REG1_us_rebal_step21_and_all_658_grid_cells_pass_resolution_gate(self) -> None:
        # 1. Verify US circular_shift_null_us on >= 1300 sessions with rebal_step=21
        us_syn = fx2_tests._make_synthetic_us_panel(n_sessions=1300, seed=11)
        spec_u = ba2_registry.get_plugin("ba2_us_cross_asset_mom")
        days_u = np.arange(spec_u.warmup, us_syn.n_complete - 2, 21, dtype=int)
        w_u = spec_u.weights_fn(us_syn, days_u, spec_u.default_params)
        null_u = ba2_eval.circular_shift_null_us(
            us_syn, days_u, w_u, fee=ba2_eval.US_BASE_FEE, lag=1, n_shifts=1000, seed=7
        )
        # Active daily clock: 1298 - 253 = 1045 -> 1044 unique shifts >= 1000
        self.assertGreaterEqual(null_u["n_unique_possible_shifts"], 1000)
        self.assertEqual(null_u["n_unique_sampled_shifts"], 1000)
        self.assertFalse(null_u["null_resolution_warning"])
        self.assertAlmostEqual(null_u["min_achievable_p"], 1.0 / 1001.0, places=12)

        # 2. Verify ALL 658 declared BA2 cells on real TRAIN lengths (Coin 1095d, US 3400d)
        # satisfy the exact daily-clock resolution & apply_batch_post_processing gate.
        total = 0
        passed_resolution = 0
        passed_post_null = 0
        for spec in ba2_registry.list_plugins():
            for params in spec.iter_param_dicts():
                total += 1
                step = int(spec.step_fn(params))
                if spec.market == "coin":
                    days = np.arange(spec.warmup, 1095, step, dtype=int)
                    final_bar = 1095
                else:
                    days = np.arange(spec.warmup, 3400 - 2, step, dtype=int)
                    final_bar = 3400 - 1
                info = ba2_eval.compute_circular_null_resolution(days, final_bar=final_bar, lag=1, n_shifts=1000)
                if not info["null_resolution_warning"] and info["n_unique_possible_shifts"] >= 1000:
                    passed_resolution += 1
                rec = {
                    "market": spec.market,
                    "universe_mode": "with_delisted" if spec.market == "coin" else "survivor_only",
                    "status": "OK",
                    "counts_in_denominator": True,
                    "metrics": {"sharpe": 3.0, "n_obs": 1000, "skew": 0.0, "ex_kurt": 0.0, "max_year_log_share": 0.45},
                    "benchmarks": {"beats_static_benchmark": True},
                    "oos_checks": {"time_oos_pass": True, "symbol_oos_pass": True, "concentration_pass": True},
                    "null_stats": {
                        "n_shifts": info["n_shifts_evaluated"],
                        "n_shifts_requested": 1000,
                        "n_unique_possible_shifts": info["n_unique_possible_shifts"],
                        "n_unique_sampled_shifts": info["n_unique_sampled_shifts"],
                        "min_achievable_p": info["min_achievable_p"],
                        "null_resolution_warning": info["null_resolution_warning"],
                        "null_skipped": False,
                        "emp_p_sharpe": info["min_achievable_p"],
                        "emp_p_net": info["min_achievable_p"],
                    },
                    "stress_retention": {"stress_pass": True},
                }
                ba2_smoke_run.apply_batch_post_processing([rec])
                if rec["post_processing"]["null_resolution_pass"] and rec["post_processing"]["null_pass"]:
                    passed_post_null += 1
        self.assertEqual(total, 658)
        self.assertEqual(passed_resolution, 658)
        self.assertEqual(passed_post_null, 658)

    def test_SA5_REG1_short_panel_still_warns_and_fails_post_processing_gate(self) -> None:
        # Tiny 5-day panel with 3 rebalance days [1, 2, 3]: span = 4 - 1 = 3 -> only 2 unique shifts
        flat5 = fx2_tests._make_flat_coin_panel(n_days=5, n_syms=2, price=100.0)
        opens = flat5.opens.copy()
        closes = flat5.closes.copy()
        closes[2:, 0] = 150.0
        opens[3:, 0] = 150.0
        p5 = replace(flat5, opens=opens, closes=closes, mark_opens=opens.copy(), mark_closes=closes.copy())
        days = np.array([1, 2, 3], dtype=int)
        targets = np.array([[1.0, 0.0], [0.0, 0.0], [0.0, 0.0]], dtype=float)
        null = ba2_eval.circular_shift_null_coin(p5, days, targets, fee=0.0, lag=1, n_shifts=1000, seed=7)
        self.assertEqual(null["n_unique_possible_shifts"], 2)
        self.assertEqual(null["n_unique_sampled_shifts"], 2)
        self.assertAlmostEqual(null["min_achievable_p"], 1.0 / 3.0, places=12)
        self.assertTrue(null["null_resolution_warning"])
        self.assertGreaterEqual(null["emp_p_net"], 1.0 / 3.0 - 1e-12)
        self.assertGreaterEqual(null["emp_p_sharpe"], 1.0 / 3.0 - 1e-12)

        # Forged null_resolution_warning=False with low n_unique_sampled MUST still fail closed!
        forged_rec = {
            "market": "coin",
            "universe_mode": "with_delisted",
            "status": "OK",
            "counts_in_denominator": True,
            "metrics": {"sharpe": 3.0, "n_obs": 1000, "skew": 0.0, "ex_kurt": 0.0, "max_year_log_share": 0.45},
            "benchmarks": {"beats_static_benchmark": True},
            "oos_checks": {"time_oos_pass": True, "symbol_oos_pass": True, "concentration_pass": True},
            "null_stats": {
                "n_shifts": 1000,
                "n_unique_possible_shifts": 50,
                "n_unique_sampled_shifts": 50,
                "min_achievable_p": 1.0 / 51.0,
                "null_resolution_warning": False,  # forged!
                "null_skipped": False,
                "emp_p_sharpe": 1.0 / 51.0,
                "emp_p_net": 1.0 / 51.0,
            },
            "stress_retention": {"stress_pass": True},
        }
        ba2_smoke_run.apply_batch_post_processing([forged_rec])
        self.assertFalse(forged_rec["post_processing"]["null_resolution_pass"])
        self.assertFalse(forged_rec["post_processing"]["passes_adjusted_gate"])

    def test_SA5_REG1_daily_clock_zero_shift_exact_parity_coin_and_us(self) -> None:
        # Coin: shift=0 on daily-clock batch simulator MUST match simulate_coin_weights to < 1e-12
        syn_c = ba2_loaders.make_synthetic_coin_panel(
            n_days=200, n_survivors=8, n_delisted=2, seed=29, mode="with_delisted"
        )
        spec_c = ba2_registry.get_plugin("ba2_coin_momentum")
        days_c = np.arange(spec_c.warmup, syn_c.n_complete, 7, dtype=int)
        w_c = spec_c.weights_fn(syn_c, days_c, spec_c.default_params)
        obs_c = ba2_eval.simulate_coin_weights(syn_c, days_c, w_c, fee=ba2_eval.COIN_BASE_FEE, lag=1, haircut=0.25)
        res_c = ba2_eval.compute_circular_null_resolution(days_c, final_bar=len(syn_c.opens) - 1, lag=1, n_shifts=100)
        act_c = (days_c >= 0) & (days_c < int(res_c["end_day"]))
        ev_c = ba2_eval._build_daily_clock_shift_events(
            days_c[act_c], first=int(res_c["first_day"]), span=int(res_c["span_days"]), lag=1, shifts=np.array([0])
        )
        nav_c, fail_c = ba2_eval._simulate_coin_batch(
            syn_c, days_c[act_c], None, fee=ba2_eval.COIN_BASE_FEE, lag=1, haircut=0.25,
            day_events=ev_c, base_targets=w_c[act_c], n_paths_override=1,
        )
        self.assertFalse(bool(fail_c[0]))
        self.assertTrue(np.allclose(nav_c[:, 0], obs_c["nav"], atol=1e-12, rtol=0.0))

        # US ETF: shift=0 on daily-clock batch simulator MUST match simulate_us_weights to < 1e-12
        syn_u = fx2_tests._make_synthetic_us_panel(n_sessions=500, seed=17)
        spec_u = ba2_registry.get_plugin("ba2_us_cross_asset_mom")
        days_u = np.arange(spec_u.warmup, syn_u.n_complete - 2, 21, dtype=int)
        w_u = spec_u.weights_fn(syn_u, days_u, spec_u.default_params)
        obs_u = ba2_eval.simulate_us_weights(syn_u, days_u, w_u, fee=ba2_eval.US_BASE_FEE, lag=1)
        res_u = ba2_eval.compute_circular_null_resolution(days_u, final_bar=syn_u.n_complete - 1, lag=1, n_shifts=100)
        act_u = (days_u >= 0) & (days_u < int(res_u["end_day"]))
        ev_u = ba2_eval._build_daily_clock_shift_events(
            days_u[act_u], first=int(res_u["first_day"]), span=int(res_u["span_days"]), lag=1, shifts=np.array([0])
        )
        nav_u, fail_u = ba2_eval._simulate_us_batch(
            syn_u, days_u[act_u], None, fee=ba2_eval.US_BASE_FEE, lag=1,
            day_events=ev_u, base_targets=w_u[act_u], n_paths_override=1,
        )
        self.assertFalse(bool(fail_u[0]))
        self.assertTrue(np.allclose(nav_u[:, 0], obs_u["nav"], atol=1e-12, rtol=0.0))

    # ------------------------------------------------------------------
    # SA6 BA2: Partial read of date-axis member BEFORE full NPZ read
    # and BEFORE reading any price payload bytes.
    # ------------------------------------------------------------------
    def test_SA6_holdout_and_sealed_npz_rejected_before_full_read_or_price_bytes(self) -> None:
        root = ba2_loaders.trading_data_root()
        n_rows = 200
        big_closes = np.linspace(1.0, 2.0, n_rows * 200, dtype=np.float64).reshape(n_rows, 200)
        base_idx = END_MS - np.arange(n_rows - 1, -1, -1, dtype=np.int64) * DAY_MS

        with tempfile.TemporaryDirectory(dir=root / "cache") as tmpdir:
            tdir = Path(tmpdir)
            for label, bad_last_ms, expected_word in (
                ("holdout_20231107", END_MS + DAY_MS, "Holdout"),
                ("sealed_20260601", SEALED_MS, "Sealed"),
            ):
                bad_idx = base_idx.copy()
                bad_idx[-1] = bad_last_ms
                npz_p, meta_p, sha, sz, msha, msz = _write_npz_and_meta(
                    tdir, label, {"closes": big_closes, "index_ms": bad_idx}, {"last_open_ms": END_MS}
                )
                price_start, price_end = _zip_member_data_range(npz_p, "closes.npy")
                self.assertGreater(price_end - price_start, 300_000)

                read_intervals: list[tuple[int, int]] = []
                read_bytes_calls: list[Path] = []
                real_read_bytes = Path.read_bytes
                real_path_open = Path.open

                class _TrackedReader:
                    def __init__(self, inner: io.BufferedReader) -> None:
                        self._inner = inner

                    def read(self, size: int = -1) -> bytes:
                        pos = self._inner.tell()
                        chunk = self._inner.read(size)
                        if chunk:
                            read_intervals.append((pos, pos + len(chunk)))
                        return chunk

                    def readinto(self, b) -> int:
                        pos = self._inner.tell()
                        n = self._inner.readinto(b)
                        if n:
                            read_intervals.append((pos, pos + n))
                        return n

                    def seek(self, offset: int, whence: int = 0) -> int:
                        return self._inner.seek(offset, whence)

                    def tell(self) -> int:
                        return self._inner.tell()

                    def fileno(self) -> int:
                        return self._inner.fileno()

                    def seekable(self) -> bool:
                        return self._inner.seekable()

                    def readable(self) -> bool:
                        return self._inner.readable()

                    def close(self) -> None:
                        self._inner.close()

                    def __enter__(self) -> "_TrackedReader":
                        return self

                    def __exit__(self, *exc) -> None:
                        self._inner.close()

                def tracked_read_bytes(p: Path) -> bytes:
                    if p.resolve() == npz_p.resolve():
                        read_bytes_calls.append(p)
                    return real_read_bytes(p)

                def tracked_path_open(p: Path, mode: str = "r", *args, **kwargs):
                    fh = real_path_open(p, mode, *args, **kwargs)
                    if p.resolve() == npz_p.resolve() and "b" in mode:
                        return _TrackedReader(fh)
                    return fh

                with (
                    mock.patch("numpy.load", side_effect=AssertionError("np.load must NOT run")),
                    mock.patch.object(Path, "read_bytes", autospec=True, side_effect=tracked_read_bytes),
                    mock.patch.object(Path, "open", autospec=True, side_effect=tracked_path_open),
                ):
                    with self.assertRaises(ValueError) as ctx:
                        ba2_loaders.verify_and_capture_npz(
                            npz_path=npz_p,
                            meta_path=meta_p,
                            expected_sha=sha,
                            expected_size=sz,
                            expected_meta_sha=msha,
                            expected_meta_size=msz,
                            expected_rows=n_rows,
                            index_members=("index_ms.npy",),
                        )
                self.assertIn(expected_word, str(ctx.exception))
                # Path.read_bytes MUST NOT have been called on the holdout/sealed NPZ
                self.assertEqual(read_bytes_calls, [], f"{label}: full Path.read_bytes was called before rejection")
                # Total bytes read MUST be tiny (<< full 320KB archive)
                total_read = sum(hi - lo for lo, hi in read_intervals)
                self.assertGreater(total_read, 0, "Expected tracked partial reads on NPZ handle")
                self.assertLess(total_read, sz // 10, f"{label}: read {total_read}B of {sz}B before rejection")
                # ZERO bytes overlapping closes.npy payload byte range may have been read!
                overlaps = [
                    (lo, hi) for lo, hi in read_intervals if lo < price_end and hi > price_start
                ]
                self.assertEqual(
                    overlaps,
                    [],
                    f"{label}: price member byte range [{price_start},{price_end}) was read: {overlaps}",
                )

    # ------------------------------------------------------------------
    # SA5-REG-2: Pre-load NPZ structural & boundary gaps (P18a..P18e, P18j)
    # ------------------------------------------------------------------
    def test_SA5_REG2_preload_npz_structural_and_boundary_gaps_blocked(self) -> None:
        root = ba2_loaders.trading_data_root()
        closes = np.ones((3, 2), dtype=float)
        valid_idx = np.array([END_MS - 2 * DAY_MS, END_MS - DAY_MS, END_MS], dtype=np.int64)
        holdout_idx = np.array([END_MS - DAY_MS, END_MS, END_MS + DAY_MS], dtype=np.int64)

        with tempfile.TemporaryDirectory(dir=root / "cache") as tmpdir:
            tdir = Path(tmpdir)

            # P18a: Duplicate ZIP entry (first holdout, second valid) -> REJECT
            p_dup, m_dup, s_dup, sz_dup = _write_dup_zip_npz(
                tdir, "p18a", closes, holdout_idx, valid_idx, {"last_open_ms": END_MS}
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_and_capture_npz(
                    npz_path=p_dup, meta_path=m_dup, expected_sha=s_dup, expected_size=sz_dup,
                    expected_rows=3, index_members=("index_ms.npy",),
                )

            # P18b: required_members opens.npy has 10 rows vs closes.npy 3 rows -> REJECT
            p_row, m_row, s_row, sz_row, _, _ = _write_npz_and_meta(
                tdir, "p18b",
                {"closes": closes, "opens": np.ones((10, 2), dtype=float), "index_ms": valid_idx},
                {"last_open_ms": END_MS},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_and_capture_npz(
                    npz_path=p_row, meta_path=m_row, expected_sha=s_row, expected_size=sz_row,
                    expected_rows=3, required_members=("opens.npy",), index_members=("index_ms.npy",),
                )

            # P18c: required_members opens.npy has 0 columns (3, 0) -> REJECT
            p_zcol, m_zcol, s_zcol, sz_zcol, _, _ = _write_npz_and_meta(
                tdir, "p18c",
                {"closes": closes, "opens": np.ones((3, 0), dtype=float), "index_ms": valid_idx},
                {"last_open_ms": END_MS},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_and_capture_npz(
                    npz_path=p_zcol, meta_path=m_zcol, expected_sha=s_zcol, expected_size=sz_zcol,
                    expected_rows=3, required_members=("opens.npy",), index_members=("index_ms.npy",),
                )

            # P18d: Tightened cutoff_ms=2023-10-31 vs meta.last_price_date="2023-11-06" -> REJECT
            p_tc, m_tc, s_tc, sz_tc, _, _ = _write_npz_and_meta(
                tdir, "p18d", {"closes": closes}, {"last_price_date": "2023-11-06"}
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_and_capture_npz(
                    npz_path=p_tc, meta_path=m_tc, expected_sha=s_tc, expected_size=sz_tc,
                    cutoff_ms=OCT31_MS, expected_rows=3,
                )

            # P18e: Unlisted index_ms.npy with 2023-11-07 holdout when index_members=() -> REJECT
            p_unl, m_unl, s_unl, sz_unl, _, _ = _write_npz_and_meta(
                tdir, "p18e", {"closes": closes, "index_ms": holdout_idx}, {"last_open_ms": END_MS}
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_and_capture_npz(
                    npz_path=p_unl, meta_path=m_unl, expected_sha=s_unl, expected_size=sz_unl,
                    expected_rows=3, index_members=(),
                )

            # P18j: object-dtype closes.npy -> REJECT pre-load
            p_obj, m_obj, s_obj, sz_obj, _, _ = _write_npz_and_meta(
                tdir, "p18j",
                {"closes": np.array([["a", "b"], ["c", "d"], ["e", "f"]], dtype=object), "index_ms": valid_idx},
                {"last_open_ms": END_MS},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_and_capture_npz(
                    npz_path=p_obj, meta_path=m_obj, expected_sha=s_obj, expected_size=sz_obj,
                    expected_rows=3, index_members=("index_ms.npy",),
                )

            # Multi-family valid archive (like D1: spot has 5 rows, um has 3 rows, each matching own index) -> ACCEPT
            spot_idx = END_MS - np.arange(4, -1, -1, dtype=np.int64) * DAY_MS
            p_mf, m_mf, s_mf, sz_mf, ms_mf, msz_mf = _write_npz_and_meta(
                tdir,
                "valid_multifamily",
                {
                    "um_opens": np.ones((3, 2), dtype=float),
                    "um_closes": np.ones((3, 2), dtype=float),
                    "um_index_ms": valid_idx,
                    "spot_opens": np.ones((5, 2), dtype=float),
                    "spot_closes": np.ones((5, 2), dtype=float),
                    "spot_index_ms": spot_idx,
                },
                {"last_open_ms": END_MS},
            )
            verified_mf = ba2_loaders.verify_and_capture_npz(
                npz_path=p_mf,
                meta_path=m_mf,
                expected_sha=s_mf,
                expected_size=sz_mf,
                expected_meta_sha=ms_mf,
                expected_meta_size=msz_mf,
                expected_rows=3,
                shape_member="um_closes.npy",
                required_members=("um_opens.npy", "um_closes.npy", "spot_opens.npy", "spot_closes.npy"),
                index_members=("um_index_ms.npy", "spot_index_ms.npy"),
                index_shape_map={"um_index_ms.npy": "um_closes.npy", "spot_index_ms.npy": "spot_closes.npy"},
            )
            self.assertEqual(verified_mf.max_ms, END_MS)

    # ------------------------------------------------------------------
    # SA5-REG-3: assert_train_dates_coin & assert_train_dates_us reject NaT
    # ------------------------------------------------------------------
    def test_SA5_REG3_assert_train_dates_rejects_nat(self) -> None:
        with self.assertRaises(ValueError):
            ba2_loaders.assert_train_dates_coin(pd.DatetimeIndex([pd.NaT], tz="UTC"))
        with self.assertRaises(ValueError):
            ba2_loaders.assert_train_dates_coin(
                pd.DatetimeIndex([pd.Timestamp("2023-01-01", tz="UTC"), pd.NaT])
            )
        with self.assertRaises(ValueError):
            ba2_loaders.assert_train_dates_us(pd.DatetimeIndex([pd.NaT]))
        with self.assertRaises(ValueError):
            ba2_loaders.assert_train_dates_us(
                pd.DatetimeIndex([pd.Timestamp("2018-01-02"), pd.NaT])
            )

    # ------------------------------------------------------------------
    # SA5-REG-4: evaluate_cell_safe captures missing/None params, bad cost_mult,
    # and emits allow_nan=False JSON-safe denominator records.
    # ------------------------------------------------------------------
    def test_SA5_REG4_evaluate_cell_safe_captures_all_bad_inputs_json_safely(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=120, n_survivors=8, n_delisted=2, seed=13, mode="with_delisted", min_qvol_usd=1_000_000.0
        )
        spec = ba2_registry.get_plugin("ba2_coin_momentum")
        valid_cell = ba2_registry.make_cell_spec(
            market="coin", plugin=spec.name, universe_mode="with_delisted",
            params=spec.default_params, min_qvol_usd=syn.min_qvol_usd,
        )

        # 1. Missing params -> pre_validation ERROR, counted in denominator
        c_empty = ba2_registry.make_cell_spec(
            market="coin", plugin=spec.name, universe_mode="with_delisted",
            params={}, min_qvol_usd=syn.min_qvol_usd,
        )
        r_empty = ba2_eval.evaluate_cell_safe(c_empty, syn, n_null_shifts=10)
        self.assertEqual(r_empty["status"], "ERROR")
        self.assertEqual(r_empty["error_stage"], "pre_validation")
        self.assertTrue(r_empty["counts_in_denominator"])
        json.dumps(r_empty, allow_nan=False)

        # 2. None param value -> pre_validation ERROR, counted in denominator
        c_none = ba2_registry.make_cell_spec(
            market="coin", plugin=spec.name, universe_mode="with_delisted",
            params={"lb": 28, "skip": 1, "k": 5, "rebal_step": None}, min_qvol_usd=syn.min_qvol_usd,
        )
        r_none = ba2_eval.evaluate_cell_safe(c_none, syn, n_null_shifts=10)
        self.assertEqual(r_none["status"], "ERROR")
        self.assertEqual(r_none["error_stage"], "pre_validation")
        self.assertTrue(r_none["counts_in_denominator"])
        json.dumps(r_none, allow_nan=False)

        # 3. Non-numeric cost_mult string -> pre_validation ERROR, counted in denominator
        c_bad_cost = replace(valid_cell, cost_mult="bad")  # type: ignore[arg-type]
        r_bad = ba2_eval.evaluate_cell_safe(c_bad_cost, syn, n_null_shifts=10)
        self.assertEqual(r_bad["status"], "ERROR")
        self.assertEqual(r_bad["error_stage"], "pre_validation")
        self.assertTrue(r_bad["counts_in_denominator"])
        json.dumps(r_bad, allow_nan=False)

        # 4. NaN cost_mult -> ERROR record MUST serialize cleanly with allow_nan=False
        c_nan_cost = replace(valid_cell, cost_mult=float("nan"))
        r_nan = ba2_eval.evaluate_cell_safe(c_nan_cost, syn, n_null_shifts=10)
        self.assertEqual(r_nan["status"], "ERROR")
        self.assertTrue(r_nan["counts_in_denominator"])
        json.dumps(r_nan, allow_nan=False)

    # ------------------------------------------------------------------
    # SA5-REG-5 & SA5-REG-6: CRLF meta raw-byte pin, NaN fee/haircut,
    # bool in evaluate_cell_with_stress, leading-space train_end in evaluate_ba1_cell
    # ------------------------------------------------------------------
    def test_SA5_REG5_and_REG6_crlf_meta_nan_fee_bool_stress_and_ba1_train_end(self) -> None:
        root = ba2_loaders.trading_data_root()
        closes = np.ones((3, 2), dtype=float)
        valid_idx = np.array([END_MS - 2 * DAY_MS, END_MS - DAY_MS, END_MS], dtype=np.int64)
        with tempfile.TemporaryDirectory(dir=root / "cache") as tmpdir:
            tdir = Path(tmpdir)
            p, m, s, sz, ms, msz = _write_npz_and_meta(
                tdir,
                "p18h_crlf",
                {"closes": closes, "index_ms": valid_idx},
                '{\n  "last_open_ms": 1699228800000\n}\n',
                meta_newline="\r\n",
            )
            verified = ba2_loaders.verify_and_capture_npz(
                npz_path=p, meta_path=m, expected_sha=s, expected_size=sz,
                expected_meta_sha=ms, expected_meta_size=msz, expected_rows=3,
                index_members=("index_ms.npy",),
            )
            self.assertEqual(verified.max_ms, END_MS)

        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=120, n_survivors=8, n_delisted=2, seed=13, mode="with_delisted", min_qvol_usd=1_000_000.0
        )
        # NaN fee & haircut MUST be rejected
        with self.assertRaises(ValueError):
            ba2_eval.simulate_coin_weights(syn, np.array([65]), np.zeros((1, syn.n_symbols)), fee=float("nan"))
        with self.assertRaises(ValueError):
            ba2_eval.simulate_coin_weights(syn, np.array([65]), np.zeros((1, syn.n_symbols)), haircut=float("nan"))

        # Bool base_cell in evaluate_cell_with_stress MUST be rejected
        spec = ba2_registry.get_plugin("ba2_coin_momentum")
        valid_cell = ba2_registry.make_cell_spec(
            market="coin", plugin=spec.name, universe_mode="with_delisted",
            params=spec.default_params, min_qvol_usd=syn.min_qvol_usd,
        )
        with self.assertRaises((TypeError, ValueError)):
            ba2_eval.evaluate_cell_with_stress(
                replace(valid_cell, cost_mult=True, lag=True),  # type: ignore[arg-type]
                syn,
                n_null_shifts=10,
                run_oos_checks=False,
            )

        # Leading-space sealed train_end in evaluate_ba1_cell MUST be rejected
        compat = ba2_adapters.ba2_coin_panel_to_ba1_panel(syn)
        with self.assertRaises(ValueError):
            ba2_adapters.evaluate_ba1_cell(
                compat,
                {
                    "market": "crypto",
                    "train_end": " 2026-06-01",
                    "family": spec.name,
                    "params": dict(spec.default_params),
                    "cost": 1.0,
                    "delay": 0,
                    "mode": "with_delisted",
                },
                null_draws=10,
            )


if __name__ == "__main__":
    unittest.main()
