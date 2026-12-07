"""Small local integration tests using synthetic TRAIN candles only."""
from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ba1_batch import (MODES, TRAIN_ONLY, aggregate, chunks, encode, grid_size, holm, matrix,
                       require_trading_data_dir, require_within_trading_data, run_shard)
from ba1_panel import Execution, checksum, evidence, null_scores, parquet_train, prepare_panel

HERE = Path(__file__).resolve().parent


def fixture(path, last_day=date(2023, 1, 12)):
    rng = np.random.default_rng(119)
    names = ["BTCUSDT", *[f"SIM{p:02d}" for p in range(13)], "DEL"]
    data = []
    prices = 100 * np.exp(rng.normal(.001, .03, (70, len(names))).cumsum(axis=0))
    for day in range(70):
        for j, symbol in enumerate(names):
            active = symbol != "DEL" or day < 52
            terminal = symbol == "DEL" and day == 52
            price = prices[day, j] if active else prices[day - 1, j] * .6 if terminal else None
            data.append(dict(date=last_day - timedelta(days=69-day), symbol=symbol, open=price,
                             close=price * 1.001 if active else None,
                             high=price * 1.02 if active else None,
                             low=price * .98 if active else None, volume=100., qvol=10000.,
                             funding=.0001 if active else 0., settle0=.015 if active else 0.,
                             settle8=0., settle16=0., active=int(active), exit=int(terminal)))
    pq.write_table(pa.Table.from_pylist(data), path, compression="zstd", row_group_size=100)


def config_for(path):
    return dict(market="crypto", train_end="2023-11-06", universe_modes=list(MODES),
                survivorship_gap=.00001, prior_trials=20,
                scenarios=[dict(cost=1, delay=0), dict(cost=2, delay=1)],
                families={"CR-XSREV-DN": dict(rebal_step=list(range(1, 6)), lookback=list(range(1, 6)))},
                panel=dict(path=str(path), sha256=checksum(path), universe="um",
                           delisted={"DEL": "external/crypto/binance_delisted/BA1_SYNTHETIC"}))


class BatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        cls.run_id = os.environ.get("BA1_RUN_ID", "ba1_test_" + uuid4().hex)
        if not cls.run_id.startswith("ba1_") or Path(cls.run_id).name != cls.run_id:
            raise ValueError("invalid BA1_RUN_ID")
        cls.inputs = require_within_trading_data(root / "cache/ba1_inputs" / cls.run_id)
        cls.inputs.mkdir(parents=True)
        cls.output = require_within_trading_data(root / "cache" / cls.run_id)
        cls.panel_path = require_within_trading_data(cls.inputs / "ba1_synthetic.parquet")
        fixture(cls.panel_path)
        cls.config = config_for(cls.panel_path)

    def test_cutoff_and_path_before_data_decode(self):
        config = dict(self.config, train_end="2023-11-07")
        with self.assertRaisesRegex(ValueError, "cutoff"):
            matrix(config)
        # Use an entirely synthetic footer and prove neither hashing nor row decode runs.
        path = require_within_trading_data(self.inputs / "ba1_synthetic_after_cutoff.parquet")
        fixture(path, date(2023, 11, 7))
        with patch("ba1_panel.file_digest", side_effect=AssertionError("unexpected body read")):
            with self.assertRaisesRegex(ValueError, "no rows read"):
                parquet_train(dict(path=str(path)), "2023-11-06")
        with self.assertRaisesRegex(RuntimeError, "parent traversal"):
            parquet_train(dict(path="cache/../ba1_test.parquet"), "2023-11-06")

    def test_grid_holm_failure_and_retry(self):
        cells = matrix(self.config)
        self.assertEqual(len(cells), 100)
        self.assertEqual(len({cell["pair_id"] for cell in cells.values()}), 50)
        reordered = dict(self.config, scenarios=self.config["scenarios"][::-1])
        self.assertEqual(matrix(reordered), cells)
        self.assertEqual(holm({"a": .01, "b": .03}, 4), {"a": .04, "b": .09})
        config = dict(self.config, scenarios=[{"cost": 1, "delay": 0}],
                      families={"CR-XSREV-DN": dict(lookback=[1], rebal_step=[1])})
        root = self.output / "ba1_failure"
        def fail(_):
            raise ValueError("fixture error")
        def succeed(_):
            return dict(net=.1, excess=.05, returns=[.001, .002] * 20,
                        null=[0.] * 1000, time=[.01, .02], symbols=[.01, .02],
                        concentration=[.5, .6])
        partial = aggregate(config, root, 1, "test")
        self.assertEqual(partial["cells_counted_in_denominator"], 2)
        self.assertEqual(partial["status_counts"], {"missing": 2})
        self.assertIn("UNPAIRED", {p["status"] for p in partial["pairs"]})
        run_shard(config, fail, root, 0, 1, "test")
        self.assertEqual(aggregate(config, root, 1, "test")["status_counts"], {"failed": 2})
        run_shard(config, succeed, root, 0, 1, "test", retry_failed=True)
        report = aggregate(config, root, 1, "test")
        self.assertEqual(report["status_counts"], {"ok": 2})
        self.assertEqual(report["correction_denominator"], 22)
        self.assertTrue(all(not row["gates"]["cost_2x"] for row in report["cells"]))
        stress = dict(config, scenarios=[{"cost": 1, "delay": 0}, {"cost": 2, "delay": 0},
                                        {"cost": 1, "delay": 1}])
        root = self.output / "ba1_stress"
        run_shard(stress, succeed, root, 0, 1, "stress")
        for row in aggregate(stress, root, 1, "stress")["cells"]:
            self.assertTrue(row["gates"]["cost_2x"])
            self.assertTrue(row["gates"]["delay_1bar"])

    def test_causality_and_settlement(self):
        from plugins_coin import PLUGINS
        panel = prepare_panel(self.config)
        cell = next(c for c in matrix(self.config).values() if c["mode"] == "with_delisted")
        plugin = next(p for p in PLUGINS if p.name == cell["family"])
        engine, days, targets = evidence(panel, cell, plugin, panel.symbols)
        nav = engine.run(days, targets)
        point = 42
        panel = panel.select(panel.symbols)
        for name in ("open", "high", "low", "close", "volume", "qvol"):
            panel.values[name][point+1:] *= 4.
        changed, times, weights = evidence(panel, cell, plugin, panel.symbols)
        np.testing.assert_array_equal(days, times)
        np.testing.assert_array_equal(targets[days <= point], weights[times <= point])
        np.testing.assert_allclose(nav[:point+1], changed.run(times, weights)[:point+1],
                                   rtol=0, atol=1e-14)
        fills, targets = changed.orders(times, weights)
        j = panel.symbols.index("DEL")
        np.testing.assert_array_equal(fills, (times + changed.lag)[times + changed.lag < changed.final])
        self.assertTrue((targets[fills >= 52, j] == 0).all())

    def test_signal_frame_price_columns_and_frozen_oracle(self):
        from types import SimpleNamespace
        import hx_coin as hx

        panel = prepare_panel(self.config)
        cell = next(c for c in matrix(self.config).values() if c["mode"] == "survivor_only")
        panel = panel.select([s for s in panel.symbols if s not in panel.delisted])
        def weights(signal, days, *_):
            for field, key in (("highs", "high"), ("lows", "low"), ("closes", "close")):
                np.testing.assert_array_equal(getattr(signal, field), panel.values[key][:-1])
            targets = np.zeros((len(days), len(panel.symbols)))
            targets[:, 0] = .5
            return targets
        plugin = SimpleNamespace(axis_names=tuple(cell["params"]), step=lambda *_: 5, warmup=4, fn=weights)
        engine, days, targets = evidence(panel, cell, plugin, panel.symbols)
        v = panel.values
        model = hx.CryptoPanel(panel.universe, panel.symbols, panel.dates.as_unit("ms").asi8,
            panel.dates, engine.opens, v["high"][:-1], v["low"][:-1], engine.closes,
            v["volume"][:-1], v["qvol"][:-1], engine.settlements, v["funding"][:-1], 0., None)
        oracle, _, _ = hx.simulate_weights(model, days, targets, engine.fee, engine.lag)
        np.testing.assert_allclose(engine.run(days, targets), oracle.nav, atol=2e-12, rtol=0)

    def test_delist_only_liquidates_held_symbol(self):
        panel = prepare_panel(self.config)
        sub = panel.select([s for s in panel.symbols if s not in panel.delisted])
        days = np.array([1])
        weights = np.full((1, len(sub.symbols)), 1/len(sub.symbols))
        without = Execution(sub, "crypto", .0006, 1, sub.symbols)
        engine = Execution(panel, "crypto", .0006, 1, panel.symbols, .5)
        target = np.insert(weights, panel.symbols.index("DEL"), 0., axis=1)
        observed, exits = engine.run(days, target, details=True)
        np.testing.assert_allclose(observed, without.run(days, weights), atol=1e-14, rtol=0)
        self.assertEqual(exits, 0)
        target[:] = 0.
        target[:, panel.symbols.index("DEL")] = .5
        nav, exits = engine.run(days, target, details=True)
        no_haircut = Execution(panel, "crypto", .0006, 1, panel.symbols)
        self.assertLess(nav[-1], no_haircut.run(days, target)[-1])
        self.assertEqual(exits, 1)

    def test_sparse_null_starts_on_observed_clock(self):
        class Clock:
            final, lag = 31, 1

            def run(self, dates, targets, fast):
                np.testing.assert_equal(dates[0], 3)
                self.weights = targets
                return 0.

        clock = Clock()
        scores = null_scores(clock, np.array([3, 13, 23]), np.array([[1.], [2.], [3.]]),
                             0., 0., 10, draws=1000)
        self.assertEqual(scores, [0.]*1000)

    def test_registered_coin_adapter_checks_pit(self):
        from ba2_registry import list_plugins
        from ba1_panel import get_targets

        panel = prepare_panel(self.config)
        plugin = next(p for p in list_plugins("coin") if p.warmup < len(panel.dates)-1
                      and "spot_closes" not in p.required_fields)
        days, weights = get_targets(panel, plugin, plugin.default_params, 0.)
        _, rejected = get_targets(panel, plugin, plugin.default_params, 1e99)
        self.assertTrue(np.any(weights))
        self.assertFalse(np.any(rejected))
        self.assertEqual(len(days), len(weights))

    def test_us_frozen_execution_parity(self):
        from ba1_panel import Execution
        panel = prepare_panel(self.config)
        panel = panel.select([s for s in panel.symbols if s not in panel.delisted])
        for key in ("funding", "settle0", "settle8", "settle16"):
            panel.values[key][:] = 0.
        engine = Execution(panel, "us", .001, 2, panel.symbols)
        days = np.array([0, 8, 20, 39])
        weights = np.zeros((len(days), len(panel.symbols)))
        weights[np.arange(len(days)), [0, 2, 1, 3]] = 1.
        nav = engine.run(days, weights)
        self.assertAlmostEqual(engine.run(days, weights, fast=True), nav[-1] - 1, places=12)
        np.testing.assert_array_equal(nav[:2], [1., 1.])

    def test_100_million_grid_indexes_last_shard_without_materializing(self):
        config = dict(self.config, checkpoint_groups=2,
                      families={"synthetic": {"a": list(range(5000)), "b": list(range(5000))}})
        self.assertEqual(grid_size(config), 100_000_000)
        number, rows = next(chunks(config, 12_499_999, 12_500_000))
        self.assertEqual(number, 12_499_999)
        self.assertEqual(len(rows), 8)
        self.assertEqual(rows[-1][1]["params"], {"a": 4999, "b": 4999})

    def test_100_cells_cli_single_vs_parallel_shards(self):
        config = require_within_trading_data(self.inputs / "ba1_grid.json")
        config.write_text(encode(dict(self.config, checkpoint_groups=8)))
        single, parallel = (self.output / name for name in ("ba1_single", "ba1_parallel"))
        start = time.perf_counter()
        def command(command, output, shard):
            return [sys.executable, "-B", str(HERE / "ba1_batch.py"), command,
                    str(config), str(output), "--shard", shard]
        subprocess.run(command("grid", single, "0/1"), check=True)
        subprocess.run(command("run", single, "0/1"), check=True)
        single_seconds = time.perf_counter() - start
        start = time.perf_counter()
        jobs = [subprocess.Popen(command("run", parallel, f"{i}/4")) for i in range(4)]
        self.assertEqual([job.wait() for job in jobs], [0] * 4)
        parallel_seconds = time.perf_counter() - start
        checkpoints = sorted(parallel.glob("ba1_part_*.parquet"))
        self.assertEqual(len(checkpoints), 4)
        before = {p: p.stat().st_mtime_ns for p in checkpoints}
        subprocess.run(command("run", parallel, "0/1"), check=True)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in checkpoints})
        subprocess.run(command("merge", single, "0/1"), check=True)
        subprocess.run(command("merge", parallel, "0/4"), check=True)
        first = require_within_trading_data(single / "ba1_merge.json").read_bytes()
        second = require_within_trading_data(parallel / "ba1_merge.json").read_bytes()
        self.assertEqual(sha256(first).digest(), sha256(second).digest())
        raw = {p.name: p.read_bytes() for p in single.glob("ba1_part_*.parquet")}
        self.assertTrue(all(p.read_bytes() == raw[p.name] for p in checkpoints))
        report = json.loads(first)
        self.assertEqual(report["status_counts"], {"ok": 100})
        self.assertEqual(report["cells_counted_in_denominator"], 100)
        self.assertEqual(report["correction_denominator"], 120)
        self.assertTrue(all(row["label"] == TRAIN_ONLY for row in report["cells"]))
        self.assertTrue(all(row["g_eligible"] is False for row in report["cells"]))
        print(f"\nBA1 {self.output} sha256={sha256(first).hexdigest()} "
              f"single={single_seconds:.3f}s parallel={parallel_seconds:.3f}s", flush=True)


if __name__ == "__main__":
    unittest.main()
