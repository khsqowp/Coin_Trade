"""Z11 offline unit tests and explicit corruptions. No market evaluation."""
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pandas as pd
import unittest

from ba5_common import SCOPE, digest, encode
from z11_compare import compare
from z11_plan import WINDOWS, declared_grid, estimates, snapshot_metadata
from z8_transport import grids


def fixture():
    declaration = []
    batches = {}
    for market in WINDOWS:
        grid = declared_grid(market)
        batch = digest(market.encode())
        declaration.append(dict(market=market, count=grid.total, group_size=grid.group_size,
                                axes=grid.space.declaration(), batch=batch))
        batches[batch] = {f"z8_{market}_00000000.parquet": dict(rows=16, bytes=1600)}
    plan = {"z8": dict(grids=declaration, promotion=dict(limit=0, mapping={}))}
    pin = digest(encode(plan))
    receipt = dict(plan=plan, plan_sha256=pin)
    manifest = dict(scope=SCOPE, g_eligible=False, batches=batches, batch_denominator=23912,
                    states=dict(SCREENED=31, FAILED=1, UNTESTED=23880))
    timing = dict(plan_sha256=pin, markets={m: dict(wall_seconds=4, cpu_seconds=8) for m in WINDOWS},
                  input_download_seconds=1, result_upload_seconds=2,
                  controller_download_seconds=1, end_to_end_seconds=12, cost_usd=.5, cost_final=False)
    return receipt, manifest, timing


class Tests(unittest.TestCase):
    def test_exact_cartesian_counts_and_no_duplicates(self):
        receipt, _, _ = fixture()
        for (grid, _), count in zip(grids(receipt["plan"]["z8"]), (19600, 4312), strict=True):
            self.assertEqual(grid.total, grid.space.total * len(grid.modules) * len(grid.arms))
            self.assertEqual(len({encode(grid.cell(i)) for i in range(grid.total)}), count)
            self.assertEqual(sum(len(grid.ordinals(i)) for i in range(grid.groups)), count)

    def test_cost_cases(self):
        faster, same = estimates(dict(coin=19600, us=4312))
        self.assertAlmostEqual(same["k3_seconds"], 3600, delta=1)
        self.assertAlmostEqual(same["expected_seconds"], 3720, delta=1)
        self.assertLess(faster["total_with_reserve_usd"], same["total_with_reserve_usd"])
        self.assertEqual(same["shards"], 12)

    def test_comparison_keeps_failures_and_missing(self):
        result = compare(*fixture())
        self.assertFalse(result["complete"])
        self.assertEqual(result["batch_denominator"], 23912)
        self.assertEqual(result["states"]["FAILED"], 1)
        self.assertEqual(result["markets"]["coin"]["cpu_seconds_per_cell"], .5)
        self.assertEqual(result["markets"]["us"]["cells_per_second"], 4)
        self.assertAlmostEqual(result["markets"]["us"]["throughput_vs_server"], 4 / 2.6)
        self.assertEqual(result["markets"]["us"]["bytes_per_cell"], 100)

    def test_complete(self):
        receipt, manifest, timing = fixture()
        for entry in receipt["plan"]["z8"]["grids"]:
            grid = declared_grid(entry["market"])
            manifest["batches"][entry["batch"]] = {
                f"z8_{grid.market}_{i:08d}.parquet": dict(rows=len(grid.ordinals(i)), bytes=1600)
                for i in range(grid.groups)}
        manifest["states"] = {"SCREENED": 23912}
        self.assertTrue(compare(receipt, manifest, timing)["complete"])

    def test_snapshot_boundary_mutations(self):
        days = pd.DatetimeIndex(["2020-11-01", "2023-10-31", "2023-11-01"])
        shape = (len(days), 54)
        mask = np.ones(shape, dtype=bool)
        mask[-1] = False
        panel = SimpleNamespace(dates=days, symbols=tuple(range(54)),
                                tradable=mask.copy(), eligible=mask.copy())
        views = SimpleNamespace(values={"close": np.where(mask, 1., np.nan)})
        labels = pd.Series("neutral", index=days[:-1])
        panels = {"full": (panel, views)}
        self.assertEqual(snapshot_metadata("coin", (panels, {}, labels, "BTC"))["last_bar"],
                         "2023-10-31")
        with self.assertRaisesRegex(ValueError, "TRAIN"):
            snapshot_metadata("coin", (panels, {"BTC": pd.Series(1., index=
                pd.DatetimeIndex(["2023-11-07"]))}, labels, "BTC"))
        views.values["close"][-1, 0] = 1.
        with self.assertRaisesRegex(ValueError, "settlement"):
            snapshot_metadata("coin", (panels, {}, labels, "BTC"))

    def test_mutations(self):
        receipt, manifest, timing = fixture()
        batches = deepcopy(manifest["batches"])
        batches[digest(b"coin")]["z8_coin_00000000.parquet"]["rows"] = 15
        cases = {
            "wrong_plan_pin": (receipt, manifest, timing | {"plan_sha256": "0" * 64}),
            "missing_batch": (receipt, manifest | {"batches": {}}, timing),
            "short_part": (receipt, manifest | {"batches": batches}, timing),
            "wrong_denominator": (receipt, manifest | {"batch_denominator": 32}, timing),
            "false_complete": (receipt, manifest | {"states": {"SCREENED": 23912}}, timing),
            "g_eligible": (receipt, manifest | {"g_eligible": True}, timing),
            "nan_cost": (receipt, manifest, timing | {"cost_usd": float("nan")}),
            "invalid_elapsed": (receipt, manifest, timing | {"end_to_end_seconds": 7}),
        }
        for mutation, documents in cases.items():
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                compare(*documents)


if __name__ == "__main__":
    unittest.main(verbosity=2)
