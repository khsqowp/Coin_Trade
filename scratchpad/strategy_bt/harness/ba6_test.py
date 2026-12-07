"""Synthetic invariants and executed source mutations for all BA6 modules."""
import inspect
import json
import math
from pathlib import Path
import textwrap
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

import ba6_effective_trials as trials
import ba6_gates as gates
from ba6_ingest import Batch, VERSION, digest, encode
from ba6_report import Analysis, markdown, registry_code
from ba6_surface import Surface, representatives

START, END = "2019-01-01", "2023-10-31"


def _make_consistent_tape(target_sharpe=3.0, n_obs=1500, ann=365):
    pattern = np.array([1.0 if i % 3 else -0.5 for i in range(n_obs)], dtype=float)
    z = (pattern - pattern.mean()) / pattern.std(ddof=1)
    sd = 0.005
    mu = (target_sharpe / math.sqrt(ann)) * sd
    r = mu + z * sd
    z_act = (r - r.mean()) / r.std(ddof=1)
    return (
        r.tolist(),
        float(math.sqrt(ann) * r.mean() / r.std(ddof=1)),
        float((z_act ** 3).mean()),
        float((z_act ** 4).mean() - 3.0),
    )


def row(slot, mode, cost=1, lag=1, plugin="example", evidence=True):
    core = dict(interface_version=VERSION, market="coin", plugin=plugin, params={"slot": slot},
                lag=lag, cost_mult=float(cost), delist_haircut=0.0, min_qvol_usd=0.0)
    payload = dict(core, universe_mode=mode)
    ids = dict(cell_id=digest(payload), pair_key=digest(core))
    tape, sh, sk, ku = _make_consistent_tape(target_sharpe=3.0, n_obs=1500, ann=365)
    metrics = dict(net_return=0.8, sharpe=sh, mdd=0.12, forced_delist_exits=0,
                   max_year_log_share=0.4, n_obs=len(tape), skew=sk, ex_kurt=ku)
    checks = dict(time_oos_pass=True, symbol_oos_pass=True, ex_event_year=2021,
                  ex_event_year_in_panel=True, ex_event_pass=True, ex_event_net=0.25,
                  ex_event_sharpe=1.1, symbol_half_a_symbols=["A", "B"],
                  symbol_half_b_symbols=["C", "D"])
    for name in ("time_first_half", "time_second_half", "symbol_half_a", "symbol_half_b"):
        checks[f"{name}_sharpe"], checks[f"{name}_excess"] = 1.1, 0.15
    return dict(payload, **ids, family_id=plugin.upper(), status="OK", counts_in_denominator=True,
                start=START, end=END, metrics=metrics if evidence else None,
                benchmarks=dict(static_ew_net=0.2, static_ew_sharpe=0.5) if evidence else None,
                oos_checks=checks if evidence else None,
                null_stats=dict(n_shifts=1000, n_unique_sampled_shifts=1000,
                                null_resolution_warning=False, null_skipped=False,
                                min_achievable_p=1/1001, net_exceed=0, sharpe_exceed=0, emp_p_net=1/1001,
                                emp_p_sharpe=1/1001) if evidence else None,
                return_calendar_id="synthetic/common" if evidence else None,
                daily_returns=tape if evidence else None)


def fixture():
    return [row(slot, mode, cost, lag) for slot in range(3)
            for mode in ("survivor_only", "with_delisted") for cost, lag in gates.SCENARIOS]


def in_memory(rows, planned=None):
    obj = Batch.__new__(Batch)
    obj.market, obj.start, obj.end, obj.key, obj.prior = "coin", START, END, "cell_id", 0
    expected = list(planned) if planned is not None else [r["cell_id"] for r in rows]
    obj.expected, obj.count = set(expected), len(expected)
    obj.manifest = {"axes": {"example": {"slot": [0, 1, 2]}}, "synthetic": True}
    obj._batches = lambda: iter(pa.Table.from_pylist(rows).to_batches(max_chunksize=7))
    return obj


def mutate(fn, old, new):
    source = textwrap.dedent(inspect.getsource(fn))
    assert source.count(old) == 1, old
    scope = dict(fn.__globals__)
    exec(compile(source.replace(old, new), "<ba6 mutation>", "exec"), scope)
    return scope[fn.__name__]


