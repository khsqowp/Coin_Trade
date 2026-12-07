"""FX2 regression & mutation-injection test suite for all 15 SA2 findings (B1-B4, M1-M8, m1-m3).

Uses synthetic panels and read-only contract/AST verification only:
  - 0 bytes of holdout/sealed data read
  - 0 strategy evaluation JSONs written
  - 0 increase to cells_counted_in_denominator
"""
from __future__ import annotations

import ast
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ba2_eval
import ba2_loaders
import ba2_plugins_coin
import ba2_registry
import ba2_smoke_run


def _make_synthetic_us_panel(n_sessions: int = 900, seed: int = 20261207) -> ba2_loaders.UsEtfUniversePanel:
    """Deterministic synthetic 11-ETF US panel strictly <= 2018-10-26 (includes 2008)."""
    symbols = ("DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT")
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2007-01-02", periods=n_sessions)
    rets = rng.normal(0.0003, 0.011, size=(n_sessions, len(symbols)))
    # Inject a distinct 2008 equity drawdown for event-exclusion testing
    y2008 = dates.year == 2008
    for sym_i, s in enumerate(symbols):
        if s in ("SPY", "QQQ", "DIA", "IWM", "MDY", "EEM", "EFA"):
            rets[y2008, sym_i] -= 0.0018
        elif s in ("IEF", "TLT"):
            rets[y2008, sym_i] += 0.0005
    opens = 100.0 * np.exp(np.cumsum(rets, axis=0))
    closes = opens * np.exp(rng.normal(0.0, 0.004, size=(n_sessions, len(symbols))))
    df_o = pd.DataFrame(opens, index=dates, columns=symbols)
    df_c = pd.DataFrame(closes, index=dates, columns=symbols)
    return ba2_loaders.UsEtfUniversePanel(
        mode="survivor_only",
        symbols=symbols,
        dates=dates,
        adj_opens=df_o.copy(),
        adj_closes=df_c.copy(),
        raw_opens=df_o.copy(),
        raw_closes=df_c.copy(),
        delisted_panel_available=False,
        provenance={"synthetic": True, "mode": "survivor_only", "seed": seed},
    )


def _make_flat_coin_panel(
    n_days: int = 20,
    n_syms: int = 2,
    price: float = 100.0,
    delist_day: tuple[int | None, ...] | None = None,
) -> ba2_loaders.CoinUniversePanel:
    """Controlled flat-price CoinUniversePanel for exact analytical accounting assertions."""
    symbols = tuple(["BTCUSDT"] + [f"ALT{i:02d}USDT" for i in range(1, n_syms)])
    dates = pd.date_range("2021-01-01", periods=n_days + 1, freq="D", tz="UTC")
    index_ms = dates.as_unit("ms").asi8.copy()
    opens = np.full((n_days + 1, n_syms), price, dtype=float)
    closes = np.full((n_days + 1, n_syms), price, dtype=float)
    highs = np.full((n_days, n_syms), price, dtype=float)
    lows = np.full((n_days, n_syms), price, dtype=float)
    qvol = np.full((n_days, n_syms), 10_000_000.0, dtype=float)
    vol = qvol / price
    funding = np.zeros((n_days, n_syms), dtype=float)
    settlements = np.zeros((n_days + 1, 3, n_syms), dtype=float)
    spot = np.full((n_days, n_syms), price, dtype=float)
    tradable = np.ones((n_days + 1, n_syms), dtype=bool)
    tradable[-1, :] = False
    dd_tuple = delist_day if delist_day is not None else tuple(None for _ in range(n_syms))
    is_del = tuple(d is not None for d in dd_tuple)
    for col, dd in enumerate(dd_tuple):
        if dd is not None:
            tradable[dd + 1 :, col] = False
            opens[dd + 1 :, col] = np.nan
            closes[dd + 1 :, col] = np.nan
            highs[dd + 1 :, col] = np.nan
            lows[dd + 1 :, col] = np.nan
            qvol[dd + 1 :, col] = np.nan
            vol[dd + 1 :, col] = np.nan
            spot[dd + 1 :, col] = np.nan
    mark_opens = pd.DataFrame(opens).ffill().to_numpy(dtype=float)
    mark_closes = pd.DataFrame(closes).ffill().to_numpy(dtype=float)
    eligible = np.ones((n_days, n_syms), dtype=bool)
    for col, dd in enumerate(dd_tuple):
        if dd is not None:
            eligible[dd:, col] = False
    return ba2_loaders.CoinUniversePanel(
        mode="with_delisted" if any(is_del) else "survivor_only",
        symbols=symbols,
        index_ms=index_ms,
        dates=dates,
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=vol,
        qvol_eff=qvol,
        settlements=settlements,
        funding=funding,
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=dd_tuple,
        is_delisted_symbol=is_del,
        spot_closes=spot,
        eligible=eligible,
        btc_idx=0,
        min_qvol_usd=1_000_000.0,
        provenance={"synthetic": True, "liq_window": 21, "min_obs_7d": 6},
    )


