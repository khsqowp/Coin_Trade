"""Unit, causality, static-contract, and gate tests for r15 (Z28)."""
import ast
import builtins
import json
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

import numpy as np

from ba5_common import SCOPE, encode
from k2_compose import build_registry, make_node
from k2_executor import ArrayView, required_bars, weights_vector
from z21_design import ARMS, state as cash_state
from z23_make_job import spec
from z23_post_test import fake
from z28_analysis import neighbors, process
from z28_design import ANCHORS, WINDOWS, prefix
from z28_factor import Blend, CloseFactor, FundingCarry
from z28_merge import SCHEMA, summary, upsert, verified_rows
from z28_run import declaration
from z28_worker import Grid, Plan, trees

HERE = Path(__file__).resolve().parent
BUILTINS = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__spec__"}


def _bind(node, scope):
    if isinstance(node, ast.Name):
        scope.add(node.id)
    elif isinstance(node, (ast.Tuple, ast.List)):
        for elt in node.elts:
            _bind(elt, scope)
    elif isinstance(node, ast.Starred):
        _bind(node.value, scope)
    elif isinstance(node, ast.NamedExpr):
        _bind(node.target, scope)


def _collect_defs(stmts):
    defs = set()
    for node in stmts:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defs.add(node.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                defs.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                defs.add(alias.asname or alias.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                _bind(target, defs)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            _bind(node.target, defs)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            _bind(node.target, defs)
            defs |= _collect_defs(node.body) | _collect_defs(node.orelse)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    _bind(item.optional_vars, defs)
            defs |= _collect_defs(node.body)
        elif isinstance(node, (ast.If, ast.While)):
            defs |= _collect_defs(node.body) | _collect_defs(node.orelse)
        elif isinstance(node, ast.Try):
            defs |= _collect_defs(node.body) | _collect_defs(node.orelse) | _collect_defs(node.finalbody)
            for handler in node.handlers:
                if handler.name:
                    defs.add(handler.name)
                defs |= _collect_defs(handler.body)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            defs.update(node.names)
    return defs


def _arg_names(args):
    names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    if args.vararg:
        names.add(args.vararg.arg)
    if args.kwarg:
        names.add(args.kwarg.arg)
    return names


def undefined_names(path):
    tree = ast.parse(path.read_text(), filename=str(path))
    issues = []

    def visit_expr(node, scopes):
        if node is None:
            return
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load) and node.id not in BUILTINS:
                if not any(node.id in scope for scope in scopes):
                    issues.append((path.name, node.lineno, node.id))
            return
        if isinstance(node, ast.Lambda):
            for default in (*node.args.defaults, *(d for d in node.args.kw_defaults if d)):
                visit_expr(default, scopes)
            visit_expr(node.body, [*scopes, _arg_names(node.args)])
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            comp = set()
            inner = [*scopes, comp]
            for index, gen in enumerate(node.generators):
                visit_expr(gen.iter, scopes if index == 0 else inner)
                _bind(gen.target, comp)
                for cond in gen.ifs:
                    visit_expr(cond, inner)
            if isinstance(node, ast.DictComp):
                visit_expr(node.key, inner)
                visit_expr(node.value, inner)
            else:
                visit_expr(node.elt, inner)
            return
        if isinstance(node, ast.NamedExpr):
            visit_expr(node.value, scopes)
            _bind(node.target, scopes[-1])
            return
        for child in ast.iter_child_nodes(node):
            visit_expr(child, scopes)

    def visit_block(stmts, scopes):
        for node in stmts:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    visit_expr(dec, scopes)
                for default in (*node.args.defaults, *(d for d in node.args.kw_defaults if d)):
                    visit_expr(default, scopes)
                visit_block(node.body, [*scopes, _arg_names(node.args) | _collect_defs(node.body)])
            elif isinstance(node, ast.ClassDef):
                for item in (*node.decorator_list, *node.bases, *(kw.value for kw in node.keywords)):
                    visit_expr(item, scopes)
                visit_block(node.body, [*scopes, _collect_defs(node.body)])
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                visit_expr(node.iter, scopes)
                visit_block(node.body, scopes)
                visit_block(node.orelse, scopes)
            elif isinstance(node, (ast.If, ast.While)):
                visit_expr(node.test, scopes)
                visit_block(node.body, scopes)
                visit_block(node.orelse, scopes)
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                for item in node.items:
                    visit_expr(item.context_expr, scopes)
                visit_block(node.body, scopes)
            elif isinstance(node, ast.Try):
                visit_block(node.body, scopes)
                for handler in node.handlers:
                    visit_expr(handler.type, scopes)
                    visit_block(handler.body, scopes)
                visit_block(node.orelse, scopes)
                visit_block(node.finalbody, scopes)
            elif not isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal,
                                       ast.Pass, ast.Break, ast.Continue)):
                visit_expr(node, scopes)

    visit_block(tree.body, [_collect_defs(tree.body)])
    return issues