class BA6Tests(unittest.TestCase):
    def test_pipeline_selection_and_order_invariance(self):
        rows = fixture()
        # The edge can be stronger than the interior. It cannot win by peak score.
        tape45, sh45, sk45, ku45 = _make_consistent_tape(target_sharpe=4.5, n_obs=1500, ann=365)
        for entry in rows:
            if entry["params"]["slot"] == 0:
                entry["metrics"]["sharpe"] = sh45
                entry["metrics"]["skew"] = sk45
                entry["metrics"]["ex_kurt"] = ku45
                entry["daily_returns"] = tape45
        result = Analysis(in_memory(rows)).run()
        reversed_result = Analysis(in_memory(rows[::-1])).run()
        self.assertEqual(encode(result), encode(reversed_result))
        self.assertEqual(result["cells_counted_in_denominator"], 18)
        self.assertEqual(result["gate_counts"]["plateau"], {"evaluated": 3, "passed": 1})
        self.assertEqual(result["candidates"][0]["params"], {"slot": 1})
        self.assertEqual(result["g_candidates"], 0)
        self.assertEqual(result["pair_counts"]["COMPARED"], 3)
        self.assertIn("18셀", markdown(result))
        generated = registry_code(result, Path("ba6_report.md"), Path("ba6_report.json"))
        exec(compile(generated, "<generated registry>", "exec"), {"__name__": "import_only"})
        with self.assertRaises(SystemExit):
            exec(compile(generated, "<generated registry>", "exec"), {"__name__": "__main__"})

    def test_missing_duplicate_failure_and_payload_claims(self):
        rows = fixture()
        ids = [r["cell_id"] for r in rows]
        with self.assertRaisesRegex(ValueError, "missing 1"):
            Analysis(in_memory(rows[:-1], ids)).run()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            Analysis(in_memory([*rows, rows[0]], ids)).run()
        rows[0]["status"] = "FAILED"
        self.assertEqual(Analysis(in_memory(rows)).run()["families"]["EXAMPLE"]["failed"], 1)
        rows[0]["counts_in_denominator"] = False
        with self.assertRaisesRegex(ValueError, "denominator"):
            Analysis(in_memory(rows)).run()

    def test_causal_scope_stops_before_opening_shard(self):
        spec = dict(market="coin", train_start=START, train_end="2023-11-07",
                    interface_version=VERSION, scope="TRAIN")
        with (patch.object(Path, "read_text", return_value=json.dumps(spec)),
              patch.object(Path, "open", side_effect=AssertionError("opened future artifact"))):
            with self.assertRaisesRegex(ValueError, "TRAIN"):
                Batch("ba6_scope_fixture.json")
        rows = fixture()
        rows[-1]["end"] = "2026-06-01"
        rows[-1]["status"] = "FAILED"
        with self.assertRaisesRegex(ValueError, "declared TRAIN"):
            Analysis(in_memory(rows)).run()

    def test_split_provenance_sensitivity(self):
        entry = row(1, "with_delisted")
        checks = gates.local_gates(entry, gates.null_p(entry))
        self.assertTrue(all(checks.values()))
        entry["oos_checks"]["time_second_half_excess"] = -0.03
        updated = gates.local_gates(entry, gates.null_p(entry))
        self.assertEqual([key for key in checks if checks[key] != updated[key]], ["time_halves"])
        entry["oos_checks"]["symbol_half_b_symbols"] = ["B", "D"]
        self.assertFalse(gates.local_gates(entry, gates.null_p(entry))["symbol_halves"])
        entry["earlier_period"] = dict(entry, status="OK", end="2020-01-01")
        self.assertFalse(gates.local_gates(entry, gates.null_p(entry))["earlier_period_if_available"])

    def test_pair_and_stress_must_share_context(self):
        rows = fixture()
        for entry in rows:
            if entry["params"]["slot"] != 1:
                continue
            if gates.SCENARIOS[1] == (entry["cost_mult"], entry["lag"]):
                entry["end"] = "2022-12-31"
            if entry["universe_mode"] == "survivor_only" and entry["lag"] == 1 and entry["cost_mult"] == 1:
                entry["metrics"]["sharpe"] += .2
        result = Analysis(in_memory(rows)).run()
        self.assertEqual(result["candidate_count"], 0)
        self.assertEqual(result["pair_counts"]["SURVIVORSHIP_FLAG"], 1)
        self.assertTrue(result["survivorship_examples"][0]["SURVIVORSHIP_FLAG"])
        self.assertEqual(result["gate_counts"]["cost_2x"]["passed"], 2)

    def test_correlation_calendar_threshold_and_full_denominator(self):
        sample = trials.ReturnSample()
        entry = row(0, "with_delisted")
        sample.add("a", entry)
        sample.add("b", entry)
        sample.add("c", dict(entry, return_calendar_id="alternate"))
        sample.add("d", dict(entry, daily_returns=[-x for x in entry["daily_returns"]]))
        sample.add("e", dict(entry, end="2022-01-01"))
        self.assertEqual(sample.estimate(10)["effective_trials"], 9)
        adj = trials.adjustments({"a": 1 / 1001}, 1_000_000, 5)["a"]
        self.assertEqual(adj[1], 1.0)
        self.assertLess(adj[3], .05)

    def test_ba1_compact_checkpoint_normalization(self):
        from ba1_panel import batch_identity

        config = dict(market="crypto", train_end=END, universe_modes=["survivor_only", "with_delisted"],
                      families={"example": {"slot": [0, 1, 2]}}, survivorship_gap=.05,
                      scenarios=[dict(cost=1, delay=0)])
        batch = in_memory([])
        batch.ba1_grid = config
        batch.manifest["ba1_batch"] = batch_identity(config)
        batch.count = 6
        batch._configure_ba1()
        sampler = batch.ba1.iter_cells(config)
        metrics = dict(net=.8, sharpe=3, mdd=.12, forced_delist_exits=0,
                       concentration=[.5], benchmark=.2)
        records = [dict(id=cid, status="ok", evidence=json.dumps(metrics)) for cid, _ in sampler]
        batch.expected = {record["id"] for record in records}
        table = pa.Table.from_pylist(records).replace_schema_metadata({b"ba1_batch": batch.manifest["ba1_batch"].encode()})
        buffer = pa.BufferOutputStream()
        pq.write_table(table, buffer)
        shard = pq.ParquetFile(pa.BufferReader(buffer.getvalue()))
        batch._batches = lambda: batch._ba1_batches(Path("ba1_part_00000000.parquet"), shard)
        result = Analysis(batch).run()
        self.assertEqual(result["cells_counted_in_denominator"], 6)
        self.assertEqual(result["candidate_count"], 0)
        self.assertEqual(result["pair_counts"]["COMPARED"], 3)

    def test_ba3_window_identity_and_missing_evidence(self):
        rows = [row(1, "with_delisted", evidence=False) for _ in range(2)]
        for index, entry in enumerate(rows, 1):
            entry.update(row_id=f"{index:032x}", fold=index, stage="coarse", window="train")
        batch = in_memory(rows, [entry["row_id"] for entry in rows])
        batch.key = "row_id"
        result = Analysis(batch).run()
        self.assertEqual(result["cells_counted_in_denominator"], 2)
        self.assertEqual(result["candidate_count"], 0)

    def test_mutation_ingest_drops_duplicate_check(self):
        rows = fixture()
        mutant = mutate(Batch.rows, "cid in seen or cid not in self.expected", "cid not in self.expected")
        with patch.object(Batch, "rows", mutant):
            result = Analysis(in_memory([*rows, dict(rows[0], status="FAILED")],
                                        [r["cell_id"] for r in rows])).run()
        self.assertNotEqual(sum(f["cells"] for f in result["families"].values()),
                            result["cells_counted_in_denominator"])

    def test_mutation_surface_uses_argmax(self):
        mutant = mutate(representatives, '-c["plateau"]["retained_neighbors"],\n'
                        '                                            -c["plateau"]["local_median"]',
                        '-c["sharpe"], -c["plateau"]["local_median"]')
        a = dict(id="a", cohort=("x",), plateau=dict(retained_neighbors=8, local_median=2),
                 coordinate=(1,), sharpe=2)
        b = dict(id="b", cohort=("x",), plateau=dict(retained_neighbors=2, local_median=1),
                 coordinate=(2,), sharpe=4)
        self.assertEqual(representatives([a, b])[0]["id"], "a")
        self.assertEqual(mutant([a, b])[0]["id"], "b")
        self.assertFalse(Surface({"x": [1, 2, 3]}).plateau((1,), {(1,): 3, (0,): 2})["pass"])

    def test_mutation_trials_ignores_full_denominator(self):
        mutant = mutate(trials.adjustments, "holm_adjust(raw, full)", "holm_adjust(raw, effective_holm)")
        raw = {"a": 1/1001}
        self.assertGreater(trials.adjustments(raw, 1_000_000, 1)["a"][1], .05)
        self.assertLess(mutant(raw, 1_000_000, 1)["a"][1], .05)

    def test_mutation_gates_accept_shallow_null(self):
        entry = row(1, "with_delisted")
        entry["null_stats"]["n_shifts"] = 999
        entry["null_stats"]["n_unique_sampled_shifts"] = 999
        entry["null_stats"]["emp_p_net"] = entry["null_stats"]["emp_p_sharpe"] = 0.001
        entry["null_stats"]["min_achievable_p"] = 0.001
        mutant = mutate(gates.null_p, "n < 1000", "n < 999")
        self.assertEqual(gates.null_p(entry), 1)
        self.assertLess(mutant(entry), .05)

    def test_mutation_report_allows_survivor_through(self):
        mutant = mutate(Analysis.first_pass, 'row["universe_mode"] == "survivor_only"',
                        'row["universe_mode"] == "nonexistent"')
        normal = Analysis(in_memory(fixture()))
        normal.first_pass()
        with patch.object(Analysis, "first_pass", mutant):
            changed = Analysis(in_memory(fixture()))
            changed.first_pass()
        self.assertEqual(len(normal.anchors), 3)
        self.assertEqual(len(changed.anchors), 6)


if __name__ == "__main__":
    unittest.main()
