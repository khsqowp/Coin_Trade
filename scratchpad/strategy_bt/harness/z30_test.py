"""Unit, causality, parity, static-contract, and gate tests for r17 (Z30)."""
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
import unittest

import numpy as np
import pandas as pd

from ba5_common import SCOPE, digest, encode
from k1_view import Panel
from k3_exec import Views, execute as k3_execute
from z21_design import ARMS
from z21_exec import execute as z21_execute
from z24_tree import tree_factory
from z30_analysis import exec_neighbors, process
from z30_design import (
    ANCHORS, FIXED_REPRESENTATIVES, LIQ_QUANTILES, LIQUIDITY_BYTES, LIQUIDITY_SHA,
    MAX_POSITIONS, MAX_WEIGHTS, PERIODS, RUN, is_valid_point, prefix,
)
from z30_exec import (
    cap_weights, execute as z30_execute, load_liquidity, pit_liquidity_masks, rebalance_mask,
)
from z30_make_job import ast_undefined_check, spec
from z30_merge import SCHEMA, summary, upsert
from z30_run import declaration
from z30_worker import Grid, Plan

HERE = Path(__file__).resolve().parent


def _synth_panel(days=120, n_syms=6):
    dates = pd.date_range("2022-01-03", periods=days, freq="D", tz="UTC")
    symbols = tuple(f"SYM{i}USDT" for i in range(n_syms))
    rng = np.random.default_rng(30)
    rets = rng.normal(0.002, 0.03, size=(days, n_syms))
    closes = 100.0 * np.exp(np.cumsum(rets, axis=0))
    opens = np.vstack([closes[:1], closes[:-1] * (1.0 + rng.normal(0, 0.002, size=(days - 1, n_syms)))])
    highs = np.maximum(opens, closes) * 1.02
    lows = np.minimum(opens, closes) * 0.98
    funding = rng.normal(0.0001, 0.0002, size=(days, n_syms))
    settlements = np.zeros((days, 3, n_syms))
    settlements[:-1, :, :] = funding[:-1, None, :] / 3.0
    tradable = np.ones((days, n_syms), dtype=bool)
    tradable[-1, :] = False
    eligible = tradable.copy()
    retire = np.zeros((days, n_syms), dtype=bool)
    # Delist last symbol inside active trading window
    delist_idx = days - 20
    retire[delist_idx, -1] = True
    tradable[delist_idx:, -1] = False
    eligible[delist_idx:, -1] = False
    opens[delist_idx, -1] = closes[delist_idx - 1, -1]
    panel = Panel("coin_um", dates, symbols, opens, closes, settlements, tradable, eligible, retire)
    views = Views(panel, dict(signal_close=closes, high=highs, low=lows, funding=funding))
    # Quote volume increasing with symbol index so liquidity rank is clean
    base_qvol = np.linspace(2e6, 2e7, n_syms)[None, :] * (1.0 + 0.1 * rng.random((days - 1, n_syms)))
    qvol = np.where(tradable[:-1], base_qvol, np.nan)
    return panel, views, qvol


def _evidence(excess, y2021=0.1, y2022=0.1, end="2023-10-31"):
    refs = ("BTC", "ALT_EW", "BTC_CASH_50_50")
    return dict(
        excess_vs_benchmark=excess,
        benchmarks={ref: dict(excess_cagr=excess, dates=["2020-11-01", end], days=1095)
                    for ref in refs},
        year_metrics={ref: dict(excess_by_year={"2021": y2021, "2022": y2022, "2023": 0.05},
                                without_largest_year=min(y2021 + 0.05, y2022 + 0.05))
                      for ref in refs},
        rebalance_decisions=200,
        mean_target_exposure=0.5,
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
            scope="z30:r17:coin",
            status=status,
            cell_json=encode(dict(cell=cell)).decode(),
            metrics_json=encode(ev).decode() if ev is not None else "{}",
        ))
        db.execute("INSERT INTO cells VALUES(?,?,?,?,?,?)",
                   (cid, RUN, ordinal, status, "sha" if ev is not None else None, payload))


