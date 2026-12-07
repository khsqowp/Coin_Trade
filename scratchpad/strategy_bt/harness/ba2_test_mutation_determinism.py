"""BA2 mutation tests (delay removal, sign flip, cost removal) and parallel determinism tests."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
from pathlib import Path
import sys
import unittest

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from ba2_eval import (
    COIN_BASE_FEE,
    US_BASE_FEE,
    bonferroni_adjust,
    circular_shift_null_coin,
    deflated_sharpe_ratio,
    evaluate_cell,
    holm_adjust,
    simulate_coin_weights,
    simulate_us_weights,
)
from ba2_loaders import load_coin_universe, load_us_etf_universe, make_synthetic_coin_panel
from ba2_registry import CellSpec, get_plugin, list_plugins, make_cell_spec


# Top-level worker function for ProcessPoolExecutor determinism test (must be picklable)
def _eval_worker_task(task: tuple[dict, int]) -> tuple[str, str]:
    cell_dict, n_shifts = task
    cell = CellSpec(
        cell_id=cell_dict["cell_id"],
        pair_key=cell_dict["pair_key"],
        market=cell_dict["market"],
        plugin=cell_dict["plugin"],
        universe_mode=cell_dict["universe_mode"],
        params=cell_dict["params"],
        cost_mult=cell_dict["cost_mult"],
        lag=cell_dict["lag"],
        min_qvol_usd=cell_dict["min_qvol_usd"],
        delist_haircut=cell_dict["delist_haircut"],
    )
    if cell.market == "coin":
        panel = load_coin_universe(cell.universe_mode, min_qvol_usd=cell.min_qvol_usd)
    else:
        panel = load_us_etf_universe(cell.universe_mode)
    res = evaluate_cell(cell, panel, n_null_shifts=n_shifts, seed=20261207, run_oos_checks=True)
    canonical = json.dumps(res, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return cell.cell_id, canonical


class TestBA2MutationAndDeterminism(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.coin_panel = load_coin_universe("with_delisted", min_qvol_usd=1_000_000.0)
        cls.us_panel = load_us_etf_universe("survivor_only")

    def test_coin_mutations_delay_sign_cost_and_haircut(self) -> None:
        """Removing delay, flipping sign, removing costs, and delist haircut MUST alter outputs."""
        panel = self.coin_panel
        spec = get_plugin("ba2_coin_momentum")
        params = spec.default_params
        days = np.arange(spec.warmup, panel.n_complete, spec.step_fn(params), dtype=int)
        weights = spec.weights_fn(panel, days, params)

        # 0. Fail-closed lag=0 guard
        with self.assertRaises(ValueError):
            simulate_coin_weights(panel, days, weights, fee=COIN_BASE_FEE, lag=0)

        base = simulate_coin_weights(panel, days, weights, fee=COIN_BASE_FEE, lag=1)
        lag0 = simulate_coin_weights(panel, days, weights, fee=COIN_BASE_FEE, lag=0, allow_zero_lag=True)
        lag2 = simulate_coin_weights(panel, days, weights, fee=COIN_BASE_FEE, lag=2)
        flipped = simulate_coin_weights(panel, days, -weights, fee=COIN_BASE_FEE, lag=1)
        zero_fee = simulate_coin_weights(panel, days, weights, fee=0.0, lag=1)
        fee_2x = simulate_coin_weights(panel, days, weights, fee=2.0 * COIN_BASE_FEE, lag=1)

        # 1. Delay removal / extra delay changes result
        self.assertGreater(abs(base["metrics"]["net_return"] - lag0["metrics"]["net_return"]), 1e-4)
        self.assertGreater(abs(base["metrics"]["net_return"] - lag2["metrics"]["net_return"]), 1e-4)
        # 2. Sign flip changes result substantially
        self.assertGreater(abs(base["metrics"]["net_return"] - flipped["metrics"]["net_return"]), 1e-3)
        self.assertGreater(abs(base["metrics"]["sharpe"] - flipped["metrics"]["sharpe"]), 0.05)
        # 3. Cost removal strictly improves net return, 2x cost strictly reduces net return
        self.assertGreater(zero_fee["metrics"]["net_return"], base["metrics"]["net_return"])
        self.assertGreater(base["metrics"]["net_return"], fee_2x["metrics"]["net_return"])

        # 4. Delist haircut mutation on synthetic collapse panel
        syn = make_synthetic_coin_panel(n_days=160, n_survivors=8, n_delisted=4, seed=42, mode="with_delisted")
        rev = get_plugin("ba2_coin_short_reversal")
        rp = {"lb": 2, "k": 3, "rebal_step": 1, "vol_norm": False}
        rdays = np.arange(rev.warmup, syn.n_complete, 1, dtype=int)
        rw = rev.weights_fn(syn, rdays, rp)
        h0 = simulate_coin_weights(syn, rdays, rw, fee=COIN_BASE_FEE, lag=1, haircut=0.0)
        h30 = simulate_coin_weights(syn, rdays, rw, fee=COIN_BASE_FEE, lag=1, haircut=0.30)
        self.assertGreater(h0["metrics"]["forced_delist_exits"], 0)
        self.assertNotAlmostEqual(h0["metrics"]["net_return"], h30["metrics"]["net_return"], places=4)

    def test_us_mutations_delay_sign_and_cost(self) -> None:
        """US ETF mutations: lag=0 fail-closed & sensitivity, inverted allocation, and fee monotonicity."""
        panel = self.us_panel
        spec = get_plugin("ba2_us_credit_corr_macro")
        params = spec.default_params
        days = np.arange(spec.warmup, panel.n_complete - 2, spec.step_fn(params), dtype=int)
        weights = spec.weights_fn(panel, days, params)

        with self.assertRaises(ValueError):
            simulate_us_weights(panel, days, weights, fee=US_BASE_FEE, lag=0)

        base = simulate_us_weights(panel, days, weights, fee=US_BASE_FEE, lag=1)
        lag0 = simulate_us_weights(panel, days, weights, fee=US_BASE_FEE, lag=0, allow_zero_lag=True)
        lag2 = simulate_us_weights(panel, days, weights, fee=US_BASE_FEE, lag=2)
        zero_fee = simulate_us_weights(panel, days, weights, fee=0.0, lag=1)
        fee_2x = simulate_us_weights(panel, days, weights, fee=2.0 * US_BASE_FEE, lag=1)
        # Invert allocation: swap risk-on SPY/QQQ weights with defensive IEF/TLT weights
        inv_weights = weights.copy()
        s_i, q_i, ief_i, tlt_i = (panel.symbols.index(s) for s in ("SPY", "QQQ", "IEF", "TLT"))
        inv_weights[:, [s_i, q_i, ief_i, tlt_i]] = weights[:, [ief_i, tlt_i, s_i, q_i]]
        flipped = simulate_us_weights(panel, days, inv_weights, fee=US_BASE_FEE, lag=1)

        self.assertGreater(abs(base["metrics"]["net_return"] - lag0["metrics"]["net_return"]), 1e-4)
        self.assertGreater(abs(base["metrics"]["net_return"] - lag2["metrics"]["net_return"]), 1e-4)
        self.assertGreater(abs(base["metrics"]["net_return"] - flipped["metrics"]["net_return"]), 0.05)
        self.assertGreater(zero_fee["metrics"]["net_return"], base["metrics"]["net_return"])
        self.assertGreater(base["metrics"]["net_return"], fee_2x["metrics"]["net_return"])

    def test_parallel_determinism_identical_outputs(self) -> None:
        """Parallel ProcessPoolExecutor and shuffled execution order must produce bit-identical JSON."""
        cells: list[CellSpec] = []
        for spec in list_plugins("coin")[:4]:
            cells.append(
                make_cell_spec(
                    market="coin", plugin=spec.name, universe_mode="with_delisted",
                    params=spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=1_000_000.0,
                )
            )
        for spec in list_plugins("us_etf")[:2]:
            cells.append(
                make_cell_spec(
                    market="us_etf", plugin=spec.name, universe_mode="survivor_only",
                    params=spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=0.0,
                )
            )

        n_shifts = 50
        tasks_fwd = [(c.to_dict(), n_shifts) for c in cells]
        tasks_rev = list(reversed(tasks_fwd))

        seq_fwd = dict(_eval_worker_task(t) for t in tasks_fwd)
        seq_rev = dict(_eval_worker_task(t) for t in tasks_rev)
        with ProcessPoolExecutor(max_workers=3, mp_context=multiprocessing.get_context("spawn")) as ex:
            par_res = dict(ex.map(_eval_worker_task, tasks_rev))

        self.assertEqual(set(seq_fwd.keys()), set(seq_rev.keys()))
        self.assertEqual(set(seq_fwd.keys()), set(par_res.keys()))
        for cid in seq_fwd:
            self.assertEqual(seq_fwd[cid], seq_rev[cid], f"Order-dependent mismatch for {cid}")
            self.assertEqual(seq_fwd[cid], par_res[cid], f"Parallel-execution mismatch for {cid}")

    def test_post_processing_stats_and_null_invariants(self) -> None:
        # Bonferroni & Holm monotonicity
        pvals = [0.001, 0.02, 0.005]
        bonf = bonferroni_adjust(pvals, 100)
        holm = holm_adjust(pvals, 100)
        self.assertAlmostEqual(bonf[0], 0.1, places=12)
        self.assertAlmostEqual(bonf[1], 1.0, places=12)
        self.assertAlmostEqual(holm[0], 0.1, places=12)
        self.assertAlmostEqual(holm[2], 0.005 * 99, places=12)
        self.assertAlmostEqual(holm[1], 1.0, places=12)
        for h, b in zip(holm, bonf):
            self.assertLessEqual(h, b + 1e-12)

        # DSR strictly decreases as trial denominator N increases
        d1 = deflated_sharpe_ratio(1.5, n_obs=1000, skew=0.0, ex_kurt=0.0, n_trials=1, ann_factor=365.0)
        d10 = deflated_sharpe_ratio(1.5, n_obs=1000, skew=0.0, ex_kurt=0.0, n_trials=10, ann_factor=365.0)
        d1000 = deflated_sharpe_ratio(1.5, n_obs=1000, skew=0.0, ex_kurt=0.0, n_trials=1000, ann_factor=365.0)
        self.assertGreater(d1["dsr"], d10["dsr"])
        self.assertGreater(d10["dsr"], d1000["dsr"])

        # Constant-weight strategy circular-shift null -> emp_p == 1.0
        syn = make_synthetic_coin_panel(n_days=90, n_survivors=6, n_delisted=0, seed=7, mode="survivor_only")
        days = np.arange(30, syn.n_complete, 5, dtype=int)
        const_w = np.zeros((len(days), syn.n_symbols), dtype=float)
        const_w[:, 0] = 0.5
        null_res = circular_shift_null_coin(syn, days, const_w, fee=COIN_BASE_FEE, lag=1, n_shifts=40, seed=9)
        self.assertAlmostEqual(null_res["emp_p_net"], 1.0, places=12)
        self.assertAlmostEqual(null_res["emp_p_sharpe"], 1.0, places=12)


if __name__ == "__main__":
    unittest.main()