def _evidence(excess, y2021=.1, y2022=.1, end="2023-11-01"):
    refs = ("BTC", "ALT_EW", "BTC_CASH_50_50")
    return dict(
        excess_vs_benchmark=excess,
        benchmarks={ref: dict(excess_cagr=excess, dates=["2020-11-01", end], days=1095)
                    for ref in refs},
        year_metrics={ref: dict(excess_by_year={"2021": y2021, "2022": y2022, "2023": .05},
                                without_largest_year=min(y2021 + .05, y2022 + .05))
                      for ref in refs},
    )


def _insert_setting(db, setting, grid, point_index, arms_evidence):
    for arm_index in range(len(ARMS)):
        ordinal = setting * len(ARMS) + arm_index
        cell = grid.cell(point_index * len(ARMS) + arm_index)
        ev = arms_evidence[arm_index]
        status = "SCREENED" if ev is not None else "missing"
        cid = f"{ordinal:064x}"
        payload = encode(dict(
            cell_id=cid,
            scope="z28:r15:coin",
            status=status,
            cell_json=encode(dict(cell=cell)).decode(),
            metrics_json=encode(ev).decode() if ev is not None else "{}",
        ))
        db.execute("INSERT INTO cells VALUES(?,?,?,?,?,?)",
                   (cid, "r15", ordinal, status, "sha" if ev is not None else None, payload))


