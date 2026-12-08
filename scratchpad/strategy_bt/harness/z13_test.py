"""Unit and deliberate corruption checks for the Z13 reconciliation."""
import json
from math import log1p
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pandas as pd

from z13_audit import compare, coordinate, delta, plan, summarize, verified_part, year_adjustment
from ba5_common import digest


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.cell = dict(lookback=20, threshold=.5, modules=["funding", "atr_stop"])
        self.prior = dict(v21="prior", cell=self.cell, excess_vs_benchmark=.1,
                          benchmarks={"BTC": {"excess_cagr": .1}})
        self.row = dict(cell_id="cloud", cell=json.dumps(dict(self.cell, top_k=3, sample="full")),
                        evidence=json.dumps(self.prior))

    def test_coordinate_defaults_and_dimensions(self):
        self.assertEqual(coordinate(self.cell), coordinate(json.loads(self.row["cell"])))
        for key, value in (("top_k", 2), ("delay", 2), ("sample", "symbol_0"), ("cost", 2)):
            with self.subTest(key=key):
                self.assertNotEqual(coordinate(self.cell), coordinate(dict(self.cell, **{key: value})))

    def test_parity_detects_benchmark_mutation(self):
        self.assertEqual(compare([self.row], [self.prior])["max_abs"], 0)
        mutated = dict(self.prior, benchmarks={"BTC": {"excess_cagr": .2}})
        self.assertEqual(compare([self.row], [mutated])["different"], 1)
        with self.assertRaises(ValueError):
            delta({"BTC": .1}, {"ALT_EW": .1})

    def test_year_exclusion_respects_return_date_and_benchmark(self):
        days = pd.to_datetime(["2020-12-30", "2020-12-31", "2021-01-01", "2022-01-01"])
        bench = pd.Series([1, 1.01, 1.111, 1.111], index=days)
        run = SimpleNamespace(grid=SimpleNamespace(market="coin"),
                              evaluate=SimpleNamespace(benchmarks={"BTC": bench}))
        evidence = {"benchmarks": {"BTC": {"days": 3, "dates": ["2020-12-30", "2022-01-01"]}},
                    "year_metrics": {"BTC": {"excess_by_year": {"2020": 0., "2021": log1p(.3),
                                                               "2022": log1p(.01)}}}}
        actual = year_adjustment(run)(evidence)["BTC"]
        self.assertAlmostEqual(actual, 1.01**365 - 1.01**182.5)
        evidence["benchmarks"]["BTC"]["days"] = 4
        with self.assertRaises(ValueError):
            year_adjustment(run)(evidence)

    def test_merge_plan_keeps_id_and_resolves_unscored_admission(self):
        market = "coin"
        run = SimpleNamespace(grid=SimpleNamespace(market=market, group_size=16),
                              part=lambda _: "part", batch="batch", fingerprints={"full": "data"})
        row = dict(self.row, ordinal=0, v2="v2", versions="{}", data_hash="data",
                   market=market, status="ok", error=None)
        row["cell"] = json.dumps(dict(self.cell, sample="full", cost=1, delay=1, top_k=3))
        manifest = {"parts": {"part": {"cpu_seconds": 3., "cells": 1}}}
        fresh, upgrades, _, skipped, _ = plan(run, [row], manifest, {}, ())
        self.assertEqual((len(fresh), len(upgrades), skipped), (1, 0, {}))
        existing = {"cloud": dict(fresh[0], scope="z8:coin", status="UNTESTED", excess=None)}
        fresh, upgrades, _, skipped, _ = plan(run, [row], manifest, existing, ())
        self.assertEqual((len(fresh), len(upgrades), skipped), (0, 1, {}))
        self.assertEqual(upgrades[0]["scope"], "z8:coin")
        existing["cloud"] = upgrades[0]
        fresh, upgrades, _, skipped, _ = plan(run, [row], manifest, existing, ())
        self.assertEqual((len(fresh), len(upgrades), skipped), (0, 0, {"id:z8:coin": 1}))
        existing["cloud"]["excess"] = .2
        with self.assertRaises(ValueError):
            plan(run, [row], manifest, existing, ())

    def test_summary_uses_full_arms_and_excludes_boundary_centers(self):
        from z8_k3_worker import AXES, Grid

        grid = Grid("coin", 3 * 9, axes=AXES)
        run = SimpleNamespace(grid=grid)
        rows = []
        for arm in ((1, 1), (2, 1), (1, 2)):
            for lookback in (5, 10, 15):
                for threshold in (-2., -1.5, -1.):
                    cell = dict(self.cell, lookback=lookback, threshold=threshold,
                                top_k=3, sample="full", cost=arm[0], delay=arm[1])
                    rows.append(dict(self.row, cell=json.dumps(cell)))
        with patch("z13_audit.year_adjustment", return_value=lambda _: {"BTC": -.01}):
            report = summarize(run, rows)
        self.assertEqual(report["counts"]["base"]["beat_all"], 9)
        self.assertEqual(report["counts"]["base"]["excluded"], 0)
        self.assertEqual(report["plateaus"], 1)
        self.assertEqual(report["joint"], 0)

    def test_legacy_duplicate_requires_verified_z1_score(self):
        key = coordinate(self.cell)
        run = SimpleNamespace(grid=SimpleNamespace(market="coin", group_size=16),
                              part=lambda _: "part", batch="batch")
        row = dict(self.row, ordinal=0, v2="v2", versions="{}", data_hash="data",
                   market="coin", status="ok", error=None)
        row["cell"] = json.dumps(dict(self.cell, sample="full", cost=1, delay=1))
        timing = {"parts": {"part": {"cpu_seconds": 1., "cells": 1}}}
        legacy = dict(benchmarks_json="{}", excess=.1, scope="k3:coin",
                      source="k3_pilot_20261207.json")
        with patch("z13_audit.prior_index", return_value={key: [legacy]}), patch(
                "z13_audit.index_source", return_value={key: self.prior}):
            fresh, _, _, skipped, _ = plan(run, [row], timing, {}, (("z1", {}),))
            self.assertEqual((fresh, skipped), ([], {"k3:coin": 1}))
            fresh, _, _, _, _ = plan(run, [row], timing, {}, ())
            existing = {"cloud": fresh[0]}
            _, _, aliases, skipped, _ = plan(run, [row], timing, existing, (("z1", {}),))
            self.assertEqual(len(aliases), 1)
            self.assertFalse(aliases[0]["denominator"])
            self.assertEqual(skipped, {"historical_k3_alias": 1})
            self.prior["benchmarks"]["BTC"]["excess_cagr"] = .2
            fresh, _, _, skipped, _ = plan(run, [row], timing, {}, (("z1", {}),))
            self.assertEqual((len(fresh), skipped), (1, {}))

    def test_mutated_part_receipt_and_id(self):
        run = SimpleNamespace(part=lambda _: "z8_coin_test.parquet",
                              decode=lambda *_: [{"cell_id": "original"}])
        part = b"synthetic"
        saved = dict(sha256=digest(part), cpu_seconds=1., wall_seconds=2.,
                     cells=1, cell_ids=["original"], failed_ids=[])
        root = Path("unused")

        def capture(blob, sidecar, recomputed):
            return (patch("z13_audit.read", side_effect=[blob, json.dumps(sidecar)]),
                    patch("z13_audit.receipt", return_value=recomputed))

        read_mock, rec_mock = capture(part, saved, saved)
        with read_mock, rec_mock:
            self.assertEqual(verified_part(root, run, 0, saved), [{"cell_id": "original"}])
        mutations = ((part + b"x", saved, saved), (part, dict(saved, cells=2), saved),
                     (part, saved, dict(saved, cell_ids=["forged"])))
        for blob, sidecar, recomputed in mutations:
            read_mock, rec_mock = capture(blob, sidecar, recomputed)
            with self.subTest(sidecar=sidecar), read_mock, rec_mock, self.assertRaises(ValueError):
                verified_part(root, run, 0, saved)


if __name__ == "__main__":
    unittest.main(verbosity=2)
