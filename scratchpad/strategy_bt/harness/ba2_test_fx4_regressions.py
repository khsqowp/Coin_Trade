"""FX4 regression and boundary-bypass test suite for SA4 & SA3 BA2 findings.

Uses strictly synthetic / in-memory / temporary-cache inputs only:
  - 0 bytes of holdout/sealed market data read
  - 0 strategy evaluation JSONs written
  - 0 increase to cells_counted_in_denominator
"""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ba1_panel
import ba2_adapters
import ba2_eval
import ba2_loaders
import ba2_plugins_coin
import ba2_registry
import ba2_smoke_run
import ba2_test_fx2_regressions as fx2_tests


def _write_synth_npz_and_meta(
    tdir: Path,
    name: str,
    arrays: dict[str, np.ndarray],
    meta: dict,
) -> tuple[Path, Path, str, int]:
    npz_path = tdir / f"{name}.npz"
    meta_path = tdir / f"{name}.meta.json"
    np.savez(npz_path, **arrays)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    raw = npz_path.read_bytes()
    return npz_path, meta_path, sha256(raw).hexdigest(), len(raw)


class TestFX4SA4AndSA3Regressions(unittest.TestCase):
    # ------------------------------------------------------------------
    # SA4-1a: Coin cutoff ms unit constants & boundary bypass attempts
    # ------------------------------------------------------------------
    def test_SA4_1a_cutoff_constants_are_exact_epoch_milliseconds(self) -> None:
        self.assertEqual(ba2_loaders.COIN_TRAIN_CUTOFF_MS, 1_699_228_800_000)
        self.assertEqual(ba2_loaders.SEALED_START_MS, 1_780_272_000_000)

    def test_SA4_1a_boundary_bypass_synthetic_npz_post_cutoff_and_sealed_rejected(self) -> None:
        root = ba2_loaders.trading_data_root()
        end_ms = 1_699_228_800_000  # 2023-11-06T00:00:00Z in exact ms
        day_ms = 86_400_000
        sealed_ms = 1_780_272_000_000  # 2026-06-01T00:00:00Z in exact ms
        closes = np.ones((3, 2), dtype=float)

        with tempfile.TemporaryDirectory(dir=root / "cache") as tmpdir:
            tdir = Path(tmpdir)

            # 1. Valid TRAIN boundary <= 2023-11-06 -> MUST PASS
            ok_npz, ok_meta, ok_sha, ok_sz = _write_synth_npz_and_meta(
                tdir,
                "valid_train",
                {"closes": closes, "index_ms": np.array([end_ms - 2 * day_ms, end_ms - day_ms, end_ms], dtype=np.int64)},
                {"last_open_ms": end_ms},
            )
            with mock.patch("numpy.load", side_effect=AssertionError("np.load must not run during pre-load check")):
                info = ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=ok_npz,
                    meta_path=ok_meta,
                    expected_sha=ok_sha,
                    expected_size=ok_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )
            self.assertEqual(info["max_ms"], end_ms)

            # 2. Boundary bypass: 2023-11-07 date in index_ms (with matching size & SHA!) -> REJECTED
            fut_npz, fut_meta, fut_sha, fut_sz = _write_synth_npz_and_meta(
                tdir,
                "future_20231107",
                {"closes": closes, "index_ms": np.array([end_ms - day_ms, end_ms, end_ms + day_ms], dtype=np.int64)},
                {"last_open_ms": end_ms},
            )
            with mock.patch("numpy.load", side_effect=AssertionError("np.load must not run")):
                with self.assertRaises(ValueError):
                    ba2_loaders.verify_npz_boundary_pre_load(
                        npz_path=fut_npz,
                        meta_path=fut_meta,
                        expected_sha=fut_sha,
                        expected_size=fut_sz,
                        expected_rows=3,
                        index_members=("index_ms.npy",),
                    )

            # 3. Boundary bypass: 2026-06-01 sealed metadata with valid TRAIN index -> REJECTED
            seal_meta_npz, seal_meta_p, sm_sha, sm_sz = _write_synth_npz_and_meta(
                tdir,
                "sealed_meta_20260601",
                {"closes": closes, "index_ms": np.array([end_ms - 2 * day_ms, end_ms - day_ms, end_ms], dtype=np.int64)},
                {"last_open_ms": sealed_ms},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=seal_meta_npz,
                    meta_path=seal_meta_p,
                    expected_sha=sm_sha,
                    expected_size=sm_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )

            # 4. Boundary bypass: 2026-06-01 date in index_ms -> REJECTED
            seal_idx_npz, seal_idx_p, si_sha, si_sz = _write_synth_npz_and_meta(
                tdir,
                "sealed_idx_20260601",
                {"closes": closes, "index_ms": np.array([end_ms - day_ms, end_ms, sealed_ms], dtype=np.int64)},
                {"last_open_ms": end_ms},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=seal_idx_npz,
                    meta_path=seal_idx_p,
                    expected_sha=si_sha,
                    expected_size=si_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )

            # 5. Unit bypass: epoch seconds (2023-11-07 in seconds = 1_699_315_200 < cutoff_ms!) -> REJECTED
            sec_npz, sec_meta, sec_sha, sec_sz = _write_synth_npz_and_meta(
                tdir,
                "seconds_unit_bypass",
                {"closes": closes, "index_ms": np.array([1_699_142_400, 1_699_228_800, 1_699_315_200], dtype=np.int64)},
                {"last_open_ms": end_ms},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=sec_npz,
                    meta_path=sec_meta,
                    expected_sha=sec_sha,
                    expected_size=sec_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )

            # 6. Unit bypass: nanoseconds passed as cutoff_ms -> REJECTED
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=ok_npz,
                    meta_path=ok_meta,
                    expected_sha=ok_sha,
                    expected_size=ok_sz,
                    expected_rows=3,
                    cutoff_ms=end_ms * 1_000_000,
                    index_members=("index_ms.npy",),
                )

            # 7. Weakened cutoff_ms above project hard cap -> REJECTED
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=ok_npz,
                    meta_path=ok_meta,
                    expected_sha=ok_sha,
                    expected_size=ok_sz,
                    expected_rows=3,
                    cutoff_ms=end_ms + day_ms,
                    index_members=("index_ms.npy",),
                )

    # ------------------------------------------------------------------
    # SA4-1b: Missing price member, length mismatch, reverse & duplicate date axis
    # ------------------------------------------------------------------
    def test_SA4_1b_npz_structural_integrity_price_member_length_monotonic_unique(self) -> None:
        root = ba2_loaders.trading_data_root()
        end_ms = 1_699_228_800_000
        closes = np.ones((3, 2), dtype=float)

        with tempfile.TemporaryDirectory(dir=root / "cache") as tmpdir:
            tdir = Path(tmpdir)

            # 1. Missing required price member closes.npy -> REJECTED
            mp_npz, mp_meta, mp_sha, mp_sz = _write_synth_npz_and_meta(
                tdir,
                "missing_closes",
                {"index_ms": np.array([end_ms - 2, end_ms - 1, end_ms], dtype=np.int64)},
                {"last_open_ms": end_ms},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=mp_npz,
                    meta_path=mp_meta,
                    expected_sha=mp_sha,
                    expected_size=mp_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )

            # 2. Length mismatch: 3-row closes vs 1-row index_ms -> REJECTED
            sh_npz, sh_meta, sh_sha, sh_sz = _write_synth_npz_and_meta(
                tdir,
                "short_index",
                {"closes": closes, "index_ms": np.array([end_ms], dtype=np.int64)},
                {"last_open_ms": end_ms},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=sh_npz,
                    meta_path=sh_meta,
                    expected_sha=sh_sha,
                    expected_size=sh_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )

            # 3. Reverse-ordered date axis -> REJECTED
            rev_npz, rev_meta, rev_sha, rev_sz = _write_synth_npz_and_meta(
                tdir,
                "reverse_index",
                {"closes": closes, "index_ms": np.array([end_ms, end_ms - 1, end_ms - 2], dtype=np.int64)},
                {"last_open_ms": end_ms},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=rev_npz,
                    meta_path=rev_meta,
                    expected_sha=rev_sha,
                    expected_size=rev_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )

            # 4. Duplicate date axis -> REJECTED
            dup_npz, dup_meta, dup_sha, dup_sz = _write_synth_npz_and_meta(
                tdir,
                "dup_index",
                {"closes": closes, "index_ms": np.array([end_ms - 2, end_ms - 2, end_ms], dtype=np.int64)},
                {"last_open_ms": end_ms},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=dup_npz,
                    meta_path=dup_meta,
                    expected_sha=dup_sha,
                    expected_size=dup_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )

            # 5. Unordered + duplicate [end, end-2, end-2] (SA4 exact case) -> REJECTED
            un_npz, un_meta, un_sha, un_sz = _write_synth_npz_and_meta(
                tdir,
                "unordered_dup_index",
                {"closes": closes, "index_ms": np.array([end_ms, end_ms - 2, end_ms - 2], dtype=np.int64)},
                {"last_open_ms": end_ms},
            )
            with self.assertRaises(ValueError):
                ba2_loaders.verify_npz_boundary_pre_load(
                    npz_path=un_npz,
                    meta_path=un_meta,
                    expected_sha=un_sha,
                    expected_size=un_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )

    # ------------------------------------------------------------------
    # SA4-1c: No TOCTOU re-opening — verified bytes bound directly to deserialization
    # ------------------------------------------------------------------
    def test_SA4_1c_verified_bytes_bound_to_deserialization_no_toctou_reopen(self) -> None:
        self.assertTrue(
            hasattr(ba2_loaders, "verify_and_capture_npz"),
            "ba2_loaders must expose verify_and_capture_npz to bind verified bytes to deserialization",
        )
        root = ba2_loaders.trading_data_root()
        end_ms = 1_699_228_800_000
        day_ms = 86_400_000
        orig_closes = np.array([[10.0, 20.0], [11.0, 21.0], [12.0, 22.0]], dtype=float)
        idx = np.array([end_ms - 2 * day_ms, end_ms - day_ms, end_ms], dtype=np.int64)

        with tempfile.TemporaryDirectory(dir=root / "cache") as tmpdir:
            tdir = Path(tmpdir)
            npz_path, meta_path, exp_sha, exp_sz = _write_synth_npz_and_meta(
                tdir,
                "toctou_test",
                {"closes": orig_closes, "index_ms": idx},
                {"last_open_ms": end_ms},
            )
            read_counts: dict[Path, int] = {}
            real_read_bytes = Path.read_bytes
            real_read_text = Path.read_text

            def counting_read_bytes(p: Path) -> bytes:
                rp = p.resolve()
                read_counts[rp] = read_counts.get(rp, 0) + 1
                return real_read_bytes(p)

            def counting_read_text(p: Path, *args, **kwargs) -> str:
                rp = p.resolve()
                read_counts[rp] = read_counts.get(rp, 0) + 1
                return real_read_text(p, *args, **kwargs)

            with (
                mock.patch.object(Path, "read_bytes", autospec=True, side_effect=counting_read_bytes),
                mock.patch.object(Path, "read_text", autospec=True, side_effect=counting_read_text),
            ):
                verified = ba2_loaders.verify_and_capture_npz(
                    npz_path=npz_path,
                    meta_path=meta_path,
                    expected_sha=exp_sha,
                    expected_size=exp_sz,
                    expected_rows=3,
                    index_members=("index_ms.npy",),
                )
            # Each file MUST be read exactly once (no double read_text + read_bytes)
            self.assertEqual(read_counts.get(npz_path.resolve(), 0), 1)
            self.assertEqual(read_counts.get(meta_path.resolve(), 0), 1)

            # Simulate TOCTOU attack: overwrite the file on disk AFTER verification with poisoned data!
            np.savez(npz_path, closes=np.full((3, 2), 999999.0), index_ms=idx + 100 * day_ms)
            meta_path.write_text(json.dumps({"last_open_ms": 1_780_272_000_000}), encoding="utf-8")

            # Deserializing via verified.open_npz() MUST read ONLY the captured verified bytes
            with verified.open_npz() as data:
                self.assertTrue(np.array_equal(data["closes"], orig_closes))
                self.assertTrue(np.array_equal(data["index_ms"], idx))
            self.assertEqual(verified.meta["last_open_ms"], end_ms)

    def test_SA4_1c_load_coin_universe_does_not_reopen_or_call_cr2_load_panel(self) -> None:
        """load_coin_universe must deserialize from verified bytes without calling CR2_panel.load_panel."""
        import io as _io

        real_io_open = _io.open
        open_counts: dict[Path, int] = {}
        root = ba2_loaders.trading_data_root().resolve()

        def counting_open(file, *args, **kwargs):
            if isinstance(file, (str, Path)):
                rp = Path(file).resolve()
                if rp.is_relative_to(root):
                    open_counts[rp] = open_counts.get(rp, 0) + 1
            return real_io_open(file, *args, **kwargs)

        with (
            mock.patch.object(
                ba2_loaders.CR2_panel,
                "load_panel",
                side_effect=AssertionError("CR2_panel.load_panel must NOT re-open files after verification"),
            ),
            mock.patch("io.open", side_effect=counting_open),
            mock.patch("builtins.open", side_effect=counting_open),
        ):
            panel = ba2_loaders.load_coin_universe("with_delisted", min_qvol_usd=1_000_000.0)

        self.assertTrue(panel.provenance["verified_bytes_bound_no_toctou"])
        self.assertEqual(panel.n_symbols, 54)
        self.assertEqual(len(open_counts), 7)  # 6 pinned D1/C1 files + MANIFEST.csv, each opened ONCE
        reopened = {str(p.relative_to(root)): cnt for p, cnt in open_counts.items() if cnt > 1}
        self.assertEqual(reopened, {}, f"Files were opened more than once (TOCTOU): {reopened}")

    # ------------------------------------------------------------------
    # SA4-2: ba2_coin_panel_to_ba1_panel exports spot_close and matches all 8 coin plugins
    # ------------------------------------------------------------------
    def test_SA4_2_ba2_coin_to_ba1_exports_spot_close_and_matches_all_8_plugins(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=200, n_survivors=10, n_delisted=3, seed=19, mode="with_delisted"
        )
        compat = ba2_adapters.ba2_coin_panel_to_ba1_panel(syn)
        self.assertIn("spot_close", compat.values, "ba2_coin_panel_to_ba1_panel must export spot_close")
        self.assertEqual(compat.values["spot_close"].shape, syn.opens.shape)
        self.assertTrue(
            np.array_equal(compat.values["spot_close"][:-1], syn.spot_closes, equal_nan=True)
        )
        # All 8 coin plugins (including ba2_coin_basis) must run via ba1_panel.registered_targets with 0 diff rows
        for spec in ba2_registry.list_plugins("coin"):
            days, w_ba1 = ba1_panel.registered_targets(compat, spec, spec.default_params, syn.min_qvol_usd)
            w_ba2 = spec.weights_fn(syn, days, spec.default_params)
            self.assertTrue(
                np.allclose(w_ba1, w_ba2, atol=1e-12, rtol=0.0),
                f"{spec.name} disagreed between BA1 registered_targets and BA2 direct weights",
            )

    # ------------------------------------------------------------------
    # SA3 REG-5: btc_idx = -1 must NEVER silently alias the last altcoin
    # ------------------------------------------------------------------
    def test_SA3_REG5_negative_btc_idx_blocked_no_altcoin_aliasing(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=160, n_survivors=8, n_delisted=0, seed=31, mode="survivor_only"
        )
        # Drop BTCUSDT (col 0) and construct a panel with btc_idx = -1
        keep = slice(1, None)
        no_btc = ba2_loaders.CoinUniversePanel(
            mode="survivor_only",
            symbols=syn.symbols[keep],
            index_ms=syn.index_ms.copy(),
            dates=syn.dates.copy(),
            opens=syn.opens[:, keep].copy(),
            highs=syn.highs[:, keep].copy(),
            lows=syn.lows[:, keep].copy(),
            closes=syn.closes[:, keep].copy(),
            volume=syn.volume[:, keep].copy(),
            qvol_eff=syn.qvol_eff[:, keep].copy(),
            settlements=syn.settlements[:, :, keep].copy(),
            funding=syn.funding[:, keep].copy(),
            tradable=syn.tradable[:, keep].copy(),
            mark_opens=syn.mark_opens[:, keep].copy(),
            mark_closes=syn.mark_closes[:, keep].copy(),
            delist_day=syn.delist_day[keep],
            is_delisted_symbol=syn.is_delisted_symbol[keep],
            spot_closes=syn.spot_closes[:, keep].copy(),
            eligible=syn.eligible[:, keep].copy(),
            btc_idx=-1,
            min_qvol_usd=syn.min_qvol_usd,
            provenance=dict(syn.provenance),
        )
        days = np.arange(65, no_btc.n_complete, 5, dtype=int)
        # 1. coin_time_seasonality with trend_win > 0 MUST reject btc_idx < 0
        with self.assertRaises(ValueError):
            ba2_plugins_coin.coin_time_seasonality(
                no_btc, days, {"pattern": "weekend_tilt", "trend_win": 20, "rebal_step": 1, "gross": 1.0}
            )
        # 2. coin_time_seasonality midweek_ls MUST reject btc_idx < 0 even with trend_win=0
        with self.assertRaises(ValueError):
            ba2_plugins_coin.coin_time_seasonality(
                no_btc, days, {"pattern": "midweek_ls", "trend_win": 0, "rebal_step": 1, "gross": 1.0}
            )
        # 3. coin_funding_carry with btc_idx = -1 must NOT silently zero out the last altcoin!
        # Make the last altcoin have extreme negative funding so it MUST be selected as a long
        fund = no_btc.funding.copy()
        fund[:, -1] = -0.05
        no_btc_fund = replace(no_btc, funding=fund)
        w_fc = ba2_plugins_coin.coin_funding_carry(
            no_btc_fund, days, {"lb": 7, "k": 2, "rebal_step": 2, "weighting": "equal"}
        )
        self.assertTrue(
            bool((w_fc[:, -1] > 0.0).any()),
            "coin_funding_carry silently dropped last altcoin when btc_idx == -1",
        )
        # 4. ba1_panel_to_ba2_coin_panel on panel without BTCUSDT must set btc_idx == -1 (not 0)
        ba1_no_btc = ba2_adapters.ba2_coin_panel_to_ba1_panel(no_btc)
        roundtrip = ba2_adapters.ba1_panel_to_ba2_coin_panel(ba1_no_btc, mode="survivor_only")
        self.assertEqual(roundtrip.btc_idx, -1)

    # ------------------------------------------------------------------
    # SA3 REG-8: BA3 adapter symbols dtype=str (allow_pickle=False) & bool rejection
    # ------------------------------------------------------------------
    def test_SA3_REG8_ba3_arrays_symbols_dtype_str_and_bool_scenario_rejected(self) -> None:
        root = ba2_loaders.trading_data_root()
        syn_c = ba2_loaders.make_synthetic_coin_panel(
            n_days=100, n_survivors=6, n_delisted=2, seed=5, mode="with_delisted"
        )
        syn_u = fx2_tests._make_synthetic_us_panel(n_sessions=300, seed=5)
        arr_c = ba2_adapters.ba2_coin_panel_to_ba3_arrays(syn_c, haircut=0.2)
        arr_u = ba2_adapters.ba2_us_panel_to_ba3_arrays(syn_u)

        for label, arr, expected_syms in (("coin", arr_c, syn_c.symbols), ("us", arr_u, syn_u.symbols)):
            self.assertNotEqual(arr["symbols"].dtype, np.dtype(object), f"{label} symbols must not be dtype=object")
            self.assertIn(arr["symbols"].dtype.kind, ("U", "S"))
            with tempfile.TemporaryDirectory(dir=root / "cache") as tmpdir:
                p = Path(tmpdir) / f"{label}_ba3.npz"
                np.savez(p, **arr)
                with np.load(p, allow_pickle=False) as loaded:
                    self.assertEqual(tuple(loaded["symbols"].tolist()), expected_syms)

        # Bool values must be rejected for numeric scenario parameters
        spec = ba2_registry.get_plugin("ba2_coin_momentum")
        with self.assertRaises((TypeError, ValueError)):
            ba2_registry.make_cell_spec(
                market="coin", plugin=spec.name, universe_mode="with_delisted",
                params=spec.default_params, cost_mult=True, lag=1,  # type: ignore[arg-type]
            )
        with self.assertRaises((TypeError, ValueError)):
            ba2_registry.make_cell_spec(
                market="coin", plugin=spec.name, universe_mode="with_delisted",
                params=spec.default_params, cost_mult=1.0, lag=True,  # type: ignore[arg-type]
            )
        ba1_compat = ba2_adapters.ba2_coin_panel_to_ba1_panel(syn_c)
        with self.assertRaises((TypeError, ValueError)):
            ba2_adapters.evaluate_ba1_cell(
                ba1_compat,
                {
                    "market": "crypto",
                    "train_end": "2023-11-06",
                    "family": spec.name,
                    "params": dict(spec.default_params),
                    "cost": True,
                    "delay": False,
                    "mode": "with_delisted",
                },
                null_draws=20,
            )

    # ------------------------------------------------------------------
    # SA4-4a: Circular null resolution floor & post-processing gate enforcement
    # ------------------------------------------------------------------
    def test_SA4_4a_circular_null_resolution_floor_and_post_processing_gate(self) -> None:
        # 3 rebalance steps -> only 2 unique non-zero shifts -> min achievable p = 1/3
        flat = fx2_tests._make_flat_coin_panel(n_days=20, n_syms=2, price=100.0)
        # Create an upward move on day 2 only so observed beats both shifted schedules
        opens = flat.opens.copy()
        closes = flat.closes.copy()
        closes[2:, 0] = 150.0
        opens[3:, 0] = 150.0
        p_move = replace(flat, opens=opens, closes=closes, mark_opens=opens.copy(), mark_closes=closes.copy())
        days = np.array([1, 6, 12], dtype=int)
        targets = np.array([[1.0, 0.0], [0.0, 0.0], [0.0, 0.0]], dtype=float)
        null = ba2_eval.circular_shift_null_coin(p_move, days, targets, fee=0.0, lag=1, n_shifts=1000, seed=7)
        self.assertEqual(null["n_unique_possible_shifts"], 2)
        self.assertAlmostEqual(null["min_achievable_p"], 1.0 / 3.0, places=12)
        self.assertTrue(null["null_resolution_warning"])
        self.assertGreaterEqual(null["emp_p_net"], 1.0 / 3.0 - 1e-12)
        self.assertGreaterEqual(null["emp_p_sharpe"], 1.0 / 3.0 - 1e-12)

        # Post-processing gate MUST enforce n_shifts >= 1000 AND null_resolution_warning == False
        good_rec = {
            "market": "coin",
            "universe_mode": "with_delisted",
            "status": "OK",
            "counts_in_denominator": True,
            "metrics": {"sharpe": 3.0, "n_obs": 1000, "skew": 0.0, "ex_kurt": 0.0, "max_year_log_share": 0.45},
            "benchmarks": {"beats_static_benchmark": True},
            "oos_checks": {"time_oos_pass": True, "symbol_oos_pass": True, "concentration_pass": True},
            "null_stats": {
                "n_shifts": 1000,
                "n_unique_possible_shifts": 1000,
                "n_unique_sampled_shifts": 1000,
                "min_achievable_p": 1.0 / 1001.0,
                "null_resolution_warning": False,
                "null_skipped": False,
                "emp_p_sharpe": 0.001,
                "emp_p_net": 0.001,
            },
            "stress_retention": {"stress_pass": True},
        }
        r_ok = json.loads(json.dumps(good_rec))
        ba2_smoke_run.apply_batch_post_processing([r_ok])
        self.assertTrue(r_ok["post_processing"]["passes_adjusted_gate"])

        # Few draws (< 1000) MUST fail gate
        r_few = json.loads(json.dumps(good_rec))
        r_few["null_stats"]["n_shifts"] = 200
        ba2_smoke_run.apply_batch_post_processing([r_few])
        self.assertFalse(r_few["post_processing"]["passes_adjusted_gate"])

        # Resolution warning True MUST fail gate
        r_warn = json.loads(json.dumps(good_rec))
        r_warn["null_stats"]["null_resolution_warning"] = True
        ba2_smoke_run.apply_batch_post_processing([r_warn])
        self.assertFalse(r_warn["post_processing"]["passes_adjusted_gate"])

        # Missing resolution metadata MUST fail closed
        r_missing = json.loads(json.dumps(good_rec))
        del r_missing["null_stats"]["null_resolution_warning"]
        ba2_smoke_run.apply_batch_post_processing([r_missing])
        self.assertFalse(r_missing["post_processing"]["passes_adjusted_gate"])

    # ------------------------------------------------------------------
    # SA4-4b: evaluate_cell_safe captures pre-validation contract failures in denominator
    # ------------------------------------------------------------------
    def test_SA4_4b_evaluate_cell_safe_captures_pre_validation_failures_in_denominator(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=120, n_survivors=8, n_delisted=2, seed=13, mode="with_delisted", min_qvol_usd=1_000_000.0
        )
        spec = ba2_registry.get_plugin("ba2_coin_momentum")
        cell = ba2_registry.make_cell_spec(
            market="coin", plugin=spec.name, universe_mode="with_delisted",
            params=spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=1_000_000.0,
        )
        wrong_panel = replace(syn, min_qvol_usd=77.0)

        # Direct evaluate_cell MUST still raise ValueError (B4 fail-closed intact)
        with self.assertRaises(ValueError):
            ba2_eval.evaluate_cell(cell, wrong_panel, n_null_shifts=0, run_oos_checks=False)

        # Safe batch wrapper MUST capture pre-validation failure as denominator-counted ERROR row
        rec = ba2_eval.evaluate_cell_safe(cell, wrong_panel, n_null_shifts=1000)
        self.assertEqual(rec["status"], "ERROR")
        self.assertEqual(rec.get("error_stage"), "pre_validation")
        self.assertTrue(rec["counts_in_denominator"])
        self.assertAlmostEqual(rec["null_stats"]["emp_p_net"], 1.0)
        self.assertAlmostEqual(rec["null_stats"]["emp_p_sharpe"], 1.0)

        # Unknown plugin must also be captured in denominator rather than escaping
        bad_plugin_cell = replace(cell, plugin="nonexistent_plugin_xyz")
        rec_unk = ba2_eval.evaluate_cell_safe(bad_plugin_cell, syn, n_null_shifts=1000)
        self.assertEqual(rec_unk["status"], "ERROR")
        self.assertEqual(rec_unk.get("error_stage"), "pre_validation")
        self.assertTrue(rec_unk["counts_in_denominator"])


if __name__ == "__main__":
    unittest.main()
