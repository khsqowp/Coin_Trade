"""Small read-only parity tests and pin mutations for Z56."""
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch

import z56_replay as replay
import z28_analysis
import z30_analysis
import z31_analysis
from z27_analysis import holm


class Prefix:
    def __init__(self, db, size):
        self.db = db
        self.size = size

    def execute(self, query, parameters=()):
        return self.db.execute(query + " LIMIT ?", (*parameters, self.size))


class Checks(unittest.TestCase):
    def test_pins(self):
        self.assertEqual(replay.count(), 7263586)
        for key in ("PIN", "LEDGER"):
            with patch.object(replay, key, "0" * 64), self.assertRaises(ValueError):
                replay.count()

    def test_holm_stops(self):
        n = replay.count()
        self.assertEqual(holm([(0.01, "b"), (1e-10, "a")], n), {"a"})
        with self.assertRaises(ValueError):
            holm([], 0)

    def test_projection(self):
        for z, module in ((28, z28_analysis), (30, z30_analysis), (31, z31_analysis)):
            with self.subTest(lane=z):
                path = replay.source(z, f"z{z}_merged.sqlite3")
                with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
                    prefix = Prefix(db, 28)
                    if z == 31:
                        fn = module.load_settings
                        args = (prefix,)
                        def evaluate(loader):
                            return module.evaluate_funnel(loader(*args)[0], replay.count())
                        self.assertEqual(evaluate(fn), evaluate(replay.projected(fn, z)))
                    else:
                        fn = module.process
                        _, _, run, _ = module.prepare_job(replay.source(z, f"job_r{z-13}"))
                        args = (prefix, module.year_adjustment(run))
                        self.assertEqual(fn(*args), replay.projected(fn, z)(*args))


if __name__ == "__main__":
    unittest.main()
