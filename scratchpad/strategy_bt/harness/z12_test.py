"""Z12 guards and checkpoint mutations using pinned TRAIN snapshots."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

from ba5_common import atomic, data, digest, encode
import z12_standalone_run as standalone
from z12_make_job import spec_from_z11
from z12_standalone_run import (Deadline, declaration, execute, part_paths, prepare,
                                read, receipt, snapshot_name)


class Z12Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = data("cache/z11_20261208")
        cls.root = data("cache/z12_20261208")
        cls.root.mkdir(parents=True, exist_ok=True)
        cls.spec = spec_from_z11(cls.source, 90, 2, {"coin": 17, "us": 1})
        cls.spec["grids"].pop()

    def setUp(self):
        # Keep test fixtures under the data root and preserve evidence for inspection.
        self.root_case = Path(tempfile.mkdtemp(prefix="z12_test_", dir=self.root))
        self.root_case = self.root / self.root_case.name
        self.batch = self.root_case / "batch.json"
        atomic(self.batch, encode(self.spec))
        self.out = self.root_case / "results"

    def test_guard_exact_env(self):
        env = {**os.environ}
        env.pop("TRADING_DATA_DIR")
        cmd = [sys.executable, "-B", str(Path(__file__).with_name("z12_standalone_run.py")),
               str(self.source), str(self.batch), str(self.out)]
        result = subprocess.run(cmd, env=env, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"must exactly equal", result.stderr)
        self.assertFalse(self.out.exists())

    def test_guard_rejects_symlink_and_unsupported_market(self):
        link = self.root_case / "link"
        link.symlink_to(self.source)
        with self.assertRaisesRegex(RuntimeError, "crosses a symlink"):
            execute(link, self.batch, self.out, 1)
        spec = deepcopy(self.spec)
        spec["grids"][0]["market"] = "kr"
        with self.assertRaisesRegex(ValueError, "market"):
            list(declaration(spec))

    def test_mutation_input_bit(self):
        entry = self.spec["grids"][0]
        name = snapshot_name(entry["market"])
        blob = bytearray(read(self.source / name, entry["input_bytes"]))
        blob[len(blob) // 2] ^= 1
        atomic(self.root_case / name, bytes(blob))
        with self.assertRaisesRegex(ValueError, "snapshot SHA-256"):
            prepare(self.root_case, self.spec, Deadline(10))

    def test_mutation_date_axis_with_recomputed_sha(self):
        original = self.spec["grids"][0]
        name = snapshot_name(original["market"])
        parquet = pq.ParquetFile(BytesIO(read(self.source / name, original["input_bytes"])))
        meta = json.loads(parquet.schema_arrow.metadata[b"z8_input"])
        for axis in ("dates", "reference", "labels"):
            with self.subTest(axis=axis):
                changed = deepcopy(meta)
                if axis == "dates":
                    changed["dates"][-1] = "2023-11-07"
                elif axis == "reference":
                    changed["benchmark_dates"]["BTC"][-1] = "2026-06-01"
                else:
                    changed["labels"][-1][0] = "2023-11-07"
                # A null synthetic payload proves metadata rejection happens first.
                table = pa.table({field.name: pa.array([None], type=field.type)
                                  for field in parquet.schema_arrow})
                stream = BytesIO()
                pq.write_table(table.replace_schema_metadata({b"z8_input": encode(changed)}), stream)
                blob = stream.getvalue()
                atomic(self.root_case / name, blob)
                spec = deepcopy(self.spec)
                spec["grids"][0].update(input_sha256=digest(blob), input_bytes=len(blob))
                with self.assertRaisesRegex(ValueError, "dates exceed TRAIN"):
                    prepare(self.root_case, spec, Deadline(10))

    @staticmethod
    def fake_part(run, group):
        rows = [dict(run.expected(ordinal), status="ok",
                     evidence='{"excess_vs_benchmark":0}', error=None)
                for ordinal in run.grid.ordinals(group)]
        stream = BytesIO()
        pq.write_table(pa.Table.from_pylist(rows, schema=run.schema), stream, compression="zstd")
        return stream.getvalue()

    def test_deadline_resume_and_checkpoint_mutation(self):

        source_run, = prepare(self.source, self.spec, Deadline(90))
        self.out.mkdir()
        part, sidecar = part_paths(self.out, source_run, 0)
        blob = self.fake_part(source_run, 0)
        atomic(sidecar, encode(receipt(source_run, 0, blob, 0, 0)))
        atomic(part, blob)
        atomic(self.out / "z12_binding.json", encode(dict(
            spec={"grids": self.spec["grids"]}, batches=[source_run.batch])))
        parallel = standalone.parallel

        def short_evaluation(*args):
            deadline = args[-1]
            deadline.end = time.monotonic() + 1.5
            signal.setitimer(signal.ITIMER_REAL, 1.5)
            start = time.monotonic()
            try:
                return parallel(*args)
            finally:
                self.assertLess(time.monotonic() - start, 4)

        with patch.object(standalone, "parallel", short_evaluation):
            result = execute(self.source, self.batch, self.out, 1)
        self.assertEqual(result["state"], "deadline")
        self.assertEqual(result["evaluated_cells"], 16)
        self.assertEqual(result["ledger"]["cells_counted_in_denominator"], 17)
        name = "z8_coin_00000000.parquet"
        committed = read(self.out / name, 1024**2)
        atomic(self.batch, encode(self.spec))

        result = execute(self.source, self.batch, self.out, 1)
        self.assertEqual(result["state"], "complete")
        self.assertEqual(result["evaluated_cells"], 17)
        self.assertEqual(result["g_pass"], 0)
        self.assertEqual(read(self.out / name, 1024**2), committed)

        sidecar = self.out / "z8_coin_00000000.receipt.json"
        forged = json.loads(read(sidecar, 8192))
        forged["sha256"] = "0" * 64
        atomic(sidecar, encode(forged))
        with self.assertRaisesRegex(ValueError, "SHA-256 or receipt mismatch"):
            execute(self.source, self.batch, self.out, 1)

    def test_mutation_duplicate_or_invalid_scenario(self):
        for arm in (["full", True, 1], ["full", 1, 0], ["full", 1, 1]):
            with self.subTest(arm=arm):
                spec = deepcopy(self.spec)
                spec["grids"][0]["scenarios"].append(arm)
                with self.assertRaises(ValueError):
                    list(declaration(spec))


if __name__ == "__main__":
    unittest.main(verbosity=2)
