"""Synthetic FX5/FX5b regressions. No market loaders are called."""
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

import ba3_analysis
import ba3_engine
import ba3_run as ba3
import FX5_shards

sys.path.insert(0, str(ba3.HERE.parent / "aws_sprint"))
import ba1_batch
import ba1_panel


def _npy_bytes(arr):
    buf = io.BytesIO()
    np.save(buf, arr, allow_pickle=False)
    return buf.getvalue()


class Regression(unittest.TestCase):
    def test_shard_interface(self):
        self.assertEqual(ba3.shard_spec("3/4"), (3, 4))
        for value in ("4/4", "0/0", "-1/4", "2", "1/2/3"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ba3.shard_spec(value)

    def test_threshold_null_floor(self):
        panel = ba3.synthetic(days=12)
        score = ba3.score_for(panel, "momentum")
        result = ba3.circular_null(panel, score, (50, 40, 0, 0), .001, 1,
                                   dict(net_return=123, sharpe=123), 365, 2)
        self.assertEqual(result["n_shifts"], 1000)
        self.assertAlmostEqual(result["emp_p_net"], 1 / 11)
        self.assertAlmostEqual(result["emp_p_sharpe"], 1 / 11)
        self.assertIsInstance(result["emp_p_net"], float)
        self.assertIsInstance(result["emp_p_sharpe"], float)

    def test_ba1_null_floor(self):
        self.assertAlmostEqual(ba1_batch.circular_p({"null_exceed": 0, "null_min_p": .1}, 1000), .1)

    def test_ba1_rejects_nonfinite_cost_and_haircut(self):
        for fee, haircut in ((np.nan, 0), (.001, np.nan), (True, 0), (.001, True)):
            with self.subTest(fee=fee, haircut=haircut), self.assertRaises(ValueError):
                ba1_panel.Execution(None, "crypto", fee, 1, (), haircut)

    def test_ba3_accounts_type_error(self):
        from ba2_registry import get_plugin, make_cell_spec

        panel = ba3.synthetic("us_etf")
        plugin = get_plugin("ba2_us_vol_scaling")
        cell = make_cell_spec(market="us_etf", plugin=plugin.name, universe_mode="survivor_only",
                              params=plugin.default_params).to_dict()
        with patch.object(ba3, "registered_execution", side_effect=TypeError("invalid weight")):
            row = ba3.registered_row(panel, type("Source", (), {"mode": "survivor_only"})(), cell, plugin)
        self.assertEqual(row["status"], "FAILED_EXECUTION")
        self.assertTrue(row["counts_in_denominator"])

    def test_registered_null_uses_daily_clock_for_rebal_step21(self):
        # SA5-REG-1 caller-side parity: rebal_step=21 on 1300d has only ~50 steps,
        # but daily signal clock gives >= 1000 unique shifts and 1/1001 min_p.
        base = ba3.synthetic("us_etf", days=100, n=4)
        n_days = 1300
        rng = np.random.default_rng(77)
        dates = np.datetime64("2015-01-01") + np.arange(n_days)
        opens = 100.0 * np.exp(rng.normal(0.0003, 0.01, (n_days, 4)).cumsum(axis=0))
        closes = opens * np.exp(rng.normal(0.0, 0.005, (n_days, 4)))
        panel = ba3_engine.Panel(
            "us_etf", dates, base.symbols, opens, closes,
            np.zeros((n_days, 3, 4)), np.ones((n_days, 4), dtype=bool),
            np.ones((n_days, 4), dtype=bool), np.zeros((n_days, 4), dtype=bool),
            np.ones(4, dtype=bool), 0.0, 0.0,
        ).validate()
        days = np.arange(252, len(panel.dates) - 2, 21, dtype=int)
        tape = np.full_like(panel.opens, np.nan)
        tape[days] = np.full((len(days), 4), 0.25)
        nav, ep = ba3_engine.fixed_weights(panel, tape[None], ba3_engine.FEE["us_etf"], 1)
        obs = ba3_analysis.scalar_metrics(nav, ep, 252)
        null = ba3.registered_null(panel, tape, days, ba3_engine.FEE["us_etf"], 1, obs, 252, 12345)
        self.assertEqual(null["draws"], 1000)
        self.assertGreaterEqual(null.get("possible_shifts", 0), 1000)
        self.assertGreater(null["unique_offsets"], 500)
        self.assertAlmostEqual(null["min_p"], 1.0 / 1001.0, places=12)
        self.assertIs(null.get("null_resolution_warning"), False)
        self.assertIsInstance(null["p_net"], float)
        self.assertIsInstance(null["p_sharpe"], float)

        # Short panel must still enforce exact daily-clock floor and warn.
        short = ba3.synthetic("us_etf", days=15, n=2)
        short_days = np.array([3, 7, 11], dtype=int)
        short_tape = np.full_like(short.opens, np.nan)
        short_tape[short_days] = np.array([[0.8, 0.2], [0.2, 0.8], [0.5, 0.5]])
        null_short = ba3.registered_null(
            short, short_tape, short_days, 0.0, 1, dict(net_return=99.0, sharpe=99.0), 252, 7
        )
        # first=3, end=15-1-1=13 -> span=10 -> possible=9 -> floor=1/10
        self.assertEqual(null_short["possible_shifts"], 9)
        self.assertAlmostEqual(null_short["min_p"], 0.1, places=12)
        self.assertGreaterEqual(null_short["p_net"], 0.1 - 1e-12)
        self.assertTrue(null_short["null_resolution_warning"])

    def test_ba1_run_shard_captures_nonfinite_aux_metric_and_bad_gap(self):
        cfg = dict(
            market="us", train_end="2018-10-26", universe_modes=["survivor_only"],
            survivorship_gap=0.05, scenarios=[dict(cost=1, delay=0)],
            families={"fixture": {"k": [1]}},
        )
        with self.assertRaises(ValueError):
            ba1_batch.grid_spec(dict(cfg, survivorship_gap="bad"))

        root = ba3.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        with tempfile.TemporaryDirectory(prefix="ba1_FX5_nan_", dir=root / "cache") as tmp:
            out = Path(tmp)

            def bad_aux(_):
                return dict(
                    net=0.1, excess=0.05, benchmark=0.05, sharpe=float("nan"),
                    returns=[0.01, -0.005] * 20, null=[0.0] * 1000,
                    time=[0.01, 0.02], symbols=[0.01, 0.02], concentration=[0.4, 0.4],
                )

            ba1_batch.run_shard(cfg, bad_aux, out, 0, 1, "FX5_nan")
            summary = ba1_batch.aggregate(cfg, out, 1, "FX5_nan")
            self.assertEqual(summary["cells_counted_in_denominator"], 1)
            self.assertEqual(summary["status_counts"], {"failed": 1})
            json.dumps(summary, allow_nan=False)

    def test_ba3_engine_and_ba1_reject_bool_nan_and_sealed_cutoff(self):
        panel = ba3.synthetic("us_etf", days=10, n=2)
        score = np.full_like(panel.opens, 50.0)
        tape = np.full((1, 10, 2), np.nan)
        for bad_fee in (np.nan, -0.001, True, float("inf")):
            with self.subTest(fee=bad_fee):
                with self.assertRaises(ValueError):
                    ba3_engine.thresholds(panel, score, [[80., 20., 0., 0.]], bad_fee, 1)
                with self.assertRaises(ValueError):
                    ba3_engine.fixed_weights(panel, tape, bad_fee, 1)

        with self.assertRaises(ValueError):
            replace(panel, haircut=True).validate()
        with self.assertRaises(ValueError):
            replace(panel, min_qvol_usd=True).validate()

        root = ba3.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        fake_pq = root / "cache/ba1_inputs/FX5_never_opened.parquet"
        with patch.object(Path, "open", side_effect=AssertionError("sealed cutoff opened file")):
            with self.assertRaises(ValueError):
                ba1_panel.parquet_train({"path": str(fake_pq), "sha256": "a" * 64}, "2026-06-01")

    def test_ba3_load_panel_prehash_duplicate_and_missing_members(self):
        root = ba3.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        ba3_in = ba3.require_within_trading_data(root / "cache/ba3_inputs")
        ba3_in.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="FX5_npz_", dir=ba3_in) as tmp:
            tdir = Path(tmp)
            good_dates = np.arange("2023-11-04", "2023-11-07", dtype="datetime64[D]")
            bad_dates = np.arange("2023-11-05", "2023-11-08", dtype="datetime64[D]")

            dup_path = tdir / "FX5_dup.npz"
            with zipfile.ZipFile(dup_path, "w") as zf:
                zf.writestr("dates.npy", _npy_bytes(bad_dates))
                zf.writestr("dates.npy", _npy_bytes(good_dates))
            with patch.object(ba3.hashlib, "file_digest", side_effect=AssertionError("hashed dup")):
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    ba3.load_panel(dup_path, "coin", 0.0, 0.0, "2023-11-06", "a" * 64,
                                   ba3.calendar_digest(good_dates))

            miss_path = tdir / "FX5_missing_opens.npz"
            np.savez(miss_path, dates=good_dates, symbols=np.asarray(["BTCUSDT"], dtype=str))
            with patch.object(ba3.hashlib, "file_digest", side_effect=AssertionError("hashed missing")):
                with self.assertRaisesRegex(ValueError, "missing"):
                    ba3.load_panel(miss_path, "coin", 0.0, 0.0, "2023-11-06", "a" * 64,
                                   ba3.calendar_digest(good_dates))

    def test_reconcile_rows_rejects_empty_duplicate_and_uncounted(self):
        root = ba3.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        with tempfile.TemporaryDirectory(prefix="ba3_FX5_rec_", dir=root / "cache") as tmp:
            out = Path(tmp)
            schema = pa.schema([("row_id", pa.string()), ("counts_in_denominator", pa.bool_())])
            for name, rows, expected, match in (
                ("ba3_cells_000000_000000.parquet",
                 [{"row_id": "", "counts_in_denominator": True}], 1, "row ID"),
                ("ba3_cells_000001_000000.parquet",
                 [{"row_id": "dup", "counts_in_denominator": True},
                  {"row_id": "dup", "counts_in_denominator": True}], 2, "duplicate"),
                ("ba3_cells_000002_000000.parquet",
                 [{"row_id": "ok1", "counts_in_denominator": False}], 1, "excluded"),
            ):
                p = out / name
                pq.write_table(pa.Table.from_pylist(rows, schema=schema), p)
                artifacts = {name: {"rows": len(rows)}}
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, match):
                    FX5_shards.reconcile_rows(out, artifacts, expected)

    def test_ba3_single_vs_4shard_byte_identical_and_incomplete_merge_blocked(self):
        root = ba3.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        with tempfile.TemporaryDirectory(prefix="FX5_ba3_sharding_", dir=root / "cache") as tmp:
            work = Path(tmp)
            single = work / "ba3_FX5_single"
            sharded = work / "ba3_FX5_4shard"
            script = str(ba3.HERE / "ba3_run.py")

            # Single-process smoke
            subprocess.run([sys.executable, "-B", script, "--smoke", "--out", str(single)], check=True)

            # Run only 3 of 4 shards -> merge MUST fail closed before writing ba3_run.json
            for i in range(3):
                subprocess.run(
                    [sys.executable, "-B", script, "--smoke", "--out", str(sharded), "--shard", f"{i}/4"],
                    check=True,
                )
            incomplete = subprocess.run(
                [sys.executable, "-B", script, "--smoke", "--out", str(sharded), "--merge", "4"],
                capture_output=True, text=True,
            )
            self.assertNotEqual(incomplete.returncode, 0)
            self.assertFalse((sharded / "ba3_run.json").exists())

            # Complete shard 3/4, then merge
            subprocess.run(
                [sys.executable, "-B", script, "--smoke", "--out", str(sharded), "--shard", "3/4"],
                check=True,
            )
            subprocess.run(
                [sys.executable, "-B", script, "--smoke", "--out", str(sharded), "--merge", "4"],
                check=True,
            )

            # Byte-for-byte identical ba3_run.json AND every Parquet artifact
            single_json = (single / "ba3_run.json").read_bytes()
            sharded_json = (sharded / "ba3_run.json").read_bytes()
            self.assertEqual(
                hashlib.sha256(single_json).hexdigest(),
                hashlib.sha256(sharded_json).hexdigest(),
            )
            manifest = json.loads(single_json)
            self.assertGreater(manifest["cells_counted_in_denominator"], 0)
            for name in manifest["artifacts"]:
                self.assertEqual(
                    (single / name).read_bytes(),
                    (sharded / name).read_bytes(),
                    f"Parquet artifact mismatch: {name}",
                )

            # Idempotent re-merge preserves ba3_run.json bytes and mtime
            before = sharded_json, (sharded / "ba3_run.json").stat().st_mtime_ns
            subprocess.run(
                [sys.executable, "-B", script, "--smoke", "--out", str(sharded), "--merge", "4"],
                check=True,
            )
            after = (sharded / "ba3_run.json").read_bytes(), (sharded / "ba3_run.json").stat().st_mtime_ns
            self.assertEqual(before, after)

    def test_ba3_registered_cli_single_vs_4shard_byte_identical(self):
        from ba2_registry import get_plugin

        root = ba3.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        approved_root = ba3.require_within_trading_data(root / "cache/ba3_approvals")
        approved_root.mkdir(parents=True, exist_ok=True)
        ba3_in = ba3.require_within_trading_data(root / "cache/ba3_inputs")
        ba3_in.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="FX5_reg_in_", dir=ba3_in) as in_dir, \
                tempfile.TemporaryDirectory(prefix="FX5_reg_out_", dir=root / "cache") as out_dir, \
                tempfile.NamedTemporaryFile(prefix="FX5_reg_", suffix=".json", dir=approved_root) as approved:
            snapshot = Path(in_dir) / "FX5_us.npz"
            syms = ("SPY", "QQQ", "IWM", "EFA", "EEM", "IEF", "TLT", "SHY", "LQD", "HYG", "GLD")
            panel = replace(ba3.synthetic("us_etf", days=340, n=len(syms)), symbols=syms)
            fields = ("dates", "symbols", "opens", "closes", "settlements",
                      "tradable", "eligible", "retire", "survivors")
            np.savez(snapshot, **{k: getattr(panel, k) for k in fields})

            p1 = get_plugin("ba2_us_vol_scaling")
            p2 = get_plugin("ba2_us_trend_regime")
            families = {
                p.name: {k: [v] for k, v in p.default_params.items()}
                for p in (p1, p2)
            }
            cfg = dict(
                market="us_etf", train_npz=str(snapshot), train_end=str(panel.dates[-1]),
                train_npz_sha256=ba1_panel.checksum(snapshot), train_approval=approved.name,
                registered_families=families,
            )
            record = dict(
                snapshot=str(snapshot.relative_to(root)), market=cfg["market"],
                train_end=cfg["train_end"], snapshot_sha256=cfg["train_npz_sha256"],
                calendar_sha256=ba3.calendar_digest(panel.dates),
            )
            Path(approved.name).write_text(json.dumps(record))
            cfg_path = Path(out_dir) / "FX5_reg_cfg.json"
            cfg_path.write_text(json.dumps(cfg))

            single = Path(out_dir) / "ba3_FX5_reg_single"
            sharded = Path(out_dir) / "ba3_FX5_reg_4shard"
            script = str(ba3.HERE / "ba3_run.py")
            subprocess.run([sys.executable, "-B", script, "--config", str(cfg_path), "--out", str(single)],
                           check=True)
            jobs = [
                subprocess.Popen([sys.executable, "-B", script, "--config", str(cfg_path),
                                  "--out", str(sharded), "--shard", f"{i}/4"])
                for i in range(4)
            ]
            self.assertEqual([j.wait() for j in jobs], [0] * 4)
            subprocess.run([sys.executable, "-B", script, "--config", str(cfg_path),
                            "--out", str(sharded), "--merge", "4"], check=True)

            s_bytes = (single / "ba3_run.json").read_bytes()
            m_bytes = (sharded / "ba3_run.json").read_bytes()
            self.assertEqual(s_bytes, m_bytes)
            manifest = json.loads(s_bytes)
            self.assertEqual(manifest["registered_cells"], 6)
            self.assertEqual(manifest["cells_counted_in_denominator"], 6)
            for name in manifest["artifacts"]:
                self.assertEqual((single / name).read_bytes(), (sharded / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
