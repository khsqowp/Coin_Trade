"""BA2 automated causality tests for ALL 12 plugins (8 coin + 4 US ETF).

Verifies for every registered plugin:
  1. Future perturbation + shift invariance: corrupting & shifting rows > d must NOT change day d weights.
  2. Prefix truncation exact recomputation: slicing panel strictly to [0..d] must yield bit-close (1e-12)
     identical day d weights vs full panel.
  3. Negative control: a deliberately lookahead-leaky plugin MUST be detected and rejected.
  4. Weight bounds, finiteness, PIT eligibility enforcement, and declarative axes completeness.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from ba2_loaders import (
    CoinUniversePanel,
    UsEtfUniversePanel,
    compute_pit_liquidity_mask,
    load_coin_universe,
    load_us_etf_universe,
    slice_coin_panel_prefix,
    slice_us_panel_prefix,
)
from ba2_registry import list_plugins


def _perturb_and_shift_coin_after(panel: CoinUniversePanel, d: int, seed: int = 101) -> CoinUniversePanel:
    """Apply both random multiplicative perturbation and circular shift strictly after day d."""
    rng = np.random.default_rng(seed)
    alt = panel.copy()
    T, N = alt.highs.shape
    m = T - (d + 1)
    if m <= 0:
        return alt

    # Roll future rows by a non-zero shift AND multiply by random noise
    shift = max(1, m // 3)
    for arr in (alt.highs, alt.lows, alt.volume, alt.qvol_eff, alt.funding, alt.spot_closes):
        arr[d + 1 :] = np.roll(arr[d + 1 :], shift, axis=0)
    for arr in (alt.opens, alt.closes, alt.mark_opens, alt.mark_closes):
        arr[d + 1 : T] = np.roll(arr[d + 1 : T], shift, axis=0)
    alt.tradable[d + 1 : T] = np.roll(alt.tradable[d + 1 : T], shift, axis=0)

    mult = rng.uniform(0.4, 2.3, size=(m, N))
    for arr in (alt.highs, alt.lows, alt.spot_closes):
        mask = np.isfinite(arr[d + 1 :])
        arr[d + 1 :][mask] *= mult[mask]
    for arr in (alt.opens, alt.closes, alt.mark_opens, alt.mark_closes):
        sub = arr[d + 1 : T]
        mask = np.isfinite(sub)
        sub[mask] *= mult[mask]
    for arr in (alt.volume, alt.qvol_eff):
        mask = np.isfinite(arr[d + 1 :])
        arr[d + 1 :][mask] *= rng.uniform(0.1, 8.0, size=int(mask.sum()))
    alt.funding[d + 1 :] += rng.normal(0.0, 0.005, size=(m, N))

    # Recompute PIT eligible mask on perturbed data (must still stay identical on <= d)
    new_elig = compute_pit_liquidity_mask(
        alt.qvol_eff,
        alt.closes[:-1],
        alt.tradable[:-1],
        min_qvol_usd=alt.min_qvol_usd,
        window=int(alt.provenance.get("liq_window", 21)),
        min_obs_7d=int(alt.provenance.get("min_obs_7d", 6)),
        delist_day=alt.delist_day,
    )
    return CoinUniversePanel(
        mode=alt.mode,
        symbols=alt.symbols,
        index_ms=alt.index_ms,
        dates=alt.dates,
        opens=alt.opens,
        highs=alt.highs,
        lows=alt.lows,
        closes=alt.closes,
        volume=alt.volume,
        qvol_eff=alt.qvol_eff,
        settlements=alt.settlements,
        funding=alt.funding,
        tradable=alt.tradable,
        mark_opens=alt.mark_opens,
        mark_closes=alt.mark_closes,
        delist_day=alt.delist_day,
        is_delisted_symbol=alt.is_delisted_symbol,
        spot_closes=alt.spot_closes,
        eligible=new_elig,
        btc_idx=alt.btc_idx,
        min_qvol_usd=alt.min_qvol_usd,
        provenance=dict(alt.provenance),
    )


def _perturb_and_shift_us_after(panel: UsEtfUniversePanel, d: int, seed: int = 202) -> UsEtfUniversePanel:
    """Perturb & shift all US ETF price rows strictly after session d."""
    rng = np.random.default_rng(seed)
    alt = panel.copy()
    T, N = alt.adj_closes.shape
    m = T - (d + 1)
    if m <= 0:
        return alt
    shift = max(1, m // 3)
    mult = rng.uniform(0.4, 2.4, size=(m, N))
    for df in (alt.adj_closes, alt.adj_opens, alt.raw_closes, alt.raw_opens):
        vals = df.to_numpy(dtype=float, copy=True)
        vals[d + 1 :] = np.roll(vals[d + 1 :], shift, axis=0) * mult
        df.iloc[:, :] = vals
    return alt


class TestBA2Causality(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.coin_panel = load_coin_universe("with_delisted", min_qvol_usd=1_000_000.0)
        cls.us_panel = load_us_etf_universe("survivor_only")

    def test_plugin_counts_and_declarative_axes(self) -> None:
        coin_plugins = list_plugins("coin")
        us_plugins = list_plugins("us_etf")
        self.assertGreaterEqual(len(coin_plugins), 8)
        self.assertGreaterEqual(len(us_plugins), 4)
        for p in (*coin_plugins, *us_plugins):
            self.assertTrue(p.axes, f"{p.name} missing declarative axes")
            self.assertGreater(p.param_grid_size(), 1, f"{p.name} axes must expand >1 cell")
            for k, vals in p.axes.items():
                self.assertIn(k, p.default_params, f"{p.name} default_params missing axis {k}")
                self.assertIn(p.default_params[k], vals, f"{p.name} default {k} not in axis")

    def test_coin_plugins_causality_shift_and_truncation(self) -> None:
        panel = self.coin_panel
        T = panel.n_complete
        check_days = np.array([150, 420, 750, T - 5], dtype=int)

        for spec in list_plugins("coin"):
            params = spec.default_params
            # Test default_params PLUS every distinct categorical branch value on each axis
            param_variants: list[dict] = [dict(params)]
            for ax_k, ax_vals in spec.axes.items():
                for v in ax_vals:
                    if isinstance(v, (str, bool)) and v != params[ax_k]:
                        variant = dict(params)
                        variant[ax_k] = v
                        param_variants.append(variant)

            for pv in param_variants:
                step = spec.step_fn(pv)
                all_days = np.arange(spec.warmup, T, step, dtype=int)
                w_all = spec.weights_fn(panel, all_days, pv)
                self.assertEqual(w_all.shape, (len(all_days), panel.n_symbols), (spec.name, pv))
                self.assertTrue(np.isfinite(w_all).all(), f"{spec.name} non-finite weights {pv}")
                self.assertTrue((np.abs(w_all).sum(axis=1) <= 1.0 + 1e-9).all(), f"{spec.name} gross > 1")
                if spec.long_only:
                    self.assertTrue((w_all >= -1e-12).all(), f"{spec.name} negative weight in long_only")
                inelig_weights = w_all[~panel.eligible[all_days]]
                self.assertTrue(
                    np.allclose(inelig_weights, 0.0, atol=1e-12),
                    f"{spec.name} assigned non-zero weight to PIT-ineligible symbol",
                )

                base_chk = spec.weights_fn(panel, check_days, pv)
                for k, d in enumerate(check_days):
                    alt_panel = _perturb_and_shift_coin_after(panel, int(d), seed=300 + k)
                    alt_w = spec.weights_fn(alt_panel, np.array([int(d)], dtype=int), pv)
                    self.assertTrue(
                        np.allclose(base_chk[k], alt_w[0], atol=1e-12, rtol=1e-12),
                        f"Future-shift lookahead detected in {spec.name} ({pv}) at day {int(d)}",
                    )
                    trunc_panel = slice_coin_panel_prefix(panel, int(d))
                    trunc_w = spec.weights_fn(trunc_panel, np.array([int(d)], dtype=int), pv)
                    self.assertTrue(
                        np.allclose(base_chk[k], trunc_w[0], atol=1e-12, rtol=1e-12),
                        f"Prefix-truncation lookahead detected in {spec.name} ({pv}) at day {int(d)}",
                    )

    def test_us_plugins_causality_shift_and_truncation(self) -> None:
        panel = self.us_panel
        T = panel.n_complete
        check_days = np.array([400, 1200, 2400, T - 5], dtype=int)

        for spec in list_plugins("us_etf"):
            params = spec.default_params
            param_variants: list[dict] = [dict(params)]
            for ax_k, ax_vals in spec.axes.items():
                for v in ax_vals:
                    if isinstance(v, (str, bool)) and v != params[ax_k]:
                        variant = dict(params)
                        variant[ax_k] = v
                        param_variants.append(variant)

            for pv in param_variants:
                step = spec.step_fn(pv)
                all_days = np.arange(spec.warmup, T - 2, step, dtype=int)
                w_all = spec.weights_fn(panel, all_days, pv)
                self.assertEqual(w_all.shape, (len(all_days), panel.n_symbols), (spec.name, pv))
                self.assertTrue(np.isfinite(w_all).all(), f"{spec.name} non-finite weights {pv}")
                self.assertTrue((w_all >= -1e-12).all(), f"{spec.name} negative weight {pv}")
                self.assertTrue(np.allclose(w_all.sum(axis=1), 1.0, atol=1e-9), f"{spec.name} sum != 1")

                base_chk = spec.weights_fn(panel, check_days, pv)
                for k, d in enumerate(check_days):
                    alt_panel = _perturb_and_shift_us_after(panel, int(d), seed=500 + k)
                    alt_w = spec.weights_fn(alt_panel, np.array([int(d)], dtype=int), pv)
                    self.assertTrue(
                        np.allclose(base_chk[k], alt_w[0], atol=1e-12, rtol=1e-12),
                        f"Future-shift lookahead detected in {spec.name} ({pv}) at session {int(d)}",
                    )
                    trunc_panel = slice_us_panel_prefix(panel, int(d))
                    trunc_w = spec.weights_fn(trunc_panel, np.array([int(d)], dtype=int), pv)
                    self.assertTrue(
                        np.allclose(base_chk[k], trunc_w[0], atol=1e-12, rtol=1e-12),
                        f"Prefix-truncation lookahead detected in {spec.name} ({pv}) at session {int(d)}",
                    )

    def test_negative_control_detects_lookahead_plugin(self) -> None:
        """A deliberately leaky plugin (using future close d+1) MUST fail both causality checks."""
        panel = self.coin_panel
        d = 400

        def leaky_coin_fn(p: CoinUniversePanel, days: np.ndarray, _params: dict) -> np.ndarray:
            cl = p.closes[:-1]
            out = np.zeros((len(days), p.n_symbols), dtype=float)
            for row_i, day in enumerate(days):
                # Intentional lookahead: peak at next day's close (or full-sample mean if at edge)
                fut = cl[day + 1] if day + 1 < len(cl) else np.where(np.isfinite(cl).any(axis=0), np.nanmean(np.where(np.isfinite(cl), cl, 0.0), axis=0), np.nan)
                score = np.where(p.eligible[day] & np.isfinite(fut) & np.isfinite(cl[day]), fut / cl[day] - 1.0, np.nan)
                valid = np.flatnonzero(np.isfinite(score))
                if len(valid) >= 4:
                    order = sorted(valid.tolist(), key=lambda i: (score[i], i))
                    out[row_i, order[-2:]] = 0.25
                    out[row_i, order[:2]] = -0.25
            return out

        base = leaky_coin_fn(panel, np.array([d], dtype=int), {})
        alt = leaky_coin_fn(_perturb_and_shift_coin_after(panel, d, seed=99), np.array([d], dtype=int), {})
        trunc = leaky_coin_fn(slice_coin_panel_prefix(panel, d), np.array([d], dtype=int), {})
        self.assertFalse(np.allclose(base[0], alt[0], atol=1e-9), "Causality detector failed on future-shift leak")
        self.assertFalse(np.allclose(base[0], trunc[0], atol=1e-9), "Causality detector failed on truncation leak")


if __name__ == "__main__":
    unittest.main()