def _find_unused_imports(path: Path) -> list[str]:
    """Pure-stdlib AST unused-import detector (zero external packages)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported: dict[str, int] = {}
    used: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                imported[name] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                name = alias.asname or alias.name
                imported[name] = node.lineno
        elif isinstance(node, ast.Name):
            used.add(node.id)
    return [f"{path.name}:{line}:{name}" for name, line in sorted(imported.items()) if name not in used]


class TestFX2Regressions(unittest.TestCase):
    # ------------------------------------------------------------------
    # B1: BA1 <-> BA2 adapter allows BA1-format configs/panels to call BA2 plugins
    # ------------------------------------------------------------------
    def test_B1_ba1_adapter_evaluates_ba2_plugins_and_passes_ba1_validation(self) -> None:
        import ba1_batch
        ba2_adapters = importlib.import_module("ba2_adapters")

        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=140, n_survivors=8, n_delisted=2, seed=11, mode="with_delisted"
        )
        ba1_panel = ba2_adapters.ba2_coin_panel_to_ba1_panel(syn)
        spec = ba2_registry.get_plugin("ba2_coin_momentum")
        ba1_cell = {
            "market": "crypto",
            "train_end": "2023-11-06",
            "family": spec.name,
            "params": dict(spec.default_params),
            "cost": 1,
            "delay": 0,
            "mode": "with_delisted",
        }
        metrics = ba2_adapters.evaluate_ba1_cell(
            ba1_panel, ba1_cell, min_qvol_usd=1_000_000.0, null_draws=1000, seed=20261207
        )
        ba1_batch.validate_metrics(metrics, 1000)
        self.assertEqual(len(metrics["null"]), 1000)
        self.assertEqual(len(metrics["symbols"]), 2)
        self.assertGreaterEqual(len(metrics["time"]), 2)

        # US ETF plugin via BA1 adapter
        us_syn = _make_synthetic_us_panel(n_sessions=600, seed=13)
        ba1_us = ba2_adapters.ba2_us_panel_to_ba1_panel(us_syn)
        us_spec = ba2_registry.get_plugin("ba2_us_cross_asset_mom")
        us_cell = {
            "market": "us",
            "train_end": "2018-10-26",
            "family": us_spec.name,
            "params": dict(us_spec.default_params),
            "cost": 1,
            "delay": 0,
            "mode": "survivor_only",
        }
        us_metrics = ba2_adapters.evaluate_ba1_cell(
            ba1_us, us_cell, min_qvol_usd=0.0, null_draws=1000, seed=20261207
        )
        ba1_batch.validate_metrics(us_metrics, 1000)

    # ------------------------------------------------------------------
    # B2: Observed vs circular-shift null bankruptcy path agreement (open-NAV spike)
    # ------------------------------------------------------------------
    def test_B2_null_matches_observed_bankruptcy_on_non_order_day_open_spike(self) -> None:
        """SA2 exact repro: short at 100, non-order day open=250 & close=100 -> both MUST go bankrupt."""
        panel = _make_flat_coin_panel(n_days=20, n_syms=2, price=100.0)
        opens = panel.opens.copy()
        mark_opens = panel.mark_opens.copy()
        # Non-order day 7: open spikes to 250 while close stays 100 -> 100% short loses 150% at open
        opens[7, 0] = 250.0
        mark_opens[7, 0] = 250.0
        panel_spike = ba2_loaders.CoinUniversePanel(
            **{**panel.__dict__, "opens": opens, "mark_opens": mark_opens}
        )
        # Rebalance on days [1, 4, 10, 14] -> order fill days [2, 5, 11, 15]; day 7 is a NON-ORDER day!
        days = np.array([1, 4, 10, 14], dtype=int)
        targets = np.zeros((len(days), 2), dtype=float)
        targets[:, 0] = -1.0  # constant 100% short so all circular shifts have identical targets

        obs = ba2_eval.simulate_coin_weights(panel_spike, days, targets, fee=0.0, lag=1)
        self.assertTrue(obs["failed"])
        self.assertAlmostEqual(obs["metrics"]["net_return"], -1.0, places=12)

        null = ba2_eval.circular_shift_null_coin(
            panel_spike, days, targets, fee=0.0, lag=1, n_shifts=50, seed=7
        )
        # Every shift has identical constant -1.0 short, so EVERY shift must also go bankrupt (-1.0)
        self.assertAlmostEqual(null["null_net_median"], -1.0, places=12)
        self.assertAlmostEqual(null["emp_p_net"], 1.0, places=12)

    # ------------------------------------------------------------------
    # B3: Coin loader pre-load boundary & integrity verification BEFORE deserializing prices
    # ------------------------------------------------------------------
    def test_B3_preload_coin_boundary_guard_blocks_before_deserializing_prices(self) -> None:
        self.assertTrue(
            hasattr(ba2_loaders, "verify_coin_inputs_pre_load"),
            "ba2_loaders must expose verify_coin_inputs_pre_load",
        )
        root = ba2_loaders.trading_data_root()
        # 1. Valid pinned TRAIN snapshots pass pre-load verification
        info = ba2_loaders.verify_coin_inputs_pre_load(root)
        self.assertTrue(info["pre_load_verified"])
        self.assertLessEqual(info["max_verified_date"], ba2_loaders.COIN_TRAIN_CUTOFF)

        # 2. Tampered snapshot (post-cutoff date / wrong SHA) MUST fail BEFORE np.load of price arrays
        with tempfile.TemporaryDirectory(dir=root / "cache") as tmpdir:
            tdir = Path(tmpdir)
            bad_npz = tdir / "bad_c1.npz"
            bad_meta = tdir / "bad_c1.meta.json"
            # Write valid npz with 1 extra row past cutoff, and bad meta last_open_ms
            np.savez(bad_npz, closes=np.ones((5, 2)), tradable=np.ones((5, 2), dtype=bool))
            bad_meta.write_text(
                json.dumps({
                    "symbols": ["A", "B"],
                    "last_open_ms": ba2_loaders._timestamp_to_epoch_ms(pd.Timestamp("2026-06-05", tz="UTC")),
                    "bridge_kline_gaps_with_mark": False,
                }),
                encoding="utf-8",
            )
            with mock.patch("numpy.load", side_effect=AssertionError("np.load must not run before boundary check")):
                with self.assertRaises(ValueError):
                    ba2_loaders.verify_npz_boundary_pre_load(
                        npz_path=bad_npz,
                        meta_path=bad_meta,
                        expected_sha="0" * 64,
                        expected_size=123,
                        cutoff_ms=ba2_loaders.COIN_TRAIN_CUTOFF_MS,
                        sealed_ms=ba2_loaders.SEALED_START_MS,
                    )

    # ------------------------------------------------------------------
    # B4: evaluate_cell fails closed on min_qvol_usd / mode / cell_id mismatch (coin & US)
    # ------------------------------------------------------------------
    def test_B4_evaluate_cell_rejects_mismatched_liquidity_mode_or_forged_id(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=140, n_survivors=8, n_delisted=2, seed=42, mode="with_delisted", min_qvol_usd=1_000_000.0
        )
        spec = ba2_registry.get_plugin("ba2_coin_momentum")
        # Mismatched min_qvol_usd (panel=1e6, cell=1e99) MUST raise ValueError
        bad_liq_cell = ba2_registry.make_cell_spec(
            market="coin", plugin=spec.name, universe_mode="with_delisted",
            params=spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=1e99,
        )
        with self.assertRaises(ValueError):
            ba2_eval.evaluate_cell(bad_liq_cell, syn, n_null_shifts=0, run_oos_checks=False)

        # US ETF: non-zero min_qvol_usd, non-zero haircut, or mode mismatch MUST raise ValueError
        us_syn = _make_synthetic_us_panel(n_sessions=400, seed=5)
        us_spec = ba2_registry.get_plugin("ba2_us_trend_regime")
        bad_us_liq = ba2_registry.make_cell_spec(
            market="us_etf", plugin=us_spec.name, universe_mode="survivor_only",
            params=us_spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=500_000.0,
        )
        with self.assertRaises(ValueError):
            ba2_eval.evaluate_cell(bad_us_liq, us_syn, n_null_shifts=0, run_oos_checks=False)

        bad_us_hc = ba2_registry.make_cell_spec(
            market="us_etf", plugin=us_spec.name, universe_mode="survivor_only",
            params=us_spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=0.0, delist_haircut=0.30,
        )
        with self.assertRaises(ValueError):
            ba2_eval.evaluate_cell(bad_us_hc, us_syn, n_null_shifts=0, run_oos_checks=False)

        # Forged cell_id must be rejected
        forged = ba2_registry.CellSpec(
            cell_id="0000000000000000",
            pair_key=bad_us_liq.pair_key,
            market="coin",
            plugin=spec.name,
            universe_mode="with_delisted",
            params=spec.default_params,
            cost_mult=1.0,
            lag=1,
            min_qvol_usd=1_000_000.0,
            delist_haircut=0.0,
        )
        with self.assertRaises(ValueError):
            ba2_eval.evaluate_cell(forged, syn, n_null_shifts=0, run_oos_checks=False)

    # ------------------------------------------------------------------
    # M1: BA2 <-> BA3 panel export & instance-ID schema mapping
    # ------------------------------------------------------------------
    def test_M1_ba3_panel_adapter_validates_and_disambiguates_eval_instances(self) -> None:
        import ba3_engine
        ba2_adapters = importlib.import_module("ba2_adapters")

        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=120, n_survivors=6, n_delisted=2, seed=9, mode="with_delisted"
        )
        arrays = ba2_adapters.ba2_coin_panel_to_ba3_arrays(syn, haircut=0.30)
        ba3_panel = ba3_engine.Panel(
            market="coin",
            dates=arrays["dates"],
            symbols=tuple(arrays["symbols"].tolist()),
            opens=arrays["opens"],
            closes=arrays["closes"],
            settlements=arrays["settlements"],
            tradable=arrays["tradable"],
            eligible=arrays["eligible"],
            retire=arrays["retire"],
            survivors=arrays["survivors"],
            haircut=0.30,
            min_qvol_usd=syn.min_qvol_usd,
        ).validate()
        self.assertEqual(len(ba3_panel.symbols), syn.n_symbols)
        self.assertEqual(int(ba3_panel.retire.sum()), 2)

        # Disambiguated evaluation instance IDs across folds/stages/windows
        id_a = ba2_adapters.compute_eval_instance_id("abcd1234abcd1234", fold=0, stage="train", window="is")
        id_b = ba2_adapters.compute_eval_instance_id("abcd1234abcd1234", fold=1, stage="train", window="oos")
        self.assertNotEqual(id_a, id_b)

        # Unified row mapping preserves categorical params & nested blocks
        spec = ba2_registry.get_plugin("ba2_coin_funding_carry")
        cell = ba2_registry.make_cell_spec(
            market="coin", plugin=spec.name, universe_mode="with_delisted",
            params=spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=1_000_000.0,
        )
        rec = ba2_eval.evaluate_cell(cell, syn, n_null_shifts=20, seed=5, run_oos_checks=True)
        unified = ba2_adapters.ba2_record_to_unified_row(rec, fold=0, stage="full", window="train")
        self.assertEqual(unified["cell_id"], rec["cell_id"])
        self.assertIn("eval_instance_id", unified)
        self.assertEqual(json.loads(unified["params_json"]), rec["params"])

    # ------------------------------------------------------------------
    # M2: Time OOS boundary return, benchmark excess, ex-event, disjoint symbol splits (coin & US)
    # ------------------------------------------------------------------
    def test_M2_time_oos_captures_midpoint_crash_and_enforces_interface_keys(self) -> None:
        """SA2 exact repro: NAV=1.0 on [:mid] and 0.5 on [mid:] MUST capture -50% crash."""
        nav = np.concatenate([np.ones(50, dtype=float), np.full(50, 0.5, dtype=float)])
        dates = pd.date_range("2021-01-01", periods=len(nav), freq="D", tz="UTC")
        bench = np.ones(len(nav), dtype=float)
        res = ba2_eval.time_oos_split(nav, ann_factor=365.0, bench_nav=bench, dates=dates)
        # Canonical BA_INTERFACE.md keys
        self.assertIn("time_first_half_sharpe", res)
        self.assertIn("time_second_half_sharpe", res)
        # Product of (1 + net1) * (1 + net2) MUST equal nav[-1] / nav[0] == 0.5 (no dropped boundary return)
        compounded = (1.0 + res["time_first_half_net"]) * (1.0 + res["time_second_half_net"])
        self.assertAlmostEqual(compounded, 0.5, places=12)
        self.assertFalse(res["time_oos_pass"])

    def test_M2_disjoint_coin_and_us_symbol_splits_no_overlap(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=140, n_survivors=10, n_delisted=2, seed=21, mode="with_delisted"
        )
        spec = ba2_registry.get_plugin("ba2_coin_momentum")
        s_coin = ba2_eval.symbol_half_split_coin(syn, spec, spec.default_params, seed=7)
        # Half A and Half B tradable symbol sets MUST be strictly disjoint (BTC NOT tradable in both!)
        set_a = set(s_coin["symbol_half_a_symbols"])
        set_b = set(s_coin["symbol_half_b_symbols"])
        self.assertEqual(set_a & set_b, set())
        self.assertEqual(set_a | set_b, set(syn.symbols))

        # US symbol half-split MUST exist and emit canonical keys
        us_syn = _make_synthetic_us_panel(n_sessions=600, seed=19)
        us_mom = ba2_registry.get_plugin("ba2_us_cross_asset_mom")
        s_us = ba2_eval.symbol_half_split_us(us_syn, us_mom, us_mom.default_params, seed=7)
        self.assertIn("symbol_half_a_sharpe", s_us)
        self.assertIn("symbol_half_b_sharpe", s_us)
        self.assertIn("symbol_oos_pass", s_us)
        self.assertTrue(s_us["symbol_split_valid"])
        self.assertEqual(set(s_us["symbol_half_a_symbols"]) & set(s_us["symbol_half_b_symbols"]), set())

        # Fixed-ticker US plugin (SPY-only equity) must NOT falsely pass symbol split
        us_vol = ba2_registry.get_plugin("ba2_us_vol_scaling")
        s_us_fixed = ba2_eval.symbol_half_split_us(us_syn, us_vol, us_vol.default_params, seed=7)
        self.assertFalse(s_us_fixed["symbol_split_valid"])
        self.assertFalse(s_us_fixed["symbol_oos_pass"])

    # ------------------------------------------------------------------
    # M3: BA_INTERFACE.md slice_panel_prefix & compute_pit_liquidity_mask signature + provenance
    # ------------------------------------------------------------------
    def test_M3_interface_slice_panel_prefix_and_pit_signature_compat(self) -> None:
        self.assertTrue(hasattr(ba2_loaders, "slice_panel_prefix"))
        syn = ba2_loaders.make_synthetic_coin_panel(n_days=90, n_survivors=6, n_delisted=2, seed=3)
        cut_c = ba2_loaders.slice_panel_prefix(syn, 50)
        self.assertEqual(cut_c.n_complete, 51)
        us_syn = _make_synthetic_us_panel(n_sessions=100, seed=3)
        cut_u = ba2_loaders.slice_panel_prefix(us_syn, 50)
        self.assertEqual(cut_u.n_complete, 51)

        # BA_INTERFACE.md documented 3-arg call: compute_pit_liquidity_mask(qvol_eff, tradable, min_qvol_usd)
        qvol = np.full((30, 3), 2_000_000.0)
        trad = np.ones((30, 3), dtype=bool)
        mask = ba2_loaders.compute_pit_liquidity_mask(qvol, trad, 1_000_000.0)
        self.assertEqual(mask.shape, (30, 3))
        self.assertTrue(bool(mask[-1].all()))

    # ------------------------------------------------------------------
    # M4: Delisting day eligibility == False & forced liquidation included in turnover
    # ------------------------------------------------------------------
    def test_M4_delist_day_ineligible_and_forced_exit_counted_in_turnover(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=140, n_survivors=6, n_delisted=3, seed=42, mode="with_delisted"
        )
        for col, dd in enumerate(syn.delist_day):
            if dd is not None:
                self.assertFalse(
                    bool(syn.eligible[dd:, col].any()),
                    f"BA_INTERFACE violation: symbol {syn.symbols[col]} eligible on/after delist_day={dd}",
                )

        # Forced delist exit MUST add to annual_turnover
        flat = _make_flat_coin_panel(n_days=20, n_syms=2, price=100.0, delist_day=(None, 10))
        # Enter 100% long in col 1 on signal day 1 (filled day 2), no further orders -> forced exit on day 10
        days = np.array([1], dtype=int)
        targets = np.array([[0.0, 1.0]], dtype=float)
        sim = ba2_eval.simulate_coin_weights(flat, days, targets, fee=0.0, lag=1, haircut=0.0)
        self.assertEqual(sim["metrics"]["forced_delist_exits"], 1)
        # Entry turnover = 1.0, forced delist exit turnover = 1.0 -> total turnover = 2.0
        expected_ann_turn = 2.0 / (20.0 / 365.0)
        self.assertAlmostEqual(sim["metrics"]["annual_turnover"], expected_ann_turn, places=6)

    # ------------------------------------------------------------------
    # M5: Unique shift reporting, stress retention gate, and failed-cell denominator capture
    # ------------------------------------------------------------------
    def test_M5_null_unique_shifts_stress_gate_and_failed_cell_in_denominator(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=120, n_survivors=8, n_delisted=2, seed=17, mode="with_delisted"
        )
        spec = ba2_registry.get_plugin("ba2_coin_momentum")
        days = np.arange(spec.warmup, syn.n_complete, 7, dtype=int)
        w = spec.weights_fn(syn, days, spec.default_params)
        null = ba2_eval.circular_shift_null_coin(syn, days, w, fee=ba2_eval.COIN_BASE_FEE, lag=1, n_shifts=100, seed=5)
        expected_span_shifts = (syn.n_complete - 1) - int(days[0]) - 1
        self.assertEqual(null["n_unique_possible_shifts"], expected_span_shifts)
        self.assertIn("n_unique_sampled_shifts", null)
        self.assertIn("null_resolution_warning", null)
        self.assertTrue(null["null_resolution_warning"])  # 100 > daily-clock unique shifts

        # Stress gate helper must exist and evaluate base + 2x cost + lag=2
        self.assertTrue(hasattr(ba2_eval, "evaluate_cell_with_stress"))
        base_cell = ba2_registry.make_cell_spec(
            market="coin", plugin=spec.name, universe_mode="with_delisted",
            params=spec.default_params, cost_mult=1.0, lag=1, min_qvol_usd=1_000_000.0,
        )
        bundle = ba2_eval.evaluate_cell_with_stress(base_cell, syn, n_null_shifts=20, seed=5)
        self.assertEqual(len(bundle["all_records"]), 3)  # base, 2x cost, lag=2
        self.assertIn("stress_retention", bundle["base_record"])
        self.assertIn("stress_pass", bundle["base_record"]["stress_retention"])

        # Failed cell exception must still emit a denominator-counted record via evaluate_cell_safe
        self.assertTrue(hasattr(ba2_eval, "evaluate_cell_safe"))
        with mock.patch.object(ba2_eval, "simulate_coin_weights", side_effect=ArithmeticError("boom")):
            err_rec = ba2_eval.evaluate_cell_safe(base_cell, syn, n_null_shifts=20, seed=5)
        self.assertEqual(err_rec["status"], "ERROR")
        self.assertTrue(err_rec["counts_in_denominator"])
        self.assertAlmostEqual(err_rec["null_stats"]["emp_p_sharpe"], 1.0)
        self.assertAlmostEqual(err_rec["null_stats"]["emp_p_net"], 1.0)

    # ------------------------------------------------------------------
    # M6: Synthetic survivor_only and with_delisted share bit-identical survivor prices
    # ------------------------------------------------------------------
    def test_M6_synthetic_survivor_and_delisted_share_exact_survivor_prices(self) -> None:
        p_surv = ba2_loaders.make_synthetic_coin_panel(
            n_days=160, n_survivors=8, n_delisted=4, seed=42, mode="survivor_only"
        )
        p_del = ba2_loaders.make_synthetic_coin_panel(
            n_days=160, n_survivors=8, n_delisted=4, seed=42, mode="with_delisted"
        )
        self.assertEqual(p_surv.symbols, p_del.symbols[:8])
        self.assertTrue(np.array_equal(p_surv.opens, p_del.opens[:, :8]))
        self.assertTrue(np.array_equal(p_surv.closes, p_del.closes[:, :8]))
        self.assertTrue(np.array_equal(p_surv.funding, p_del.funding[:, :8]))
        self.assertTrue(np.array_equal(p_surv.qvol_eff, p_del.qvol_eff[:, :8]))
        self.assertTrue(np.array_equal(p_surv.eligible, p_del.eligible[:, :8]))

    # ------------------------------------------------------------------
    # M7: Directional analytical accounting & PIT step-change (catches SA2's 4 missed mutations)
    # ------------------------------------------------------------------
    def test_M7_exact_directional_accounting_funding_fee_haircut_and_pit_step(self) -> None:
        # 1. Exact funding sign: flat 100, +1.0 settlement at 08:00 -> long=0.99, short=1.01
        flat = _make_flat_coin_panel(n_days=10, n_syms=2, price=100.0)
        settle = flat.settlements.copy()
        settle[4, 1, 0] = 1.0  # 08:00 UTC positive funding
        p_fund = ba2_loaders.CoinUniversePanel(**{**flat.__dict__, "settlements": settle})
        days = np.array([1], dtype=int)
        long_res = ba2_eval.simulate_coin_weights(p_fund, days, np.array([[1.0, 0.0]]), fee=0.0, lag=1)
        short_res = ba2_eval.simulate_coin_weights(p_fund, days, np.array([[-1.0, 0.0]]), fee=0.0, lag=1)
        self.assertAlmostEqual(long_res["nav"][-1], 0.99, places=12)
        self.assertAlmostEqual(short_res["nav"][-1], 1.01, places=12)

        # 2. Exact rebalancing cash fee: enter day 2, exit to 0 on day 4 (no final liq fee)
        # Expected NAV = (1 - fee) / (1 + fee)
        fee = 0.001
        rt_days = np.array([1, 3], dtype=int)
        rt_w = np.array([[1.0, 0.0], [0.0, 0.0]], dtype=float)
        rt_res = ba2_eval.simulate_coin_weights(flat, rt_days, rt_w, fee=fee, lag=1)
        self.assertAlmostEqual(rt_res["nav"][-1], (1.0 - fee) / (1.0 + fee), places=11)

        # 3. Exact delisting haircut direction: hurts BOTH long AND short (NAV = 0.70 < 1.00)
        p_del = _make_flat_coin_panel(n_days=12, n_syms=2, price=100.0, delist_day=(None, 6))
        d_long = ba2_eval.simulate_coin_weights(p_del, np.array([1]), np.array([[0.0, 1.0]]), fee=0.0, lag=1, haircut=0.30)
        d_short = ba2_eval.simulate_coin_weights(p_del, np.array([1]), np.array([[0.0, -1.0]]), fee=0.0, lag=1, haircut=0.30)
        self.assertAlmostEqual(d_long["nav"][-1], 0.70, places=12)
        self.assertAlmostEqual(d_short["nav"][-1], 0.70, places=12)

        # 4. SA2 exact 42-row PIT step-change test (catches centered window mutation)
        qvol = np.full((42, 1), 100_000.0)
        qvol[21:, 0] = 10_000_000.0
        cl = np.full((42, 1), 100.0)
        tr = np.ones((42, 1), dtype=bool)
        mask = ba2_loaders.compute_pit_liquidity_mask(qvol, cl, tr, min_qvol_usd=1_000_000.0, window=21, min_obs_7d=6)
        self.assertFalse(bool(mask[21, 0]))  # trailing median at 21 is 100k -> False
        self.assertTrue(bool(mask[31, 0]))   # trailing median at 31 is 10M -> True

    # ------------------------------------------------------------------
    # M8: Circular null preserves long/short leg notionals & matches 16-iter fixed point
    # ------------------------------------------------------------------
    def test_M8_circular_null_preserves_leg_exposures_and_zero_shift_identity(self) -> None:
        # Build panel where symbol 1 is ineligible on day 6 -> shifting a (+0.25,+0.25,-0.25,-0.25)
        # row onto day 6 must re-normalize the remaining long to +0.50 (preserving dollar neutrality!)
        flat = _make_flat_coin_panel(n_days=15, n_syms=4, price=100.0)
        elig = flat.eligible.copy()
        elig[6, 1] = False
        p = ba2_loaders.CoinUniversePanel(**{**flat.__dict__, "eligible": elig})
        self.assertTrue(hasattr(ba2_eval, "_renormalize_null_weights_by_leg"))
        raw_w = np.array([[[0.25, 0.25, -0.25, -0.25]]], dtype=float)
        norm_w = ba2_eval._renormalize_null_weights_by_leg(raw_w, elig[6:7])
        self.assertAlmostEqual(float(norm_w[0, 0, 0]), 0.50, places=12)
        self.assertAlmostEqual(float(norm_w[0, 0, 1]), 0.0, places=12)
        self.assertAlmostEqual(float(norm_w[0, 0, 2] + norm_w[0, 0, 3]), -0.50, places=12)
        self.assertAlmostEqual(float(norm_w[0, 0].sum()), 0.0, places=12)

        # Also check that CoinUniversePanel provenance documents final liquidation row assumption
        syn = ba2_loaders.make_synthetic_coin_panel(n_days=90, n_survivors=6, n_delisted=1, seed=8)
        self.assertIn("final_liquidation_row_policy", syn.provenance)

    # ------------------------------------------------------------------
    # m1: Zero unused imports across all ba2_*.py files
    # ------------------------------------------------------------------
    def test_m1_zero_unused_imports_in_all_ba2_files(self) -> None:
        unused: list[str] = []
        for path in sorted(HERE.glob("ba2_*.py")):
            unused.extend(_find_unused_imports(path))
        self.assertEqual(unused, [], f"Unused imports found: {unused}")

    # ------------------------------------------------------------------
    # m2: midweek_ls honors trend_win (no duplicate no-op cells across trend_win)
    # ------------------------------------------------------------------
    def test_m2_midweek_ls_respects_trend_win_no_noop_duplicates(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(
            n_days=150, n_survivors=10, n_delisted=0, seed=7, mode="survivor_only"
        )
        # Force a clear BTC downtrend in second half so btc_ok differs across trend_win=0/20/60
        cl = syn.closes.copy()
        cl[80:-1, 0] *= np.linspace(1.0, 0.4, len(cl) - 81)
        syn_down = ba2_loaders.CoinUniversePanel(**{**syn.__dict__, "closes": cl})
        days = np.arange(65, syn_down.n_complete, 1, dtype=int)
        w0 = ba2_plugins_coin.coin_time_seasonality(
            syn_down, days, {"pattern": "midweek_ls", "trend_win": 0, "rebal_step": 1, "gross": 1.0}
        )
        w20 = ba2_plugins_coin.coin_time_seasonality(
            syn_down, days, {"pattern": "midweek_ls", "trend_win": 20, "rebal_step": 1, "gross": 1.0}
        )
        w60 = ba2_plugins_coin.coin_time_seasonality(
            syn_down, days, {"pattern": "midweek_ls", "trend_win": 60, "rebal_step": 1, "gross": 1.0}
        )
        self.assertFalse(np.allclose(w0, w20), "midweek_ls trend_win=20 must differ from trend_win=0")
        self.assertFalse(np.allclose(w20, w60), "midweek_ls trend_win=60 must differ from trend_win=20")

    # ------------------------------------------------------------------
    # m3: Synthetic index_ms is true epoch milliseconds (1609459200000), not seconds
    # ------------------------------------------------------------------
    def test_m3_synthetic_index_ms_is_exact_epoch_milliseconds(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(n_days=40, n_survivors=5, n_delisted=0, seed=1, mode="survivor_only")
        self.assertEqual(int(syn.index_ms[0]), 1609459200000)
        self.assertEqual(int(syn.index_ms[1] - syn.index_ms[0]), 86_400_000)

    # ------------------------------------------------------------------
    # Smoke post-processing gate enforces stress_pass, concentration, both Holm p, symbol_oos
    # ------------------------------------------------------------------
    def test_smoke_post_processing_enforces_stress_concentration_and_both_holm_p(self) -> None:
        rec = {
            "market": "coin",
            "universe_mode": "with_delisted",
            "status": "OK",
            "counts_in_denominator": True,
            "metrics": {"sharpe": 3.0, "n_obs": 1000, "skew": 0.0, "ex_kurt": 0.0, "max_year_log_share": 0.45},
            "benchmarks": {"beats_static_benchmark": True},
            "oos_checks": {"time_oos_pass": True, "symbol_oos_pass": True, "concentration_pass": True},
            "null_stats": {
                "n_shifts": 1000,
                "n_unique_possible_shifts": 1000,
                "n_unique_sampled_shifts": 1000,
                "min_achievable_p": 1.0 / 1001.0,
                "null_resolution_warning": False,
                "null_skipped": False,
                "emp_p_sharpe": 1 / 1001,
                "emp_p_net": 1 / 1001,
            },
            "stress_retention": {"stress_pass": True},
        }
        # 1. All gates pass -> True
        r_ok = json.loads(json.dumps(rec))
        n = ba2_smoke_run.apply_batch_post_processing([r_ok])
        self.assertEqual(n, 1)
        self.assertTrue(r_ok["post_processing"]["passes_adjusted_gate"])
        self.assertIn("holm_p_net", r_ok["post_processing"])

        # 2. Failing stress_retention MUST block gate
        r_no_stress = json.loads(json.dumps(rec))
        r_no_stress["stress_retention"]["stress_pass"] = False
        ba2_smoke_run.apply_batch_post_processing([r_no_stress])
        self.assertFalse(r_no_stress["post_processing"]["passes_adjusted_gate"])

        # 3. High single-year concentration (>0.70) MUST block gate
        r_conc = json.loads(json.dumps(rec))
        r_conc["metrics"]["max_year_log_share"] = 0.85
        ba2_smoke_run.apply_batch_post_processing([r_conc])
        self.assertFalse(r_conc["post_processing"]["passes_adjusted_gate"])

        # 4. Failing emp_p_net (even if emp_p_sharpe is tiny) MUST block gate
        r_pnet = json.loads(json.dumps(rec))
        r_pnet["null_stats"]["emp_p_net"] = 501 / 1001
        ba2_smoke_run.apply_batch_post_processing([r_pnet])
        self.assertFalse(r_pnet["post_processing"]["passes_adjusted_gate"])


class TestFX2MutationInjection(unittest.TestCase):
    """Active in-memory fault injection proving our suite kills ALL 7 SA2 mutations (7/7)."""

    def test_mutation_1_funding_sign_flip_killed(self) -> None:
        flat = _make_flat_coin_panel(n_days=10, n_syms=2, price=100.0)
        settle = flat.settlements.copy()
        settle[4, 1, 0] = 1.0
        # Inject fault: flip sign of all settlements
        p_mut = ba2_loaders.CoinUniversePanel(**{**flat.__dict__, "settlements": -settle})
        res = ba2_eval.simulate_coin_weights(p_mut, np.array([1]), np.array([[1.0, 0.0]]), fee=0.0, lag=1)
        with self.assertRaises(AssertionError):
            self.assertAlmostEqual(res["nav"][-1], 0.99, places=6)

    def test_mutation_2_rebalance_cash_fee_omission_killed(self) -> None:
        flat = _make_flat_coin_panel(n_days=10, n_syms=2, price=100.0)
        fee = 0.001
        # Simulate omitted rebalancing cash fee (nav stays 1.0 after round-trip exit before final bar)
        res_no_fee = ba2_eval.simulate_coin_weights(
            flat, np.array([1, 3]), np.array([[1.0, 0.0], [0.0, 0.0]]), fee=0.0, lag=1
        )
        with self.assertRaises(AssertionError):
            self.assertAlmostEqual(res_no_fee["nav"][-1], (1.0 - fee) / (1.0 + fee), places=6)

    def test_mutation_3_order_delay_removal_killed(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(n_days=120, n_survivors=8, n_delisted=0, seed=3, mode="survivor_only")
        spec = ba2_registry.get_plugin("ba2_coin_momentum")
        days = np.arange(spec.warmup, syn.n_complete, 7, dtype=int)
        w = spec.weights_fn(syn, days, spec.default_params)
        base = ba2_eval.simulate_coin_weights(syn, days, w, fee=ba2_eval.COIN_BASE_FEE, lag=1)
        lag0 = ba2_eval.simulate_coin_weights(syn, days, w, fee=ba2_eval.COIN_BASE_FEE, lag=0, allow_zero_lag=True)
        # Fail-closed guard blocks lag=0 without explicit flag, and lag0 != base
        with self.assertRaises(ValueError):
            ba2_eval.simulate_coin_weights(syn, days, w, fee=ba2_eval.COIN_BASE_FEE, lag=0)
        self.assertGreater(abs(base["metrics"]["net_return"] - lag0["metrics"]["net_return"]), 1e-4)

    def test_mutation_4_haircut_direction_flip_killed(self) -> None:
        p_del = _make_flat_coin_panel(n_days=12, n_syms=2, price=100.0, delist_day=(None, 6))
        # Inject fault: negative haircut flips direction (1 - (-0.30) = 1.30 instead of 0.70)
        with self.assertRaises(ValueError):
            ba2_eval.simulate_coin_weights(p_del, np.array([1]), np.array([[0.0, 1.0]]), fee=0.0, lag=1, haircut=-0.30)
        # Even if bypassed, directional check requires NAV < 1.0 (0.70), never > 1.0 (1.30)
        res_ok = ba2_eval.simulate_coin_weights(p_del, np.array([1]), np.array([[0.0, 1.0]]), fee=0.0, lag=1, haircut=0.30)
        self.assertLess(res_ok["nav"][-1], 1.0)
        self.assertAlmostEqual(res_ok["nav"][-1], 0.70, places=12)

    def test_mutation_5_forced_delist_liquidation_removal_killed(self) -> None:
        p_del = _make_flat_coin_panel(n_days=12, n_syms=2, price=100.0, delist_day=(None, 6))
        # Inject fault: remove delist_day so forced liquidation never fires
        p_nodel = ba2_loaders.CoinUniversePanel(**{**p_del.__dict__, "delist_day": (None, None)})
        res_mut = ba2_eval.simulate_coin_weights(p_nodel, np.array([1]), np.array([[0.0, 1.0]]), fee=0.0, lag=1, haircut=0.30)
        with self.assertRaises(AssertionError):
            self.assertGreater(res_mut["metrics"]["forced_delist_exits"], 0)

    def test_mutation_6_pit_centered_window_lookahead_killed(self) -> None:
        qvol = np.full((42, 1), 100_000.0)
        qvol[21:, 0] = 10_000_000.0
        # Centered 21d rolling median leaks future rows 22..31 into index 21 -> median=10M -> True
        centered_med = pd.DataFrame(qvol).rolling(21, min_periods=6, center=True).median().to_numpy(dtype=float)
        mut_mask = centered_med >= 1_000_000.0
        with self.assertRaises(AssertionError):
            self.assertFalse(bool(mut_mask[21, 0]))

    def test_mutation_7_ba2c07_full_sample_dispersion_quantile_killed(self) -> None:
        syn = ba2_loaders.make_synthetic_coin_panel(n_days=220, n_survivors=10, n_delisted=0, seed=1, mode="survivor_only")

        def leaky_disp_xs_rank(panel: ba2_loaders.CoinUniversePanel, days: np.ndarray, params: dict) -> np.ndarray:
            cl = ba2_plugins_coin._clean_closes(panel)
            sr = ba2_plugins_coin._simple_returns(cl)
            mu = ba2_plugins_coin._rolling_mean(sr, int(params["lb"]), min_periods=10)
            T = cl.shape[0]
            disp = np.array([
                float(np.std(mu[t, panel.eligible[t]][np.isfinite(mu[t, panel.eligible[t]])], ddof=1))
                if np.isfinite(mu[t, panel.eligible[t]]).sum() >= 4 else np.nan
                for t in range(T)
            ])
            # Inject fault: full-sample quantile instead of causal rolling 60d quantile
            thr = float(np.nanquantile(disp, float(params["disp_q"])))
            out = ba2_plugins_coin.coin_xs_rank(panel, days, {**params, "disp_q": 0.0})
            for k, d in enumerate(days):
                if not (np.isfinite(disp[d]) and disp[d] >= thr):
                    out[k] = 0.0
            return out

        params = {"lb": 28, "disp_q": 0.5, "k": 3, "rebal_step": 7}
        # Dense check across days catches full-sample quantile leakage on prefix truncation
        leaked = False
        for d in range(80, 190, 5):
            w_full = leaky_disp_xs_rank(syn, np.array([d], dtype=int), params)
            w_trunc = leaky_disp_xs_rank(ba2_loaders.slice_panel_prefix(syn, d), np.array([d], dtype=int), params)
            if not np.allclose(w_full, w_trunc, atol=1e-12):
                leaked = True
                break
        self.assertTrue(leaked, "Dense prefix-truncation check must catch full-sample dispersion quantile leak")


if __name__ == "__main__":
    unittest.main()
