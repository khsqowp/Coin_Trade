"""Synthetic and mutation regressions for R12. No market data access."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np

from ba5_common import SCOPE, atomic, data, digest, encode
from rm2_null import bootstrap_mean_null, tape_digest
from z25_analysis import denominator
from z25_common import BASELINE, DRAW, METHODS, seed, validate
from z25_merge import bounds, merge
from z25_run import Stream, inventory, receipt_name, run_stream

BINDING = "e" * 64
CID = "a" * 64


def fixture(values=None):
    if values is None:
        values = np.random.default_rng(11).normal(0.001, 0.01, 60)
    count = [bootstrap_mean_null(values, paths=DRAW, seed=seed(CID, method),
                                 method=method).exceedances for method in METHODS]
    dates = ["2023-01-01", "2023-03-02"]
    return dict(id=CID, market="coin", dates=dates, tape=list(values), tape_sha256=tape_digest(values),
                prefix_exceedances=count, dsr_discount=0, reference="BTC",
                arms=[dict(benchmarks={"BTC": {"dates": dates[:]}}) for _ in range(7)])


class Tests(unittest.TestCase):
    def setUp(self):
        root = data("cache/z25_20261214/tmp")
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(self.temp.cleanup)
        # tempfile canonicalizes its caller's dir; construct the lexical HDD alias.
        self.folder = data(root / Path(self.temp.name).name)
        self.row = fixture()

    def draw(self, method, total=DRAW, deadline=None):
        run_stream((self.row, method, total, BINDING, self.folder,
                    deadline if deadline is not None else time.monotonic() + 120))

    def bundle(self):
        return dict(scope=SCOPE, baseline=BASELINE, representatives=[self.row])

    def test_exact_stream_resume(self):
        with patch("z25_run.CHUNK", DRAW):
            for method in METHODS:
                self.draw(method)
                receipt = self.folder / receipt_name(CID, method, 0)
                first = receipt.read_bytes()
                self.draw(method, 2 * DRAW)
                self.assertEqual(receipt.read_bytes(), first)
            counts, _ = inventory(self.folder, self.bundle(), BINDING, 2 * DRAW)
        for method in METHODS:
            expected = bootstrap_mean_null(self.row["tape"], paths=2 * DRAW,
                                           seed=seed(CID, method), method=method)
            self.assertEqual(counts[CID][method], dict(paths=2 * DRAW, exceedances=expected.exceedances))

    def test_signal_recovery(self):
        value = np.random.default_rng(925).normal(0.01, 0.004, 60)
        test = fixture(value)
        self.assertEqual(test["prefix_exceedances"], [0, 0])

    def test_null_false_positives(self):
        rng = np.random.default_rng(527)
        hits = 0
        for _ in range(96):
            counts = fixture(rng.normal(0.0, 0.01, 60))["prefix_exceedances"]
            hits += (max(counts) + 1) / (DRAW + 1) <= 0.05
        print(f"synthetic iid null rejections: {hits}/96", flush=True)
        self.assertLessEqual(hits, 10)

    def test_constant_tape(self):
        row = fixture(np.full(60, 0.03))
        self.assertEqual([Stream(row, method).draw() for method in METHODS], [DRAW, DRAW])

    def test_partial_bounds_and_deadline(self):
        self.draw("fixed", deadline=time.monotonic() - 1)
        self.assertFalse(list(self.folder.iterdir()))
        self.assertEqual(bounds({"fixed": {"paths": 40, "exceedances": 2},
                                 "stationary": {"paths": 30, "exceedances": 1}}, 100), (3/101, 72/101))

    def test_source_merge_pins_and_floor(self):
        path = self.folder / "merge.json"
        for n in (BASELINE - 1, BASELINE + 16):
            raw = encode(dict(shared=dict(sha256=BINDING, summary=dict(cells_counted_in_denominator=n))))
            atomic(path, raw)
            with self.assertRaises(ValueError):
                denominator(path, "f" * 64)
            if n < BASELINE:
                with self.assertRaises(ValueError):
                    denominator(path, digest(raw))
            else:
                self.assertEqual(denominator(path, digest(raw)), BASELINE + 16)

    def test_mutant_holdout_arm(self):
        self.row["arms"][6]["benchmarks"]["BTC"]["dates"][1] = "2023-11-07"
        with self.assertRaises(ValueError):
            validate(self.bundle())

    def test_mutant_duplicate_id(self):
        bundle = self.bundle()
        bundle["representatives"].append(self.row)
        with self.assertRaises(ValueError):
            validate(bundle)

    def test_mutant_prefix(self):
        self.row["prefix_exceedances"][0] += 1
        with self.assertRaisesRegex(ValueError, "historical prefix"):
            self.draw("stationary")

    def test_mutant_receipt_tampering(self):
        self.draw("fixed")
        path = self.folder / receipt_name(CID, "fixed", 0)
        wrapper = json.loads(path.read_bytes())
        wrapper["receipt"]["exceedances"] += 1
        atomic(path, encode(wrapper))
        with self.assertRaisesRegex(ValueError, "invalid receipt"):
            inventory(self.folder, self.bundle(), BINDING, DRAW)

    def test_mutant_gap(self):
        with patch("z25_run.CHUNK", DRAW):
            self.draw("fixed", 2 * DRAW)
            path = self.folder / receipt_name(CID, "fixed", 0)
            path.rename(path.with_suffix(".hidden"))
            with self.assertRaisesRegex(ValueError, "non-contiguous"):
                inventory(self.folder, self.bundle(), BINDING, 2 * DRAW)

    def test_resume_repairs_transfer_gap(self):
        with patch("z25_run.CHUNK", DRAW):
            self.draw("stationary", 2 * DRAW)
            later = self.folder / receipt_name(CID, "stationary", DRAW)
            original = later.read_bytes()
            first = self.folder / receipt_name(CID, "stationary", 0)
            first.rename(first.with_suffix(".hidden"))
            inventory(self.folder, self.bundle(), BINDING, 2 * DRAW, allow_gaps=True)
            self.draw("stationary", 2 * DRAW)
            self.assertEqual(later.read_bytes(), original)
            counts, _ = inventory(self.folder, self.bundle(), BINDING, 2 * DRAW)
            self.assertEqual(counts[CID]["stationary"]["paths"], 2 * DRAW)

    def test_mutant_manifest_hash(self):
        bundle = encode(self.bundle())
        atomic(self.folder / "z25_inputs.json", bundle)
        from z25_common import CHUNK, DEADLINE
        from z25_run import execute_locked
        batch = dict(bundle_sha256=digest(bundle), deadline_seconds=DEADLINE,
                     paths_per_method=DRAW, chunk_paths=CHUNK,
                     cpu_seconds_per_draw={CID: dict.fromkeys(METHODS, 0.1)})
        atomic(self.folder / "batch.json", encode(batch))
        binding = digest(encode(batch))
        execute_locked(self.folder, batch, self.bundle(), binding, 1, time.monotonic() + 120)
        self.assertEqual(merge(self.folder, self.folder)["state"], "complete")
        manifest = self.folder / "manifest.json"
        manifest.write_bytes(manifest.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "manifest"):
            merge(self.folder, self.folder)


if __name__ == "__main__":
    unittest.main(verbosity=2)
