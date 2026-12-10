"""Z20 unit, adversarial inputs and bounded checkpoint/evaluator parity."""
import argparse
from dataclasses import replace
from hashlib import file_digest
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile
import unittest
from types import SimpleNamespace

from ba5_common import atomic, data, digest, encode, repo_root
from z12_standalone_run import Deadline
from z15_checkpoint import stage as stage_checkpoint
from z17_audit import read
from k2_compose import make_node
from z15_modules import refined_handles
from z17_tree import tree_factory as old_tree
from z19_merge import same_evidence
from z20_design import audit_run, canonical, choose, make_spec, root
from z20_plan import Plan, pack_points
from z20_run import declaration, execute, prepare
from z20_tree import tree_factory

ATR = ("k2_momentum", 1, False, "atr", False, False, 0)
HOLD = ("k2_momentum", 1, False, "none", False, True, 0)
BARE = (20, 3, 1, ())


class Tests(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(canonical((20, 5, 2, ("atr_stop",))), canonical((0, 5, 2, ATR)))
        self.assertEqual(canonical((20, 5, 2, (*ATR, "atr", 3))),
                         canonical((20, 5, 2, (*ATR[:3], "none", *ATR[4:], "atr", 3))))
        self.assertNotEqual(canonical((20, 5, 2, (*ATR, "atr", 3))),
                            canonical((20, 5, 2, ATR)))

    def test_nonbase_overlap_mutation(self):
        for arm in range(7):
            groups = choose([BARE], {(canonical(BARE), arm)})
            self.assertNotIn(canonical(BARE), {canonical(p) for group in groups.values() for p in group})

    def test_atr_and_holding_are_the_only_parameter_change(self):
        tree = tree_factory("coin")
        for family, axis, value, port, field in ((ATR, "atr", 3, "stop", "mult"),
                                                (HOLD, "hold", 7, "hold", "max_bars")):
            cell = dict(lookback=20, threshold=.0375, top_k=1, combination=family)
            baseline = old_tree("coin")(cell)
            updated = tree(dict(cell, combination=(*family, axis, value)))
            self.assertEqual(updated.params, baseline.params)
            for name, node in updated.children:
                prior = dict(baseline.children)[name]
                if name == "exit":
                    stop = dict(node.children)[port]
                    self.assertEqual(stop.params[field], value)
                    self.assertEqual(stop.params.keys(), dict(prior.children)[port].params.keys())
                else:
                    self.assertEqual(node.params, prior.params)
                    self.assertEqual(node.module.name, prior.module.name)

    def test_plan_out_of_grid_mutations(self):
        for family, coord in [((*ATR, "atr", 2), (0, 20, 3, 1)),
                              ((*ATR, "atr", 5.5), (0, 20, 3, 1)),
                              ((*HOLD, "hold", 31), (0, 20, 3, 1)),
                              (ATR, (0, 20, 161, 1))]:
            with self.subTest(family=family, coord=coord), self.assertRaises(ValueError):
                Plan("coin", {"families": [family], "points": pack_points([coord])}, ())

    def test_r6_merges_admitted_missing_and_replays(self):
        from z20_merge import reconcile
        from z17_merge import pin_row, projection

        class Store:
            def __init__(self):
                self.index = {}
            def append_chunk(self, rows):
                return len(rows)

        def row(status):
            return dict(key="a", v2="tree", data_hash="train", scope="z20:r6:coin",
                        market="coin", status=status, denominator=True,
                        metrics_json="{}", failure_code="")
        store = Store()
        missing, scored = row("UNTESTED"), row("SCREENED")
        self.assertEqual(reconcile(store, lambda: iter([missing]))["new"], 1)
        self.assertEqual(reconcile(store, lambda: iter([scored]))["upgraded"], 1)
        self.assertFalse(reconcile(store, lambda: iter([scored])))
        self.assertFalse(reconcile(store, lambda: iter([missing])))
        self.assertEqual(store.index["a"], projection(scored, pin_row(scored)))
        with self.assertRaises(ValueError):
            reconcile(store, lambda: iter([dict(scored, data_hash="different")]))

    def test_manifest_deadline_and_g_mutations(self):
        from z20_merge import validate
        from ba5_common import SCOPE

        run = SimpleNamespace(grid=SimpleNamespace(groups=2, total=2), batch="pin",
                              part=lambda index: f"p{index}")
        spec = {"grids": [{"market": "coin"}]}
        binding = dict(spec=spec, batches=["pin"])
        manifest = dict(scope=SCOPE, state="deadline", g_pass=0, declared_cell_ids=["a", "b"],
                        parts={"p0": dict(cells=1, failed_ids=[], cpu_seconds=1.)},
                        evaluated_cells=1, failed_cells=0,
                        ledger=dict(cells_counted_in_denominator=2, cost_micros=0, cpu_seconds=1.))
        validate(run, spec, manifest, binding, 124)
        for changed in (dict(manifest, state="complete"), dict(manifest, g_pass=1),
                        dict(manifest, declared_cell_ids=["a", "a"])):
            with self.assertRaises(ValueError):
                validate(run, spec, changed, binding, 124)

    def test_cumulative_replay_stays_within_cap(self):
        from z20_analysis import choose_replays

        keep = [(rid, "coin", dict(margins=[float(i)], base_id=f"{rid}-{i}"))
                for rid, count in (("r2", 12), ("r3", 94), ("r4", 2), ("r5", 400), ("r6", 400))
                for i in range(count)]
        result = choose_replays(keep)
        self.assertEqual(len(result), 300)
        self.assertEqual(len([item for item in result if item[0] == "r6"]), 96)
        self.assertEqual(len([item for item in result if item[0] == "r5"]), 96)

    def test_legacy_default_sample_does_not_hide_cost_arm(self):
        from z20_design import ledger_coordinate
        from z8_k3_worker import ARMS
        row = dict(cell_json=encode({"cell": {"lookback": 20, "threshold": .0375,
                                             "top_k": 1, "modules": []}}),
                   scenario_json=encode({"sample": None, "cost": 2, "delay": 1}))
        self.assertEqual(ledger_coordinate(row, ARMS), (canonical(BARE), 1))
        row["scenario_json"] = encode({"sample": "symbol_1", "cost": 1, "delay": 1})
        self.assertEqual(ledger_coordinate(row, ARMS), (canonical(BARE), 6))

    def test_incomplete_and_gate_order(self):
        from z20_analysis import evaluate_setting
        self.assertEqual(evaluate_setting({}, 8)[0], "INCOMPLETE")
        parts = {i: (str(i), {"BTC": .1}, {"BTC": .1}) for i in range(7)}
        self.assertEqual(evaluate_setting(parts, 5)[0], "PRUNED_ISOLATED")
        parts[1] = ("1", {"BTC": -.1}, {"BTC": .1})
        parts[2] = ("2", {"BTC": -.1}, {"BTC": .1})
        self.assertEqual(evaluate_setting(parts, 8)[0], "PRUNED_COST_FRAGILE")


def hash_file(path):
    with data(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def reference_tree(cell):
    prior = old_tree("coin")
    combo = tuple(cell.get("combination", ()))
    if combo == ("k2_momentum", 1, False, "none", False, False, 1):
        tree = prior(dict(cell, combination=(), modules=()))
        vol = make_node(refined_handles()["k2_volatility"], {"window": 20, "sign": 1}, ())
        return replace(tree, params={**tree.params, "mode": 1},
                       children=tuple(sorted((*tree.children, ("vol", vol)))))
    if len(combo) != 9:
        return prior(cell)
    tree = prior(dict(cell, combination=combo[:7]))
    axis, value = combo[7:]
    port, param = ("stop", "mult") if axis == "atr" else ("hold", "max_bars")
    nodes = dict(tree.children)
    exit_node = nodes["exit"]
    leaves = dict(exit_node.children)
    leaf = leaves[port]
    leaves[port] = replace(leaf, params={**leaf.params, param: float(value) if axis == "atr" else value})
    nodes["exit"] = replace(exit_node, children=tuple(sorted(leaves.items())))
    return replace(tree, children=tuple(sorted(nodes.items())))


def parity(job, full):
    _, grid = next(declaration(full))
    points = []
    seen = set()
    for family, n, tick, top in grid.plan.points:
        combo = grid.plan.families[family]
        kind = combo[7:] if len(combo) == 9 else ("base", len(combo), combo[-1:] if combo else ())
        if kind not in seen:
            seen.add(kind)
            points.append((n, tick, top, combo))
        if len(points) == 20:
            break
    entry, = full["grids"]
    batch = make_spec({"grids": [{k: v for k, v in entry.items() if k != "r6"}]}, points)
    workspace = data(root() / "parity")
    workspace.mkdir(exist_ok=True)
    batch_path = workspace / "batch.json"
    atomic(batch_path, encode(batch))
    run, = prepare(job, batch, Deadline(900))
    ids, arms = audit_run(run, set())
    assert len(ids) == 2 * len(arms)
    run.evaluate.tree_for = reference_tree
    output = workspace / "results"
    manifest = execute(job, batch_path, output, workers=2)
    assert (manifest["state"], manifest["evaluated_cells"], manifest["failed_cells"]) == (
        "complete", len(points)*7, 0)
    for group in range(run.grid.groups):
        path = output / run.part(group)
        run.evaluate.tree_for = tree_factory("coin")
        actual = run.decode(read(path, 32 * 1024**2), group)
        run.evaluate.tree_for = reference_tree
        for row in actual:
            ordinal = row["ordinal"]
            cell = run.grid.cell(ordinal)
            independent = {k: v for k, v in run.evaluate(cell).items() if k not in ("nav", "dates")}
            assert same_evidence(json.loads(row["evidence"]), json.loads(encode(independent))), ordinal
    stage_checkpoint(output, workspace / "upload")
    partial = data(workspace / "partial")
    partial.mkdir(exist_ok=True)
    uploaded = workspace / "upload"
    last = run.part(run.grid.groups - 1)
    names = ["z12_binding.json"]
    for name in manifest["parts"]:
        if name != last:
            names.extend((name, name.replace(".parquet", ".receipt.json")))
    for name in names:
        if not (partial / name).exists():
            data(partial / name).hardlink_to(data(uploaded / name))
    resumed = execute(job, batch_path, partial, workers=1, deadline_seconds=900)
    assert manifest["declared_cell_ids"] == resumed["declared_cell_ids"]
    assert (resumed["state"], resumed["evaluated_cells"], resumed["failed_cells"]) == (
        "complete", len(points)*7, 0)
    for name, receipt in manifest["parts"].items():
        assert resumed["parts"][name]["sha256"] == receipt["sha256"]
        if name != last:
            assert resumed["parts"][name] == receipt
    return dict(parity=manifest["evaluated_cells"], parts=len(manifest["parts"]),
                resume_replayed_cells=manifest["parts"][last]["cells"], failed=resumed["failed_cells"])

def verify(job):
    inventory = json.loads(read(job / "inventory.json", 24 * 1024**2))
    names = {*inventory["input"], "userdata.sh", "inventory.json"}
    hashes = {name: hash_file(job / name) for name in sorted(names)}
    for name, record in inventory["input"].items():
        assert hashes[name] == record["sha256"]
    script = read(job / "userdata.sh", 16384).decode()
    for name in ("userdata.sh", "job.sh"):
        subprocess.run(("bash", "-n", str(data(job / name))), check=True)
    assert inventory["run_id"] == "r6" and hashes["userdata.sh"] == inventory["userdata"]["sha256"]
    for text in ("shutdown -h +660", "sleep 300", "z12/r6", "finish()", "z20_run.py"):
        assert text in script
    archive = read(job / "code.tar", 24 * 1024**2)
    with tarfile.open(fileobj=BytesIO(archive)) as tar:
        archived = set(tar.getnames())
        assert set(inventory["code_paths"]) <= archived
        for name in inventory["code_paths"]:
            assert tar.extractfile(name).read() == (repo_root() / name).read_bytes(), name
        base = "scratchpad/strategy_bt/harness/"
        for name in ("z20_run.py", "z20_worker.py", "z20_tree.py", "z20_plan.py", "z15_checkpoint.py"):
            assert base + name in archived
    full = json.loads(read(job / "batch.json", 16 * 1024**2))
    entry, grid = next(declaration(full))
    assert 480000 <= grid.total <= 520000 and (full["deadline_seconds"], full["shards"]) == (28800, 256)
    assert len(encode({"spec": {"grids": [entry]}, "batches": ["0"*64]})) <= 1024**2
    evidence = parity(job, full)
    report = dict(evidence, cells=grid.total, settings=len(grid.plan.points),
                  hashes=hashes, estimated_hours=grid.total / 63000, units=4)
    atomic(root() / "z20_ready_check.json", encode(report))
    print(report, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", type=Path)
    parser.add_argument("--post", action="store_true")
    args = parser.parse_args()
    names = ("test_r6_merges_admitted_missing_and_replays", "test_incomplete_and_gate_order",
             "test_legacy_default_sample_does_not_hide_cost_arm", "test_manifest_deadline_and_g_mutations",
             "test_cumulative_replay_stays_within_cap")
    suite = unittest.TestSuite(Tests(name) for name in unittest.defaultTestLoader.getTestCaseNames(Tests)
                               if (name in names) == args.post)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.job:
        verify(data(args.job))
