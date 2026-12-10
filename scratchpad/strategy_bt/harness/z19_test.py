"""Exercise Z19's grid, replay and timing invariants on synthetic inputs."""
import json
from io import StringIO
import unittest
import sys
from types import SimpleNamespace
from unittest.mock import patch

from rm0_contract import TrialState
from z14_run import reason
from z17_merge import pin_row
from z19_analysis import choose_replays, neighbors, receipts, regions, roster
from z19_merge import alias_row, disposition
from z19_overlap import alias_changes


def row(metrics):
    return dict(key="id", v2="identity", data_hash="snapshot", denominator=True,
                status="SCREENED", metrics_json=json.dumps(metrics))


def prior(record, state=TrialState.SCREENED):
    return pin_row(record), 1, "fixture", record["v2"], record["data_hash"], record["denominator"], state


class Z19Test(unittest.TestCase):
    def test_first_failure_and_zero_are_preserved(self):
        codes = ("NO_EDGE", "COST_FRAGILE", "DELAY_FRAGILE", "YEAR_DEPENDENT", "SPLIT_FAIL")
        for i, code in enumerate(codes):
            self.assertEqual(reason([1] * i + [0] * (len(codes) - i), 0), "PRUNED_" + code)
        self.assertEqual(reason([1] * 5, 5), "PRUNED_ISOLATED")
        self.assertEqual(reason([1] * 5, 6), "KEEP")

    def test_adjacent_ticks_not_wide_offsets_or_other_top(self):
        p = (20, 80, 2, ("atr_stop",))
        local = {p: 2, (21, 81, 2, p[-1]): 1, (20, 79, 2, p[-1]): .999,
                 (20, 84, 2, p[-1]): 9, (19, 79, 3, p[-1]): 9}
        self.assertEqual(neighbors(p, local), 1)

    def test_regions_do_not_bridge_failed_points_or_diagonals(self):
        points = [(20, 1, "KEEP"), (20, 1.0125, "KEEP"), (21, 1.025, "KEEP"),
                  (20, 1.025, "PRUNED_ISOLATED")]
        rows = [dict(key=(n, t, 2, ["atr_stop"]), status=s) for n, t, s in points]
        self.assertEqual([len(g) for g in regions(rows)], [2, 1])

    def test_insert_promote_and_repeat(self):
        evaluated = row({"score": 0.5})
        self.assertEqual(disposition(evaluated, None, None), "new")
        self.assertEqual(disposition(evaluated, prior(evaluated, TrialState.UNTESTED), None),
                         "upgraded")
        self.assertEqual(disposition(evaluated, prior(evaluated), None), "replay")
        self.assertEqual(disposition(evaluated, prior(alias_row(evaluated)), None), "alias")

    def test_sample_reuse_checks_scores_and_ignores_diagnostics(self):
        sample = row({"score": 0.5, "y3_cpu_seconds": 1})
        evaluated = row({"score": 0.5, "y3_cpu_seconds": 2})
        self.assertEqual(disposition(evaluated, prior(sample), sample), "sample")
        rounded = row({"score": 0.5000000000000001, "y3_cpu_seconds": 2})
        aws = row({"score": 0.5, "metrics": {"closed_episodes": 10}})
        local = row({"score": 0.5, "metrics": {"closed_episodes": 9}})
        self.assertEqual(disposition(aws, prior(local), local), "sample")
        self.assertEqual(disposition(rounded, prior(sample), sample), "sample")
        for changed in (dict(evaluated, data_hash="different"), row({"score": 0.6})):
            with self.assertRaises(ValueError):
                disposition(changed, prior(sample), sample)

    def test_alias_keeps_historical_admission_and_is_idempotent(self):
        scored = row({"score": 0.5})
        previous = dict(scored, key="historical")
        store = SimpleNamespace(index={"id": prior(scored), "historical": prior(previous)})
        mapping = {"id": "historical"}
        alias, = alias_changes(store, [scored], mapping, {})
        self.assertFalse(alias["denominator"])
        store.index["id"] = prior(alias)
        self.assertEqual(alias_changes(store, [scored], mapping, {}), [])
        store.index["historical"] = prior(dict(previous, denominator=False))
        with self.assertRaises(ValueError):
            alias_changes(store, [scored], mapping, {})

    def test_unmatched_scored_id_and_denominator_are_rejected(self):
        evaluated = row({"score": 0.5})
        with self.assertRaises(ValueError):
            disposition(evaluated, prior(row({"score": 0.6})), None)
        with self.assertRaises(ValueError):
            disposition(dict(evaluated, denominator=False), None, None)

    def test_roster_dedup_and_replay_ceiling(self):
        def candidate(cid, margin):
            return dict(base_id=cid, margins=[margin], status="KEEP", key=(20, margin, 2, []))

        old = candidate("old", .1)
        batch = [old, candidate("mid", .2), candidate("best", .3)]
        entries = roster([("r2", "coin", [old])], batch)
        with patch("z19_analysis.LIMIT", 2):
            self.assertEqual([r["base_id"] for _, _, r in choose_replays(entries)],
                             ["old", "best"])

    def test_part_weighting_and_count_mutation(self):
        part = dict(cells=4, cpu_seconds=8, timing={
            "precision": dict(cells=3, cpu_seconds=3),
            "expansion": dict(cells=1, cpu_seconds=4)})
        manifest = dict(parts={"z8_coin_00000000.parquet": part}, evaluated_cells=4,
                        ledger=dict(cpu_seconds=8), wall_seconds=3)
        areas = receipts(None, manifest, False)["areas"]
        self.assertEqual(areas["precision"]["cpu"], 6)
        self.assertEqual(areas["expansion"]["timed_seconds_per_cell"], 4)
        part["timing"]["precision"]["cells"] = 4
        with self.assertRaises(ValueError):
            receipts(None, manifest, False)


def mutations():
    cases = [
        ("wide grid", "neighbors", lambda point, effects: 8,
         "test_adjacent_ticks_not_wide_offsets_or_other_top"),
        ("double count", "disposition", lambda row, prior, sample: "new",
         "test_insert_promote_and_repeat"),
        ("score mismatch ignored", "disposition", lambda row, prior, sample: "sample",
         "test_sample_reuse_checks_scores_and_ignores_diagnostics"),
        ("unbounded replay", "choose_replays", lambda keep: keep,
         "test_roster_dedup_and_replay_ceiling"),
    ]
    for name, target, mutant, test in cases:
        with patch.object(sys.modules[__name__], target, mutant):
            result = unittest.TextTestRunner(stream=StringIO()).run(Z19Test(test))
        if len(result.failures) != 1 or result.errors:
            raise RuntimeError(f"mutation was not detected: {name}")
        print(f"detected: {name}")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Z19Test)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        sys.exit(1)
    mutations()
