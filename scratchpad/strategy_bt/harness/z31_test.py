"""Unit, causality, zero-leakage, merge, funnel, env-contract, and AST tests for Z31 (r18)."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import re
import sqlite3
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from ba5_common import SCOPE, encode
from k1_view import Panel
from k3_exec import Views, execute as k3_execute
from rm1_regime import label_regimes
from z8_budget import BudgetStop
from z12_standalone_run import Deadline
from z21_exec import execute as z21_execute
from z31_analysis import evaluate_funnel, holm, moore1_neighbors
from z31_design import (ALL_GROUPS, ARMS, DEADLINE_SECONDS, FUNNEL_TRIALS,
                        GROUPS, RULES, RUN, SAMPLES, SHARDS, SNAPSHOT_SHA,
                        SPLITS, TRAIN_CUTOFF, WINDOWS)
from z31_make_job import ast_undefined_check
from z31_merge import SCHEMA, summary, upsert
from z31_run import declaration
import z31_worker
from z31_worker import Evaluator, Grid, Plan, eval_defense, hac_p, load_run, validate_point

HERE = Path(__file__).resolve().parent


def _synthetic_coin_inputs(seed=20261214, extra_days=0, perturb_after=None):
    """Build a synthetic 1096-day coin TRAIN panel matching 2020-11-01..2023-11-01."""
    rng = np.random.default_rng(seed)
    n_days = 1096 + extra_days
    dates = pd.date_range("2020-11-01", periods=n_days, freq="D", tz="UTC")
    symbols = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "AVAXUSDT", "ADAUSDT")
    n_sym = len(symbols)
    rets = rng.normal(0.0005, 0.03, size=(n_days, n_sym))
    closes = 100.0 * np.exp(np.cumsum(rets, axis=0))
    opens = closes * np.exp(rng.normal(0.0, 0.005, size=(n_days, n_sym)))
    highs = np.maximum(opens, closes) * 1.01
    lows = np.minimum(opens, closes) * 0.99
    funding = rng.normal(0.0001, 0.0002, size=(n_days, n_sym))
    if perturb_after is not None:
        sl = slice(perturb_after + 1, None)
        opens[sl] *= 3.5
        closes[sl] *= 3.5
        highs[sl] *= 3.5
        lows[sl] *= 3.5
        funding[sl] = -0.01
    settlements = np.zeros((n_days, 3, n_sym))
    settlements[:, 0, :] = funding / 3.0
    settlements[:, 1, :] = funding / 3.0
    settlements[:, 2, :] = funding / 3.0
    tradable = np.ones((n_days, n_sym), dtype=bool)
    eligible = np.ones((n_days, n_sym), dtype=bool)
    eligible[-1, :] = False
    retire = np.zeros((n_days, n_sym), dtype=bool)
    panel = Panel("coin_um", dates, symbols, opens, closes, settlements, tradable, eligible, retire)
    fields = {"high": highs, "low": lows, "funding": funding, "signal_close": closes.copy()}
    panels = {"full": (panel, Views(panel, fields))}
    for idx, cols in enumerate(([0, 1, 2], [3, 4, 5])):
        keep = np.isin(np.arange(n_sym), cols)
        part = replace(panel, eligible=panel.eligible & keep)
        panels[f"symbol_{idx}"] = (part, Views(part, fields))
    nav_dates = pd.date_range("2020-11-01", periods=n_days - 1, freq="D")
    btc_nav = pd.Series(closes[:-1, 0] / closes[0, 0], index=nav_dates)
    alt_nav = pd.Series(closes[:-1, 1:].mean(axis=1) / closes[0, 1:].mean(), index=nav_dates)
    benches = {"BTC": btc_nav, "ALT_EW": alt_nav, "BTC_CASH_50_50": 0.5 * btc_nav + 0.5}
    labels = label_regimes(btc_nav, "coin")
    return panels, benches, labels, "BTC"


def _sample_points():
    return [
        (0, 1, (20, 272, 2, ("atr_stop",)), ()),
        (1, 1, (20, 128, 1, ("k2_momentum", 1, False, "atr", True, True, 1, "hold", 5)), ()),
        (2, 1, (20, 568, 1, ()), (("btc", "ma", 20, 0, 3, 0),)),
        (3, 1, (20, 500, 1, ("k2_momentum", 1, True, "none", True, True, 0)), (("breadth", "ma", 20, 200, 3, 0),)),
        (4, 1, (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), (("btc", "trend", 10, 0, 4, 2),)),
    ]


def _fake_evidence(excess, mdd=0.20, btc_mdd=0.50, btc_excess=0.10, sharpe=0.5, hac=0.10):
    return dict(
        excess_vs_benchmark=excess,
        metrics=dict(mdd=mdd, cagr=excess, sharpe=sharpe),
        benchmarks={
            "BTC": dict(excess_cagr=btc_excess, excess_sharpe=sharpe, dates=["2022-01-01", "2022-12-31"]),
            "ALT_EW": dict(excess_cagr=excess, excess_sharpe=sharpe, dates=["2022-01-01", "2022-12-31"]),
            "BTC_CASH_50_50": dict(excess_cagr=excess, excess_sharpe=sharpe, dates=["2022-01-01", "2022-12-31"]),
        },
        wf_defense=dict(
            strategy_return=btc_excess - 0.50,
            btc_return=-0.50,
            btc_excess_return=btc_excess,
            strategy_mdd=mdd,
            btc_mdd=btc_mdd,
            mdd_improvement=btc_mdd - mdd,
            down_day_defense=0.30,
            days=364,
        ),
        hac_intersection_p=hac,
    )


class Z31Test(unittest.TestCase):
    def test_splits_chronological_and_train_bounded(self):
        self.assertEqual(len(SPLITS), 4)
        self.assertEqual(len(ARMS), 28)
        self.assertEqual(len(SAMPLES), 16)
        self.assertEqual(len(RULES), 20)
        self.assertEqual(FUNNEL_TRIALS, 480)
        for s in SPLITS:
            self.assertLess(s["sel_start"], s["sel_stop"])
            self.assertLess(s["sel_stop"], s["eval_start"])
            self.assertLess(s["eval_start"], s["eval_stop"])
            self.assertLess(s["sel_dates"][1], s["eval_dates"][0])
            self.assertLessEqual(s["eval_dates"][1], TRAIN_CUTOFF)

    def test_declaration_plan_and_grid_validation(self):
        pts = _sample_points()
        valid = dict(
            run=RUN,
            points=[[g, a, [n, t, k, list(c)], [list(l) for l in ls]] for g, a, (n, t, k, c), ls in pts],
            deadline_seconds=DEADLINE_SECONDS,
            shards=SHARDS,
            input_sha256=SNAPSHOT_SHA,
            input_bytes=12345,
        )
        parsed = declaration(valid)
        self.assertEqual(parsed[0][1].total, len(pts) * len(ARMS))
        self.assertEqual(parsed[0][1].groups, len(pts) * 2)

        for field, bad_val in (
            ("shards", 128),
            ("deadline_seconds", 1000),
            ("run", "r15"),
            ("input_sha256", "0" * 64),
        ):
            bad = {**valid, field: bad_val}
            with self.assertRaises(ValueError):
                declaration(bad)

        # Duplicate economic coordinate rejected.
        with self.assertRaises(ValueError):
            Plan([pts[0], pts[0]])

        # Out-of-bounds overlay window (> 60) rejected.
        with self.assertRaises(ValueError):
            validate_point((2, 0, (20, 568, 1, ()), (("btc", "ma", 65, 0, 3, 0),)))

        # Verify Grid.cell arm ordering & metadata.
        grid = Grid(pts)
        for arm_idx, expected_arm in enumerate(ARMS):
            cell = grid.cell(arm_idx)
            self.assertEqual(
                (cell["wf_window"], cell["universe"], cell["cost"], cell["delay"]),
                expected_arm,
            )
            self.assertEqual(cell["wf_funnel"], "z31/r18")
            self.assertEqual(cell["sample"], f"{expected_arm[0]}:{expected_arm[1]}")

    def test_evaluator_cutoff_guard(self):
        # Holdout dates (> 2023-11-06) must be blocked at both DataGate and Evaluator levels.
        with self.assertRaises(ValueError):
            _synthetic_coin_inputs(extra_days=10)

        inputs = _synthetic_coin_inputs(seed=7)
        with patch.object(z31_worker, "TRAIN_CUTOFF", "2023-10-31"):
            with self.assertRaises(ValueError):
                Evaluator(inputs)

    def test_evaluator_parity_and_causality(self):
        inputs = _synthetic_coin_inputs(seed=7)
        pts = [_sample_points()[0], _sample_points()[2]]
        grid = Grid(pts)
        run = load_run(grid, Deadline(600), inputs=inputs)

        # All 16 walk-forward sample fingerprints and all 28 arm IDs must be unique.
        self.assertEqual(len(set(run.fingerprints.values())), len(SAMPLES))
        arm_ids = [run.expected(i)["cell_id"] for i in range(len(ARMS))]
        self.assertEqual(len(set(arm_ids)), len(ARMS))

        # Exact K3 parity on wf1_eval (2022) for both pure K2 tree and BTC overlay tree.
        ev = run.evaluate
        pure_cell = grid.cell(9)  # setting 0, wf1_eval, full, cost=1, delay=1
        nav_pure, _, _ = ev.run(pure_cell)
        panel, views, start, stop = ev.segment(pure_cell)
        ref_res, _ = k3_execute(ev.tree_for(pure_cell), panel, views, ev.fees,
                                start=start, stop=stop, delay=1, cost=1)
        np.testing.assert_allclose(nav_pure.to_numpy(), ref_res.nav[0, start:stop + 1], atol=0.0, rtol=0.0)

        ov_cell = grid.cell(len(ARMS) + 9)  # setting 1 (BTC overlay), wf1_eval
        nav_ov, _, _ = ev.run(ov_cell)
        ref_ov, _ = z21_execute(ev.bare(ov_cell), panel, views, ev.fees,
                                exposure=ev.overlay(tuple(map(tuple, ov_cell["layers"]))),
                                start=start, stop=stop, delay=1, cost=1)
        np.testing.assert_allclose(nav_ov.to_numpy(), ref_ov.nav[0, start:stop + 1], atol=0.0, rtol=0.0)

        # Causality test: wildly perturb future data strictly after wf0_sel (day > 241).
        inputs2 = _synthetic_coin_inputs(seed=7, perturb_after=241)
        ev2 = Evaluator(inputs2)
        for setting_idx in (0, 1):
            sel_cell = grid.cell(setting_idx * len(ARMS) + 0)  # wf0_sel
            nav_a, _, _ = ev.run(sel_cell)
            nav_b, _, _ = ev2.run(sel_cell)
            np.testing.assert_allclose(nav_a.to_numpy(), nav_b.to_numpy(), atol=0.0, rtol=0.0)

    def test_funnel_zero_leakage_plateau_and_gates(self):
        # Construct 10 settings in G0_r3:
        #   setting 0: anchor at (20, 272) with high sel_base=1.0, isolated spike (4 Moore-1 neighbors=-0.10)
        #   setting 1..5: center at (30, 320) + 4 Moore-1 neighbors all with sel_base=0.57..0.61 (flat plateau!)
        #   setting 6..9: 4 Moore-1 neighbors of setting 0 with sel_base=-0.10
        base_coords = [
            ((20, 272, 2, ("atr_stop",)), (), 1.00, 0.90, 0.35, 0.25, True),
            ((30, 320, 2, ("atr_stop",)), (), 0.60, 0.55, 0.15, 0.40, True),
            ((29, 320, 2, ("atr_stop",)), (), 0.58, 0.50, 0.16, 0.38, False),
            ((31, 320, 2, ("atr_stop",)), (), 0.59, 0.52, 0.17, 0.39, False),
            ((30, 312, 2, ("atr_stop",)), (), 0.57, 0.51, 0.18, 0.37, False),
            ((30, 328, 2, ("atr_stop",)), (), 0.61, 0.53, 0.14, 0.41, False),
            ((19, 272, 2, ("atr_stop",)), (), -0.10, -0.15, 0.40, -0.10, False),
            ((21, 272, 2, ("atr_stop",)), (), -0.10, -0.15, 0.40, -0.10, False),
            ((20, 264, 2, ("atr_stop",)), (), -0.10, -0.15, 0.40, -0.10, False),
            ((20, 280, 2, ("atr_stop",)), (), -0.10, -0.15, 0.40, -0.10, False),
        ]
        by_split = {s["split_id"]: [] for s in SPLITS}
        for s in SPLITS:
            sid = s["split_id"]
            for idx, (core, layers, sel_ex, sel_c2, mdd, eval_ex, is_anc) in enumerate(base_coords):
                by_split[sid].append(dict(
                    setting=idx,
                    group="G0_r3",
                    is_anchor=is_anc,
                    coord=(core, layers),
                    sel_base=_fake_evidence(sel_ex, mdd=mdd, btc_mdd=0.30, btc_excess=sel_ex, sharpe=sel_ex),
                    sel_cost2x=_fake_evidence(sel_c2, mdd=mdd, btc_mdd=0.30, btc_excess=sel_c2, sharpe=sel_c2),
                    eval_base=_fake_evidence(eval_ex, mdd=mdd, btc_mdd=0.50, btc_excess=eval_ex, hac=0.01),
                    eval_base_id=f"{sid:02d}{idx:062d}",
                    eval_cost2x=_fake_evidence(eval_ex * 0.8, mdd=mdd, btc_mdd=0.50, btc_excess=eval_ex),
                    eval_delay=_fake_evidence(eval_ex * 0.7, mdd=mdd, btc_mdd=0.50, btc_excess=eval_ex),
                    eval_sym0=_fake_evidence(eval_ex * 0.6, mdd=mdd, btc_mdd=0.50, btc_excess=eval_ex),
                    eval_sym1=_fake_evidence(eval_ex * 0.5, mdd=mdd, btc_mdd=0.50, btc_excess=eval_ex),
                ))

        res_a = evaluate_funnel(by_split, shared_denominator=3_860_256)
        self.assertEqual(res_a["funnel_trials_declared"], 480)
        self.assertEqual(res_a["shared_holm_denominator"], 3_860_256 + 480)
        self.assertEqual(res_a["shared_holm_pass_count"], 0)

        # R01 (top-1 sel_base) picks spike setting 0; R11 (plateau_gated) rejects spike and picks setting 1!
        rec_map = {(r["group"], r["split_id"], r["rule_id"]): r for r in res_a["records"]}
        self.assertEqual(rec_map[("G0_r3", 1, "R01")]["evaluation"]["selected_settings"], [0])
        self.assertEqual(rec_map[("G0_r3", 1, "R11")]["evaluation"]["selected_settings"], [1])
        # R17 (sel_mdd_defended, mdd <= btc_mdd=0.30) rejects setting 0 (mdd=0.35) and picks setting 5 (mdd=0.14)!
        self.assertEqual(rec_map[("G0_r3", 1, "R17")]["evaluation"]["selected_settings"], [5])
        # R19 (anchor_only) must only select from {0, 1}.
        self.assertIn(rec_map[("G0_r3", 1, "R19")]["evaluation"]["selected_settings"][0], (0, 1))

        # ZERO-LEAKAGE TEST: mutate ALL eval_* metrics wildly; selected settings must not change!
        mutated = deepcopy(by_split)
        for sid in mutated:
            for item in mutated[sid]:
                for k in ("eval_base", "eval_cost2x", "eval_delay", "eval_sym0", "eval_sym1"):
                    item[k]["excess_vs_benchmark"] = -99.0 + item["setting"] * 20.0
                    item[k]["wf_defense"]["btc_excess_return"] = -0.80
        res_b = evaluate_funnel(mutated, shared_denominator=3_860_256)
        rec_map_b = {(r["group"], r["split_id"], r["rule_id"]): r for r in res_b["records"]}
        for key, rec_a in rec_map.items():
            rec_b = rec_map_b[key]
            self.assertEqual(rec_a["status"], rec_b["status"])
            if rec_a["evaluation"] is not None:
                self.assertEqual(
                    rec_a["evaluation"]["selected_settings"],
                    rec_b["evaluation"]["selected_settings"],
                )

        # 2022 bear gate check: negative wf1_eval btc_excess must NOT be WF_KEEP.
        by_split_bear = deepcopy(by_split)
        for item in by_split_bear[1]:
            item["eval_base"]["wf_defense"]["btc_excess_return"] = -0.10
            item["eval_base"]["wf_defense"]["strategy_return"] = -0.60
        res_bear = evaluate_funnel(by_split_bear, shared_denominator=3_860_256)
        self.assertEqual(res_bear["wf_keep_count"], 0)
        self.assertGreater(res_bear["group_rule_verdicts"].get("PRUNED_2022_BEAR", 0), 0)

        # Holm check: p=0.001 passes at N=10 but fails at N=3_860_256.
        self.assertEqual(holm([(0.001, "a")], 10), {"a"})
        self.assertEqual(holm([(0.001, "a")], 3_860_256), set())

    def test_merge_replay_upgrade_and_conflicts(self):
        row_missing = dict(
            ordinal=0, cell_id="a" * 64, v2="b" * 64, data_hash="c" * 64,
            cell=encode({"wf_funnel": "z31/r18", "sample": "wf1_eval:full", "cost": 1, "delay": 1}).decode(),
            status="missing", evidence=None, error=None, denominator=True,
            scope=SCOPE, market="coin", versions="{}",
        )
        row_ok = dict(row_missing, status="ok", evidence=encode({"excess_vs_benchmark": 0.25}).decode())
        row_alt = dict(row_missing, status="ok", evidence=encode({"excess_vs_benchmark": 0.99}).decode())
        row_bad_id = dict(row_missing, cell_id="d" * 64)

        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            self.assertEqual(upsert(db, RUN, row_missing, None, "batch1", "p0", 0.0), "inserted")
            self.assertEqual(upsert(db, RUN, row_missing, None, "batch1", "p0", 0.0), "replayed")
            self.assertEqual(upsert(db, RUN, row_ok, "sha1", "batch1", "p0", 0.2), "upgraded")
            self.assertEqual(upsert(db, RUN, row_ok, "sha1", "batch1", "p0", 0.2), "replayed")
            self.assertEqual(upsert(db, RUN, row_missing, None, "batch1", "p0", 0.0), "replayed")
            with self.assertRaises(ValueError):
                upsert(db, RUN, row_alt, "sha2", "batch1", "p0", 0.2)
            with self.assertRaises(ValueError):
                upsert(db, RUN, row_bad_id, None, "batch1", "p0", 0.0)
            s = summary(db)
            self.assertEqual(s["cells_counted_in_denominator"], 1)
            self.assertEqual(s["rows"], {f"{RUN}.ok": 1})

    def test_cloud_env_contract_and_ast_undefined(self):
        tpl = (HERE / "z31_userdata.sh.tpl").read_text()
        runner = (HERE / "z31_run.py").read_text()
        ud_vars = sorted(set(re.findall(r"export\s+(Z31_[A-Z0-9_]+)=1", tpl)))
        run_vars = sorted(set(re.findall(r'os\.environ\.get\("(Z31_[A-Z0-9_]+)"\)', runner)))
        self.assertEqual(ud_vars, ["Z31_CLOUD_RUNTIME"])
        self.assertEqual(run_vars, ["Z31_CLOUD_RUNTIME"])
        self.assertIn("shutdown -h +660", tpl)
        self.assertIn("z31_run.py", tpl)

        checked = ast_undefined_check(HERE)
        self.assertGreaterEqual(len(checked), 8)
        self.assertTrue(all(v == 0 for v in checked.values()))


if __name__ == "__main__":
    unittest.main()