class Z30Test(unittest.TestCase):
    def test_grid_order_scenarios_representatives_and_exclusions(self):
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
        # Historical overlap exclusions
        self.assertFalse(is_valid_point((0, 1, 0, 0, 1, 100)))  # z20 bare baseline
        self.assertFalse(is_valid_point((0, 1, 0, 0, 3, 100)))  # z20 bare top_k scanned before
        self.assertFalse(is_valid_point((1, 1, 0, 0, 1, 100)))  # z21 exact baseline
        self.assertTrue(is_valid_point((1, 1, 0, 0, 3, 100)))   # z21 overlay with novel max_pos
        self.assertTrue(is_valid_point((0, 2, 0, 0, 1, 100)))   # z20 with novel period=2
        self.assertEqual(len(Plan(prefix(5000)).points), 5000)

    def test_declaration_and_plan_mutations_fail(self):
        pts = prefix(2)
        baseline = spec(pts, 100)
        self.assertEqual(declaration(baseline)[0][1].total, 14)
        bad_points = (
            ((0, 4, 0, 20, 3, 50),),      # invalid period 4
            ((0, 2, 2, 20, 3, 50),),      # offset >= period
            ((0, 2, 0, 33, 3, 50),),      # invalid liq_q
            ((0, 2, 0, 20, 4, 50),),      # invalid max_pos
            ((0, 2, 0, 20, 3, 45),),      # invalid max_w
            ((0, 1, 0, 0, 1, 100),),      # excluded historical baseline
            (pts[0], pts[0]),             # duplicate
        )
        for change in (
            dict(run="r16"),
            dict(shards=16),
            dict(deadline_seconds=30000),
            dict(input_sha256="0" * 64),
            dict(liquidity_sha256="0" * 64),
            dict(liquidity_bytes=LIQUIDITY_BYTES + 1),
            *(dict(points=bp) for bp in bad_points),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                declaration({**baseline, **change})

    def test_pit_liquidity_causality_and_nesting(self):
        panel, _, qvol = _synth_panel(days=50, n_syms=10)
        masks = pit_liquidity_masks(qvol, panel.eligible, LIQ_QUANTILES)
        # Nesting: higher quantile is a subset of lower quantile on every day
        for lo, hi in zip(LIQ_QUANTILES, LIQ_QUANTILES[1:]):
            self.assertTrue(np.all(masks[hi] <= masks[lo]))
        # Top-25% (liq_q=75) keeps highest-volume symbol on day 25 (pre-delist) and excludes delisted day 30
        self.assertTrue(masks[75][25, -1])
        self.assertFalse(masks[75][25, 0])
        self.assertFalse(masks[75][30, -1])
        # Causality: perturbing future qvol[10:] (and qvol[26:]) must not alter prior masks
        for cut in (10, 26):
            qvol_future = qvol.copy()
            qvol_future[cut:, 0] = 1e15
            qvol_future[cut:, -1] = 1.0
            masks_future = pit_liquidity_masks(qvol_future, panel.eligible, LIQ_QUANTILES)
            for q in LIQ_QUANTILES:
                self.assertTrue(np.array_equal(masks[q][:cut], masks_future[q][:cut]))
        # Round-trip load_liquidity checks
        buf = BytesIO()
        np.savez_compressed(
            buf,
            dates_ms=panel.dates[:-1].as_unit("ms").asi8.astype(np.int64),
            symbols=np.asarray([s.encode("ascii") for s in panel.symbols], dtype="S24"),
            qvol_eff=qvol,
        )
        raw = buf.getvalue()
        loaded = load_liquidity(raw, digest(raw), panel)
        self.assertTrue(np.array_equal(np.isnan(loaded), np.isnan(qvol)))
        with self.assertRaises(ValueError):
            load_liquidity(raw, "0" * 64, panel)

    def test_rebalance_schedule_and_weekday_offset(self):
        dates = pd.date_range("2020-11-01", periods=100, freq="D", tz="UTC")
        self.assertTrue(rebalance_mask(dates, 1, 0).all())
        for wd in range(7):
            m = rebalance_mask(dates, 7, wd)
            expected = np.array([d.weekday() == wd for d in dates], dtype=bool)
            self.assertTrue(np.array_equal(m, expected))
        for p in PERIODS:
            total = np.zeros(len(dates), dtype=int)
            for o in range(p):
                total += rebalance_mask(dates, p, o).astype(int)
            self.assertTrue(np.all(total == 1))
        # Split invariance
        full = rebalance_mask(dates, 5, 3)
        self.assertTrue(np.array_equal(full[40:], rebalance_mask(dates[40:], 5, 3)))

    def test_cap_weights_waterfilling(self):
        w = np.array([0.6, 0.3, 0.05, 0.05])
        self.assertTrue(np.allclose(cap_weights(w, 1.0), w))
        c35 = cap_weights(w, 0.35)
        self.assertTrue(np.allclose(c35, [0.35, 0.35, 0.15, 0.15], atol=1e-12))
        self.assertAlmostEqual(float(c35.sum()), 1.0, places=12)
        # Single asset capped leaves residual cash
        c25 = cap_weights(np.array([1.0, 0.0, 0.0]), 0.25)
        self.assertTrue(np.allclose(c25, [0.25, 0.0, 0.0]))
        # Overlay-scaled weights with cap
        ov = cap_weights(np.array([0.30, 0.20, 0.0]), 0.25)
        self.assertTrue(np.allclose(ov, [0.25, 0.25, 0.0]))
        with self.assertRaises(ValueError):
            cap_weights(np.array([-0.1, 0.5]), 0.5)
        with self.assertRaises(ValueError):
            cap_weights(w, 0.0)

    def test_execute_parity_periodic_rebalance_cap_and_causality(self):
        panel, views, _ = _synth_panel(days=120, n_syms=6)
        tree = tree_factory("coin")(dict(lookback=10, threshold=-1.0, top_k=3, modules=("atr_stop",)))
        fees = (0.0006, 0.0006)
        # 1. Exact parity with k3_exec and z21_exec when period=1, max_weight=1.0
        for delay, cost in ((1, 1), (2, 1), (1, 2)):
            ref, ref_tape = k3_execute(tree, panel, views, fees, delay=delay, cost=cost)
            got, got_tape = z30_execute(tree, panel, views, fees, delay=delay, cost=cost,
                                        rebalance=rebalance_mask(panel.dates, 1, 0), max_weight=1.0)
            self.assertGreater(len(ref_tape), 20)
            self.assertEqual(len(ref_tape), len(got_tape))
            self.assertEqual(float(np.max(np.abs(ref.nav - got.nav))), 0.0)
        exp = np.full(len(panel.dates), 0.6)
        ref_ov, _ = z21_execute(tree, panel, views, fees, exposure=exp)
        got_ov, _ = z30_execute(tree, panel, views, fees, exposure=exp,
                                rebalance=rebalance_mask(panel.dates, 1, 0), max_weight=1.0)
        self.assertEqual(float(np.max(np.abs(ref_ov.nav - got_ov.nav))), 0.0)
        # 2. Periodic rebalancing only submits orders on scheduled days
        sched5 = rebalance_mask(panel.dates, 5, 0)
        res5, tape5 = z30_execute(tree, panel, views, fees, rebalance=sched5, max_weight=0.25)
        self.assertTrue(0 < len(tape5) < 20)
        self.assertTrue(all(sched5[day] for day in tape5))
        self.assertTrue(all(float(w.max()) <= 0.25 + 1e-12 for w in tape5.values()))
        # 3. Prefix causality: perturbing closes after day 90 must not change decisions or NAV <= 90
        opens2 = panel.opens.copy()
        closes2 = panel.closes.copy()
        opens2[91:] *= 2.0
        closes2[91:] *= 2.0
        panel2 = Panel(panel.market, panel.dates, panel.symbols, opens2, closes2,
                       panel.settlements, panel.tradable, panel.eligible, panel.retire)
        views2 = Views(panel2, dict(signal_close=closes2, high=views.values["high"],
                                    low=views.values["low"], funding=views.values["funding"]))
        res5_p, tape5_p = z30_execute(tree, panel2, views2, fees, rebalance=sched5, max_weight=0.25)
        self.assertTrue(np.array_equal(res5.nav[0, :91], res5_p.nav[0, :91]))
        for day in tape5:
            if day <= 90:
                self.assertTrue(np.array_equal(tape5[day], tape5_p[day]))

    def test_merge_replay_upgrade_and_conflicts(self):
        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            row = dict(ordinal=0, cell_id="a" * 64, v2="b" * 64, data_hash="c" * 64,
                       cell='{"sample":"full","cost":1,"delay":1}', status="missing",
                       evidence=None, error=None, denominator=True, scope=SCOPE,
                       market="coin", versions="{}")
            self.assertEqual(upsert(db, RUN, row, None, "batch", "part", 0.0), "inserted")
            self.assertEqual(upsert(db, RUN, row, None, "batch", "part", 0.0), "replayed")
            ok_row = {**row, "status": "ok", "evidence": '{"excess_vs_benchmark":0.5}'}
            self.assertEqual(upsert(db, RUN, ok_row, "sha1", "batch", "part", 0.3), "upgraded")
            self.assertEqual(upsert(db, RUN, ok_row, "sha1", "batch", "part", 0.3), "replayed")
            self.assertEqual(upsert(db, RUN, row, None, "batch", "part", 0.0), "replayed")
            bad = {**row, "status": "ok", "evidence": '{"excess_vs_benchmark":0.9}'}
            with self.assertRaises(ValueError):
                upsert(db, RUN, bad, "sha2", "batch", "part", 0.3)
            with self.assertRaises(ValueError):
                upsert(db, RUN, {**ok_row, "cell_id": "d" * 64}, "sha1", "batch", "part", 0.3)
            self.assertEqual(summary(db)["cells_counted_in_denominator"], 1)

    def test_analysis_cash_and_momentum_gates(self):
        pts = [
            (0, 7, 0, 40, 3, 50),  # center KEEP
            (0, 7, 0, 20, 3, 50),  # neighbor liq-1
            (0, 7, 0, 50, 3, 50),  # neighbor liq+1
            (0, 7, 0, 40, 2, 50),  # neighbor pos-1
            (0, 7, 0, 40, 5, 50),  # neighbor pos+1
            (0, 7, 0, 40, 3, 100), # neighbor cap-1
            (0, 7, 0, 40, 3, 35),  # neighbor cap+1
            (0, 7, 6, 40, 3, 50),  # neighbor offset-1
            (0, 7, 1, 40, 3, 50),  # neighbor offset+1
            (1, 7, 0, 40, 3, 50),  # PRUNED_YEAR_DEPENDENT (y2022 < 0)
            (2, 7, 0, 40, 3, 50),  # PRUNED_DELAY_FRAGILE
        ]
        grid = Grid(pts)
        with sqlite3.connect(":memory:") as db:
            db.executescript(SCHEMA)
            for idx in range(9):
                _insert_setting(db, idx, grid, idx, [_evidence(0.5)] * 7)
            _insert_setting(db, 9, grid, 9, [_evidence(0.5, y2022=-0.1)] * 7)
            _insert_setting(db, 10, grid, 10, [_evidence(0.5), _evidence(0.5), _evidence(-0.1), *([_evidence(0.5)] * 4)])
            states, mom, _, _, _, _, _, by_wd, keep, _, _ = process(
                db, lambda arm: {ref: 0.2 for ref in arm["benchmarks"]}
            )
        self.assertEqual(states["KEEP"], 9)
        self.assertEqual(states["PRUNED_YEAR_DEPENDENT"], 1)
        self.assertEqual(states["PRUNED_DELAY_FRAGILE"], 1)
        self.assertEqual(len(keep), 9)
        self.assertEqual(mom["KEEP"], 1)  # center has 8/8 execution neighbors >= half
        self.assertEqual(by_wd["wd0.KEEP"], 7)
        retained, pool = exec_neighbors(pts[0], {p: 0.5 for p in pts[:9]})
        self.assertEqual((retained, pool), (8, 8))

    def test_cloud_env_contract_and_ast_undefined_names(self):
        tpl = (HERE / "z30_userdata.sh.tpl").read_text()
        runner = (HERE / "z30_run.py").read_text()
        self.assertEqual(sorted(set(re.findall(r"export\s+(Z30_[A-Z0-9_]+)=1", tpl))),
                         ["Z30_CLOUD_RUNTIME"])
        self.assertEqual(sorted(set(re.findall(r'os\.environ\.get\("(Z30_[A-Z0-9_]+)"\)', runner))),
                         ["Z30_CLOUD_RUNTIME"])
        checked = ast_undefined_check(HERE)
        self.assertGreaterEqual(len(checked), 10)
        self.assertTrue(all(v == 0 for v in checked.values()))


if __name__ == "__main__":
    unittest.main()