class Z28Test(unittest.TestCase):
    def test_grid_order_scenarios_and_representatives(self):
        pts = prefix(24)
        grid = Grid(pts)
        self.assertEqual(grid.total, 24 * 7)
        self.assertEqual(tuple(ARMS) * 24,
                         tuple((grid.cell(i)["sample"], grid.cell(i)["cost"], grid.cell(i)["delay"])
                               for i in range(grid.total)))
        self.assertEqual(sorted(g for slot in range(2) for g in grid.groups_for(slot, 2)),
                         list(range(grid.groups)))
        reps = [i for i in range(24) if grid.cell(i * 7)["representative"]]
        self.assertEqual(reps, list(range(16)))
        sub = Grid(pts[14:18])
        self.assertEqual([sub.cell(i * 7)["representative"] for i in range(4)],
                         [True, True, False, False])
        self.assertEqual(len(Plan(prefix(2000)).points), 2000)

    def test_declaration_and_plan_mutations_fail(self):
        pts = prefix(2)
        baseline = spec("r15", pts, 1)
        self.assertEqual(declaration(baseline)[0][1].total, 14)
        anchor, n, tick, top, family, window, share = pts[0]
        bad_points = (
            ((anchor, n, tick + 1, top, family, window, share),),
            ((anchor, n + 5, tick, top, family, window, share),),
            ((anchor, n, tick, 0, family, window, share),),
            ((anchor, n, tick, top, 2, 20, share),),
            ((anchor, n, tick, top, family, window, 5),),
            (pts[0], pts[0]),
        )
        for change in (dict(run="r14"), dict(shards=16), dict(deadline_seconds=30000),
                       *(dict(points=bp) for bp in bad_points)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                declaration({**baseline, **change})

    def test_factor_math_nan_zero_vol_and_blend(self):
        _, handles = build_registry((CloseFactor, FundingCarry, Blend))
        close = np.column_stack([
            np.exp(np.linspace(0.0, 0.2, 65)),      # low vol, positive drift
            np.full(65, 100.0),                     # zero vol
            100.0 * np.exp(0.1 * np.sin(np.arange(65))),  # higher vol
            np.where(np.arange(65) == 60, np.nan, 50.0),  # missing inside window
        ])
        funding = np.column_stack([
            np.full(65, 0.001),
            np.full(65, -0.002),
            np.full(65, 0.003),
            np.where(np.arange(65) == 63, np.nan, 0.0),
        ])
        view = ArrayView(dict(close=close, funding=funding), tuple("ABCD"), 65)
        cf, fc, bl = CloseFactor(), FundingCarry(), Blend()
        low_vol = cf.evaluate(view, dict(family=0, window=10), {})
        self.assertGreater(low_vol[0], low_vol[2])
        self.assertTrue(np.isnan(low_vol[3]))
        vol_mom = cf.evaluate(view, dict(family=1, window=10), {})
        self.assertTrue(np.isfinite(vol_mom[0]) and vol_mom[0] > 0)
        self.assertTrue(np.isnan(vol_mom[1]))  # zero vol denominator -> excluded
        self.assertTrue(np.isnan(vol_mom[3]))
        rev = cf.evaluate(view, dict(family=2, window=2), {})
        expected_rev0 = 1.0 - close[64, 0] / close[62, 0]
        self.assertAlmostEqual(rev[0], expected_rev0, places=12)
        carry = fc.evaluate(view, dict(window=5), {})
        self.assertAlmostEqual(carry[1], 0.002, places=12)
        self.assertGreater(carry[1], carry[0])
        self.assertTrue(np.isnan(carry[3]))
        # Blend must standardize over the COMMON finite subset only.
        factor_in = np.array([1.0, 2.0, 3.0, 100.0])
        mom_in = np.array([3.0, 2.0, 1.0, np.nan])
        blended = bl.evaluate(view, dict(share=2), dict(factor=factor_in, momentum=mom_in))
        np.testing.assert_allclose(blended[:3], np.zeros(3), atol=1e-12)
        self.assertTrue(np.isnan(blended[3]))
        # Warmup tightness check
        self.assertEqual(cf.lookback(dict(family=0, window=60)), cf.warmup)
        self.assertEqual(fc.lookback(dict(window=21)), fc.warmup)
        with self.assertRaises(ValueError):
            cf.evaluate(ArrayView(dict(close=close), tuple("ABCD"), 60),
                        dict(family=0, window=60), {})
        self.assertEqual(handles[CloseFactor.name].warmup, 61)

    def test_factor_tree_substitution_and_prefix_causality(self):
        rng = np.random.default_rng(28)
        bars, syms = 90, 8
        close = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.03, (bars, syms)), axis=0))
        high = close * 1.02
        low = close * 0.98
        funding = rng.normal(0.0, 0.001, (bars, syms))
        fields = dict(close=close, high=high, low=low, funding=funding)
        mutant = {k: v.copy() for k, v in fields.items()}
        mutant["close"][75:] *= 0.2
        mutant["high"][75:] *= 0.2
        mutant["low"][75:] *= 0.2
        mutant["funding"][75:] += 0.5
        names = tuple(f"S{i}" for i in range(syms))
        factory = trees()
        for family, share in ((0, 4), (1, 2), (2, 4), (3, 1)):
            point = (5, 40, -160, 3, family, WINDOWS[family][0], share)
            cell = Grid((point,)).cell(0)
            tree = factory(cell)
            children = dict(tree.children)
            # Entry must still point to original momentum/funding combiner, not the z28 factor.
            entry_score = dict(children["entry"].children)["score"]
            self.assertNotIn(entry_score.module.name, (CloseFactor.name, FundingCarry.name, Blend.name))
            expected_score = CloseFactor.name if family < 3 else FundingCarry.name
            self.assertEqual(children["score"].module.name,
                             expected_score if share == 4 else Blend.name)
            self.assertEqual(required_bars(tree), 61)
            for cursor in (70, 75):
                w1 = weights_vector(tree, ArrayView(fields, names, cursor))
                w2 = weights_vector(tree, ArrayView(mutant, names, cursor))
                np.testing.assert_array_equal(w1, w2)

    def test_merge_replay_upgrade_and_conflicts(self):
        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            def put(row, sha):
                return upsert(db, "r15", row, sha, "batch", "part", .1)
            self.assertEqual(put(fake("missing"), None), "inserted")
            self.assertEqual(put(fake("ok"), "sha"), "upgraded")
            self.assertEqual(put(fake("ok"), "sha"), "replayed")
            self.assertEqual(put(fake("missing"), None), "replayed")
            self.assertEqual(summary(db)["cells_counted_in_denominator"], 1)
            _, raw = db.execute("SELECT id,payload FROM cells").fetchone()
            self.assertEqual(json.loads(raw)["scope"], "z28:r15:coin")
            with self.assertRaisesRegex(ValueError, "conflicting outcome"):
                put(fake("ok", excess=2), "other")
            with self.assertRaisesRegex(ValueError, "changed cell identity"):
                put(fake("ok", cid="b" * 64), "sha")
        with patch("z28_merge.receipt", return_value={"sha256": "expected"}):
            with self.assertRaisesRegex(ValueError, "receipt or part mismatch"):
                verified_rows(None, 0, b"mutant", dict(cpu_seconds=1, wall_seconds=1, sha256="changed"))

    def test_analysis_momentum_and_cash_gates(self):
        # Build a 3x3 neighborhood around anchor 0 (n=20, tick=568, top=1, family=0, window=20, share=4)
        base_n, base_tick, base_top, _ = ANCHORS[0]
        pts = [(0, base_n + dn, base_tick + dt, base_top, 0, 20, 4)
               for dn in (-1, 0, 1) for dt in (-2, 0, 2)]
        # Add extra isolated/pruned settings at anchor 1 for gate-order testing
        a1_n, a1_tick, a1_top, _ = ANCHORS[1]
        pts.extend([
            (1, a1_n, a1_tick, a1_top, 1, 20, 4),      # index 9: PRUNED_COST_FRAGILE
            (1, a1_n, a1_tick + 2, a1_top, 1, 20, 4),  # index 10: PRUNED_YEAR_DEPENDENT
            (1, a1_n, a1_tick + 4, a1_top, 1, 20, 4),  # index 11: INCOMPLETE
            (1, a1_n, a1_tick + 6, a1_top, 1, 20, 4),  # index 12: PRUNED_ISOLATED
        ])
        grid = Grid(pts)
        good = _evidence(0.4, y2021=0.1, y2022=0.1)
        bad = _evidence(-0.2, y2021=0.1, y2022=0.1)
        year_bad = _evidence(0.4, y2021=0.5, y2022=-0.3)

        def fake_adjust(ev):
            return {ref: ev["year_metrics"][ref]["excess_by_year"]["2022"] + 0.05
                    for ref in ev["benchmarks"]}

        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            # Center (index 4) and its 8 neighbors all pass -> center has 8/8 neighbors, KEEP
            for idx in range(9):
                ev = _evidence(0.4 + 0.01 * idx, y2021=0.1, y2022=0.1)
                _insert_setting(db, idx, grid, idx, [ev] * 7)
            _insert_setting(db, 9, grid, 9, [good, bad, bad, good, good, good, good])
            _insert_setting(db, 10, grid, 10, [year_bad, good, good, good, good, good, good])
            _insert_setting(db, 11, grid, 11, [good, None, good, good, good, good, good])
            _insert_setting(db, 12, grid, 12, [good] * 7)
            states, _, _, cash_totals, kept, _, _ = process(db, fake_adjust)
        self.assertEqual(states["KEEP"], 1)
        self.assertEqual(states["PRUNED_COST_FRAGILE"], 1)
        self.assertEqual(states["PRUNED_YEAR_DEPENDENT"], 1)
        self.assertEqual(states["INCOMPLETE"], 1)
        self.assertEqual(states["PRUNED_ISOLATED"], 9)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["neighbors"], 8)
        self.assertEqual(kept[0]["cash_lane_status"], "KEEP")
        self.assertEqual(cash_totals["PRUNED_COST_FRAGILE"], 1)
        self.assertEqual(cash_totals["PRUNED_INCOMPLETE"], 1)
        self.assertEqual(cash_state([good] * 7), "KEEP")
        self.assertEqual(SCOPE, "TRAIN_ONLY_NOT_G")
        # Neighbor tick step check: +/-1 tick is NOT a neighbor (+/-2 ticks is)
        p0 = (20, 568, 1, (), 0, 20, 4)
        self.assertEqual(neighbors(p0, {p0: 1.0, (20, 569, 1, (), 0, 20, 4): 1.0}), 0)
        self.assertEqual(neighbors(p0, {p0: 1.0, (20, 570, 1, (), 0, 20, 4): 0.5}), 1)
        # Holdout date rejection
        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            _insert_setting(db, 0, grid, 0, [_evidence(0.4, end="2023-11-07")] * 7)
            with self.assertRaisesRegex(ValueError, "exceeds coin TRAIN"):
                process(db, fake_adjust)

    def test_cloud_env_name_and_ast_undefined_names(self):
        tpl = (HERE / "z28_userdata.sh.tpl").read_text()
        runner = (HERE / "z28_run.py").read_text()
        self.assertIn("export Z28_CLOUD_RUNTIME=1", tpl)
        self.assertIn('os.environ.get("Z28_CLOUD_RUNTIME") == "1"', runner)
        for stale in ("Z24_CLOUD_RUNTIME", "Z26_CLOUD_RUNTIME", "Z27_CLOUD_RUNTIME"):
            self.assertNotIn(stale, tpl)
            self.assertNotIn(stale, runner)
        files = sorted(HERE.glob("z28_*.py"))
        self.assertGreaterEqual(len(files), 9)
        all_issues = [issue for path in files for issue in undefined_names(path)]
        self.assertEqual(all_issues, [])


if __name__ == "__main__":
    unittest.main()
