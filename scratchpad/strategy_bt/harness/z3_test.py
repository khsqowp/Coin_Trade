"""CLI byte regression and mutation tests on synthetic inputs."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

import numpy as np

import ba3_run
from z3_cli import legacy_source
from z3_route import Trials, ba1_cell, ba1_hash, threshold_block
from z3_parity import k1_parity, plugin_rows, us_plugin_fixture
import y1_route

BASE = "a819d6ba713d7eab9e71390b92c0c19b61bf0264"
REPO = Path(__file__).resolve().parents[3]


def baseline(path, module):
    raw = subprocess.check_output(["git", "show", f"{BASE}:{path.relative_to(REPO)}"], cwd=REPO)
    if legacy_source(path) != raw:
        raise AssertionError("legacy fingerprint differs from the pinned Git blob")
    namespace = {"__name__": module.__name__, "__file__": str(path)}
    exec(compile(raw, str(path), "exec"), namespace)
    return raw, namespace


def hashes(directory):
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in directory.iterdir() if p.is_file()}


class Z3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from research_paths import require_trading_data_dir, require_within_trading_data

        root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        cls.work = require_within_trading_data(root / "cache" / ("z3_test_" + uuid4().hex))
        cls.work.mkdir()

    def test_ba1_cli_baseline_and_kernel(self):
        import ba1_batch
        import ba1_panel
        from ba1_test import config_for, fixture

        inputs = self.work.parent / "ba1_inputs" / self.work.name
        inputs.mkdir(parents=True)
        path = inputs / "synthetic.parquet"
        fixture(path)
        config = config_for(path)
        config.update(families={"CR-XSREV-DN": {"lookback": [5], "rebal_step": [3]}},
                      scenarios=[dict(cost=1, delay=0)])
        conf = self.work / "synthetic.json"
        conf.write_text(json.dumps(config))
        cli = Path(ba1_batch.__file__)
        raw, frozen = baseline(cli, ba1_batch)
        original = ba1_panel.checksum

        def reference_checksum(file):
            return sha256(raw).hexdigest() if file == cli else original(file)

        old, new = self.work / "ba1_old", self.work / "ba1_new"
        for command in ("grid", "run", "merge"):
            with patch.object(sys, "argv", [str(cli), command, str(conf), str(old)]), \
                    patch.object(ba1_panel, "checksum", reference_checksum):
                frozen["main"]()
            with patch.object(sys, "argv", [str(cli), command, str(conf), str(new)]):
                ba1_batch.main()
        self.assertEqual(hashes(old), hashes(new))
        print("BA1 SHA256", hashes(new))

        config, prepared, _ = k1_parity.coin_fixture()
        config["families"] = {"ba2_coin_funding_carry": {
            k: v[:1] for k, v in config["families"]["ba2_coin_funding_carry"].items()}}
        conf.write_text(json.dumps(config))
        out = self.work / "ba1_kernel"
        with patch.object(sys, "argv", [str(cli), "run", str(conf), str(out), "--engine", "kernel"]), \
                patch.object(ba1_panel, "prepare_panel", return_value=prepared):
            ba1_batch.main()
        result = json.loads((out / "z3_kernel.json").read_bytes())
        self.assertEqual(result["cells_counted_in_denominator"], 6)
        self.assertTrue(all(row["status"] == "OK" and row["path"] == "k1_plugin"
                            for row in result["rows"]))

    def test_ba3_cli_baseline_and_kernel(self):
        cli = Path(ba3_run.__file__)
        raw, frozen = baseline(cli, ba3_run)
        config = dict(axes=dict(entry=[50], exit=[30], tp=[.05], sl=[.02]),
                      folds=2, families=["momentum"], train_npz="synthetic.npz", market="coin",
                      train_end="2023-11-06", train_npz_sha256="synthetic")
        conf = self.work / "ba3_synthetic.json"
        conf.write_text(json.dumps(config))
        panel = ba3_run.synthetic()
        old, new, kernel = [self.work / ("ba3_" + name) for name in ("old", "new", "kernel")]

        def argv(out):
            return ["--out", str(out), "--config", str(conf)]

        read_bytes = Path.read_bytes

        def reference_read_bytes(path):
            return raw if path == cli else read_bytes(path)

        with redirect_stdout(StringIO()), patch.object(ba3_run, "approved_calendar", return_value="synthetic"), \
                patch.object(ba3_run, "load_panel", return_value=panel):
            frozen.update(approved_calendar=ba3_run.approved_calendar, load_panel=ba3_run.load_panel)
            with patch.object(Path, "read_bytes", reference_read_bytes):
                frozen["main"](argv(old))
            ba3_run.main(argv(new))
            ba3_run.main(argv(kernel) + ["--engine", "kernel"])
        self.assertEqual(hashes(old), hashes(new))
        print("BA3 SHA256", hashes(new))
        result = json.loads((kernel / "z3_kernel.json").read_bytes())
        self.assertEqual(result["cells_counted_in_denominator"], 6)
        self.assertTrue(all(row["status"] == "OK" and row["path"] == "k1_tree"
                            for row in result["rows"]))
        import pyarrow.parquet as pq

        legacy_ids = {
            row["cell_id"] for path in new.glob("ba3_cells_*.parquet")
            for row in pq.read_table(path, columns=["cell_id", "stage"]).to_pylist()
            if row["stage"] == "exhaustive"
        }
        # This fixture's tiny default plan may use a walk phase only; reference
        # the legacy full-grid records directly in that case.
        if not legacy_ids:
            class Sink:
                def write_table(self, table):
                    legacy_ids.update(table.column("cell_id").to_pylist())

            score = ba3_run.score_for(panel, "momentum")
            ba3_run.exhaustive_checkpoint(Sink(), panel, score, "momentum",
                                          ba3_run.checked_axes(config["axes"]), 1, 0, 1)
        self.assertEqual({row["legacy_id"] for row in result["rows"]}, legacy_ids)

    def test_ba1_kernel_fee_mutation(self):
        args = (*us_plugin_fixture(), Trials())
        original = y1_route.AccountingKernel

        def cost_removed(panel, fees, *scenario):
            return original(panel, (0., 0.), *scenario)

        with patch.object(y1_route, "AccountingKernel", cost_removed):
            with self.assertRaises(AssertionError):
                plugin_rows(*args)

    def test_ba3_routing_and_mutation(self):
        panel = ba3_run.synthetic()
        score = ba3_run.score_for(panel, "momentum")
        rules = np.array([[50., 30., .05, .02]])
        args = (panel, score, "momentum", rules, 1., 2)
        with patch.object(y1_route, "evaluate_cell_v2", wraps=y1_route.evaluate_cell_v2) as route:
            self.assertEqual(threshold_block(*args, Trials())[0]["status"], "OK")
        route.assert_called_once()
        original = y1_route.evaluate_cell_v2

        def mutate(*args):
            result = original(*args)
            result["nav"][-1] += 2e-12
            return result

        with patch.object(y1_route, "evaluate_cell_v2", mutate):
            trials = Trials()
            self.assertEqual(threshold_block(*args, trials)[0]["status"], "FAILED")
            self.assertEqual(trials.ledger.summary()["cells_counted_in_denominator"], 1)

    def test_unsupported_cell_in_denominator(self):
        import ba1_batch

        config, panel = us_plugin_fixture()
        config["families"]["legacy-only"] = config["families"].pop("ba2_us_trend_regime")
        trials = Trials()
        _, cell = next(ba1_batch.iter_cells(config))
        result = ba1_cell(cell, panel, ba1_hash(panel), trials)
        self.assertEqual(result["status"], "NOT_COVERED")
        self.assertEqual(result["legacy_id"], cell["id"])
        self.assertEqual(trials.ledger.summary()["cells_counted_in_denominator"], 1)


if __name__ == "__main__":
    unittest.main()
