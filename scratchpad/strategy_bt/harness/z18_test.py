"""Synthetic Z18 checks with declaration, identity and grid mutations."""
from collections import Counter
import unittest
from unittest.mock import patch

from rm0_contract import TrialState
from z17_design import ATR_ALIAS, economic
from z17_merge import append, pin_row, projection
from z18_analysis import choose_replays, cluster_stats, coordinate, regions, signature_counts
from z18_merge import check_prior


def item(state):
    return dict(key="id", scope="z17:r4:coin", market="coin", v2="v2",
                data_hash="data", denominator=True, status=state, failure_code="",
                metrics_json="{}")


class FakeStore:
    def __init__(self, row):
        self.index = {row["key"]: projection(row, pin_row(row))}

    def append_chunk(self, rows):
        return len(rows)


class MergeTests(unittest.TestCase):
    def test_counted_declaration_upgraded_and_replayed(self):
        store = FakeStore(item("UNTESTED"))
        scored = item("SCREENED")
        with patch("z18_merge.rows", return_value=iter([scored])):
            self.assertEqual(check_prior(store, None), {"untested": 1})
        changes, replay = Counter(), Counter()
        append(store, [scored], changes)
        append(store, [scored], replay)
        self.assertEqual(changes, {"upgraded": 1})
        self.assertEqual(replay, {"replay_or_already_scored": 1})
        self.assertEqual(len(store.index), 1)
        self.assertEqual(store.index["id"][6], TrialState.SCREENED)

    def test_mutated_prior_identity_or_count_rejected(self):
        for mutation in ({"v2": "wrong"}, {"data_hash": "wrong"}, {"key": "unregistered"},
                         {"denominator": False}):
            with self.subTest(mutation=mutation):
                store = FakeStore(dict(item("UNTESTED"), **mutation))
                with patch("z18_merge.rows", return_value=iter([item("SCREENED")])):
                    with self.assertRaisesRegex(ValueError, "matching counted declaration"):
                        check_prior(store, None)

    def test_mutated_scored_evidence_rejected(self):
        store = FakeStore(item("SCREENED"))
        row = dict(item("SCREENED"), metrics_json='{"changed":1}')
        with patch("z18_merge.rows", return_value=iter([row])):
            with self.assertRaisesRegex(ValueError, "conflicts"):
                check_prior(store, None)


def setting(look, tick, combo=("atr_stop",), status="KEEP"):
    return dict(status=status, key=(look, tick / 80, 2, combo))


class AnalysisTests(unittest.TestCase):
    def test_economic_alias_is_only_economic_overlap(self):
        old = [setting(20, 2)]
        new = [setting(0, 2, ATR_ALIAS)]
        self.assertEqual(signature_counts(old, new, coordinate)["cross_distinct"], 0)
        self.assertEqual(signature_counts(old, new, lambda r: economic(coordinate(r)))["cross_distinct"], 1)

    def test_mutated_gap_and_failed_cell_do_not_connect_regions(self):
        rows = [setting(17, 2), setting(17, 4), setting(18, 4),
                setting(18, 8), setting(18, 6, status="PRUNED_ISOLATED")]
        self.assertEqual([part["coordinates"] for part in regions(rows)],
                         [[(17, 2), (17, 4), (18, 4)], [(18, 8)]])

    def test_replay_cap_preserves_r3_and_never_exceeds_300(self):
        rows = [(round_id, "coin", dict(base_id=f"{round_id}:{i}", margins=[i]))
                for round_id, count in (("r3", 94), ("r4", 350)) for i in range(count)]
        chosen = choose_replays(rows)
        self.assertEqual(len(chosen), 300)
        self.assertEqual(sum(r == "r3" for r, _, _ in chosen), 94)
        self.assertEqual(min(row["margins"][0] for r, _, row in chosen if r == "r4"), 144)

    def test_cluster_representatives_use_cumulative_denominator(self):
        tape = dict(market="coin", start="2020-01-01", end="2020-02-01",
                    return_calendar_id="btc", daily_returns=[-.01, .01] * 16)
        primary = {"old": tape, "new": tape, "other": dict(tape, return_calendar_id="alt")}
        effects = {"old": .2, "new": .3, "other": .1}
        with patch("z18_analysis.prefix_scores", return_value={}) as score:
            result = cluster_stats(list(primary), 1000, primary, primary, effects, {}, {}, 0.)
        self.assertEqual(result["full_paths"], 19999)
        self.assertEqual(result["effective"], 999)
        self.assertEqual(score.call_args.args[:3], (["new", "other"], 1000, 999))


if __name__ == "__main__":
    unittest.main()
