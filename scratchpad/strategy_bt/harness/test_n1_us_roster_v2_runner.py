"""Lane N1 7-test suite for us_roster_v2_runner.py (parity, approval gate, manifest SHA, causality, synthetic holdout)."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import us_roster_v2_runner as R  # noqa: E402
import lane_t_us_etf as L  # noqa: E402

EXPECTED_TD = Path("/home/noroot/CODE/Coin_Trade/trading_data")
ALL_7_SLUGS = ("LOWDUR_315", "B01X_18", "B25X_15", "M123_06", "M231_13", "COMBO_4CL_EW", "COMBO_5CL_EW")


def _make_synthetic_bundle_frames(end_date: str, seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Build purely synthetic XNYS 11-ETF, FRED H.15 TIPS, and weekly COT frames (zero real holdout touched)."""
    start_ts = R.TRAIN_START
    end_ts = pd.Timestamp(end_date)
    sessions = xcals.get_calendar("XNYS", start=start_ts, end=end_ts).sessions_in_range(start_ts, end_ts)
    rng = np.random.default_rng(seed)
    n = len(sessions)

    # 1. Synthetic ETF panel
    etf_rows = []
    for sym in R.SYMBOLS:
        mu = 0.0003 if sym in ("SPY", "QQQ", "DIA", "IWM", "MDY") else 0.00015
        vol = 0.011 if sym in ("SPY", "QQQ", "EEM", "IWM") else 0.006
        rets = rng.normal(mu, vol, size=n)
        close = 100.0 * np.exp(np.cumsum(rets))
        open_p = close * np.exp(rng.normal(0.0, 0.002, size=n))
        adj_c = close * (1.0 + 0.00005 * np.arange(n))
        etf_rows.append(pd.DataFrame({
            "date": sessions, "ticker": sym, "open": open_p, "close": close, "adj_close": adj_c,
        }))
    etf_df = pd.concat(etf_rows, ignore_index=True)
    etf_df["date"] = pd.to_datetime(etf_df["date"]).astype("datetime64[ns]")

    # 2. Synthetic FRED H.15 TIPS (DFII10, T10YIE) starting 2003-01-02
    fr_dates = pd.bdate_range("2003-01-02", end_ts)
    fr_rows = []
    for s_name, base_v in (("DFII10", 1.5), ("T10YIE", 2.1)):
        vals = base_v + np.cumsum(rng.normal(0.0, 0.03, size=len(fr_dates)))
        fr_rows.append(pd.DataFrame({"series": s_name, "date": fr_dates, "value": vals}))
    fred_df = pd.concat(fr_rows, ignore_index=True)
    fred_df["date"] = pd.to_datetime(fred_df["date"]).astype("datetime64[ns]")

    # 3. Synthetic weekly Legacy COT (DX, ZN, ZB) Tuesdays starting 2001-01-02
    cot_dates = pd.date_range("2001-01-02", end_ts, freq="W-TUE")
    cot_rows = []
    for alias in R.COT_REQUIRED_CONTRACTS:
        spec = np.clip(np.cumsum(rng.normal(0.0, 0.04, size=len(cot_dates))), -0.6, 0.6)
        oi = rng.uniform(50_000.0, 500_000.0, size=len(cot_dates))
        cot_rows.append(pd.DataFrame({
            "contract": alias, "as_of_date": cot_dates, "oi": oi, "spec_net": spec,
        }))
    cot_df = pd.concat(cot_rows, ignore_index=True)
    cot_df["as_of_date"] = pd.to_datetime(cot_df["as_of_date"]).astype("datetime64[ns]")
    return etf_df, fred_df, cot_df


def _write_manifest_bundle(
    bundle_dir: Path,
    etf_df: pd.DataFrame,
    fred_df: pd.DataFrame,
    cot_df: pd.DataFrame,
) -> str:
    bundle_dir.mkdir(parents=True, exist_ok=True)
    items = [
        ("raw/us_holdout_etf.parquet", etf_df),
        ("raw/fred_h15_tips.parquet", fred_df),
        ("raw/cot_legacy_dx_zn_zb.parquet", cot_df),
    ]
    lines = ["key,size_bytes,sha256"]
    for key, df in items:
        rel = key[4:]
        fpath = bundle_dir / rel
        pq.write_table(pa.Table.from_pandas(df, preserve_index=False), fpath, compression="zstd")
        raw = fpath.read_bytes()
        lines.append(f"{key},{len(raw)},{sha256(raw).hexdigest()}")
    mpath = bundle_dir / "MANIFEST.csv"
    mpath.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sha256(mpath.read_bytes()).hexdigest()


class TestN1UsRosterV2Runner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if os.environ.get("TRADING_DATA_DIR") != str(EXPECTED_TD):
            raise RuntimeError(f"TRADING_DATA_DIR must be {EXPECTED_TD}")
        cls.td = EXPECTED_TD
        cls.train_res = R.run_train_mode()

    def test_1_train_exact_parity_with_harness_jsons_and_navs(self) -> None:
        """All 7 v2 roster items match source JSONs and hx_nav CSVs to < 1e-10."""
        self.assertEqual(self.train_res["cells_counted_in_denominator"], 0)
        self.assertEqual(self.train_res["scope"], "TRAIN_ONLY_NOT_G")
        self.assertEqual(self.train_res["train_cutoff"], "2018-10-26")

        single_checks = [
            ("LOWDUR_315", "hx_us_h3_r3_20261206.json", "H3-LOWDUR-CADENCE", "H3J-14"),
            ("B01X_18", "hx_us_h1_r2_20261206.json", "US-VOL-RATIO-REGIME-X", "B01X-18"),
            ("B25X_15", "hx_us_h1_r3_20261206.json", "US-PURE-CORR-REGIME-X", "B25X-15"),
            ("M123_06", "m1_us_macro_r2_20261206.json", "M1-REALYIELD-BE-SPYONLY", "M123-06"),
            ("M231_13", "m2_cot_r3_20261206.json", "M2-USDBOND-OUTER", "M231-13"),
        ]
        for slug, fname, fam, cid in single_checks:
            d = json.loads((self.td / fname).read_text())
            ref = [c for c in d["families"][fam]["cells"] if c["id"] == cid][0]
            got = self.train_res["roster"][slug]["paths"]
            for sc in ("base", "cost_2x", "delay_1bar"):
                self.assertAlmostEqual(got[sc]["net_return"], ref["paths"][sc]["net_return"], delta=1e-10)
                self.assertAlmostEqual(got[sc]["max_drawdown"], ref["paths"][sc]["max_drawdown"], delta=1e-10)
                self.assertAlmostEqual(
                    got[sc]["annualized_turnover"], ref["paths"][sc]["annualized_turnover"], delta=1e-10,
                )

        # Verify both combinations against N1 analysis JSON
        n1_json = json.loads((self.td / "n1_us_roster_v2_analysis_20261206.json").read_text())
        for slug, cid in (("COMBO_4CL_EW", "N1C-05"), ("COMBO_5CL_EW", "N1C-11")):
            ref_c = n1_json["combos"][cid]
            got_c = self.train_res["roster"][slug]
            for sc in ("base", "cost_2x", "delay_1bar"):
                self.assertAlmostEqual(
                    got_c["eras"][sc]["full_common"]["net_return"],
                    ref_c["windows"][sc]["full_common"]["net_return"], delta=1e-10,
                )
                self.assertAlmostEqual(
                    got_c["eras"][sc]["era2_2012_2018"]["sharpe"],
                    ref_c["windows"][sc]["era2_2012_2018"]["sharpe"], delta=1e-10,
                )
                self.assertAlmostEqual(got_c["paths"][sc]["annualized_turnover"], ref_c["turnovers"][sc], delta=1e-10)

        # Verify daily NAV CSV parity and simulate_fast == L.simulate (< 1e-12)
        adj_o, adj_c, fred_wide, cot_tables, _, _ = R.load_train_inputs()
        op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)
        schedules, _ = R.build_roster_v2_schedules(adj_c, fred_wide, cot_tables, mode="train")
        nav_refs = [
            ("LOWDUR_315", "hx_nav/us_h3_lowdur.csv", "nav"),
            ("B01X_18", "hx_nav/us_b01x_volratio.csv", "nav"),
            ("B25X_15", "hx_nav/us_b25x_purecorr.csv", "nav"),
            ("M123_06", "hx_nav/us_m1_m123_06_rybe_spy.csv", "nav"),
            ("M231_13", "hx_nav/us_m2_usdbond_spy.csv", "nav"),
            ("COMBO_4CL_EW", "hx_nav/us_n1_c4_h8_plus_m2_ew.csv", "nav_base"),
            ("COMBO_5CL_EW", "hx_nav/us_n1_c5_all5_ew.csv", "nav_base"),
        ]
        for slug, rel_csv, col in nav_refs:
            days, tgts = schedules[slug]
            nav_l, first_l, _, turn_l = L.simulate(op, cl, days, tgts, R.BASE_FEE, R.BASE_LAG)
            nav_f, first_f, turn_f = R.simulate_fast(op, cl, days, tgts, R.BASE_FEE, R.BASE_LAG)
            self.assertEqual(first_l, first_f)
            self.assertAlmostEqual(turn_l, turn_f, delta=1e-12)
            self.assertLess(float(np.max(np.abs(nav_l - nav_f))), 1e-12)

            ref_df = pd.read_csv(self.td / rel_csv)
            got_slice = nav_l[int(days[0]):]
            self.assertEqual(len(ref_df), len(got_slice))
            self.assertLess(float(np.max(np.abs(got_slice - ref_df[col].to_numpy(dtype=float)))), 1e-10)

    def test_2_holdout_rejected_without_approval_token_before_io(self) -> None:
        """Holdout mode MUST refuse execution when trading_data/approvals/US_HOLDOUT_V2_OK is missing."""
        real_token = self.td / R.APPROVAL_TOKEN_REL
        self.assertFalse(real_token.exists(), "Real US_HOLDOUT_V2_OK must NOT exist during N1 development")

        bogus_root = self.td / "tmp/nonexistent_holdout_root_n1"
        with self.assertRaises(R.HoldoutApprovalError) as ctx:
            R.run_holdout_mode(data_root=bogus_root)
        self.assertIn("approval token missing", str(ctx.exception).lower())

        out_path = self.td / "tmp/test_n1_should_not_exist.json"
        if out_path.exists():
            out_path.unlink()
        proc = subprocess.run(
            [
                sys.executable, "-B", str(HERE / "us_roster_v2_runner.py"),
                "--mode", "holdout", "--data-root", str(bogus_root), "--out", str(out_path),
            ],
            env={**os.environ, "TRADING_DATA_DIR": str(self.td)},
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("approval token missing", proc.stderr.lower())
        self.assertFalse(out_path.exists())

    def test_3_token_edge_cases_manifest_sha_and_seal_boundary(self) -> None:
        """Reject bad/symlink/draft tokens, tampered manifest files, post-2026-05-31 seals, and bad paths."""
        tmp_base = Path(tempfile.mkdtemp(prefix="n1_test_", dir=self.td / "tmp"))
        try:
            frozen_prereg = tmp_base / "PREREG_V2_SYNTH.md"
            frozen_prereg.write_text("# FROZEN V2 SYNTHETIC\nstatus: FROZEN\n", encoding="utf-8")
            p_sha = sha256(frozen_prereg.read_bytes()).hexdigest()

            # Empty token
            t_empty = tmp_base / "tok_empty"
            t_empty.write_text("", encoding="utf-8")
            with self.assertRaises(R.HoldoutApprovalError):
                R.verify_holdout_approval_token(token_path=t_empty, prereg_path=frozen_prereg)

            # Wrong key (v1 token cannot unlock v2)
            t_v1 = tmp_base / "tok_v1"
            t_v1.write_text(f"APPROVED_US_HOLDOUT=1\nPREREG_SHA256={p_sha}\n", encoding="utf-8")
            with self.assertRaises(R.HoldoutApprovalError):
                R.verify_holdout_approval_token(token_path=t_v1, prereg_path=frozen_prereg)

            # Symlink token
            t_real = tmp_base / "tok_real"
            t_real.write_text(f"APPROVED_US_HOLDOUT_V2=1\nPREREG_SHA256={p_sha}\n", encoding="utf-8")
            t_link = tmp_base / "tok_link"
            t_link.symlink_to(t_real)
            with self.assertRaises(R.HoldoutApprovalError):
                R.verify_holdout_approval_token(token_path=t_link, prereg_path=frozen_prereg)

            # Unfrozen DRAFT_UNFROZEN marker
            draft_prereg = tmp_base / "PREREG_DRAFT.md"
            draft_prereg.write_text("# DRAFT_UNFROZEN\n", encoding="utf-8")
            d_sha = sha256(draft_prereg.read_bytes()).hexdigest()
            t_draft = tmp_base / "tok_draft"
            t_draft.write_text(f"APPROVED_US_HOLDOUT_V2=1\nPREREG_SHA256={d_sha}\n", encoding="utf-8")
            with self.assertRaises(R.HoldoutApprovalError):
                R.verify_holdout_approval_token(token_path=t_draft, prereg_path=draft_prereg)

            # Tampered COT parquet fails manifest SHA check
            etf_s, fr_s, cot_s = _make_synthetic_bundle_frames("2019-06-28", seed=7)
            b_tamper = tmp_base / "bundle_tamper"
            _write_manifest_bundle(b_tamper, etf_s, fr_s, cot_s)
            cot_file = b_tamper / "cot_legacy_dx_zn_zb.parquet"
            raw_b = bytearray(cot_file.read_bytes())
            raw_b[-1] ^= 0xFF
            cot_file.write_bytes(bytes(raw_b))
            with self.assertRaises(R.ManifestValidationError):
                R.load_holdout_inputs(b_tamper)

            # Sealed post-2026-05-31 date in FRED parquet rejected
            fr_sealed = pd.concat([
                fr_s,
                pd.DataFrame([{"series": "DFII10", "date": pd.Timestamp("2026-06-02"), "value": 2.0}]),
            ], ignore_index=True)
            b_sealed = tmp_base / "bundle_sealed"
            _write_manifest_bundle(b_sealed, etf_s, fr_sealed, cot_s)
            with self.assertRaises(R.ManifestValidationError) as ctx_s:
                R.load_holdout_inputs(b_sealed)
            self.assertIn("sealed", str(ctx_s.exception).lower())

            # Path outside TRADING_DATA_DIR rejected
            with self.assertRaises((ValueError, RuntimeError)):
                R._safe_data_path(Path("/tmp/outside_n1_forbidden.json"))
        finally:
            shutil.rmtree(tmp_base, ignore_errors=True)

    def test_4_strict_causality_all_seven_roster_items_etf_fred_cot(self) -> None:
        """Perturbing future ETF (>d), FRED (>=d-1 for lag=2), and COT (release_date > dates[d]) leaves <=d identical."""
        _, adj_c, fred_wide, cot_tables, _, _ = R.load_train_inputs()
        dates = adj_c.index
        sched_orig, _ = R.build_roster_v2_schedules(adj_c, fred_wide, cot_tables, mode="train")
        rng = np.random.default_rng(20261206)

        for cut_idx in (600, 1500, 2600):
            # 1. Perturb ETF strictly after cut_idx
            adj_pert = adj_c.copy()
            shock = rng.uniform(0.5, 2.0, size=(len(adj_c) - cut_idx - 1, len(R.SYMBOLS)))
            adj_pert.iloc[cut_idx + 1:] = adj_pert.iloc[cut_idx + 1:].to_numpy(dtype=float) * shock

            # 2. Perturb FRED H.15 on or after dates[cut_idx - 1] (tests strict PIT lag = 2!)
            fred_pert = fred_wide.copy()
            fr_mask = fred_pert.index >= dates[cut_idx - 1]
            fred_pert.loc[fr_mask] = fred_pert.loc[fr_mask] + rng.uniform(-5.0, 5.0, size=fred_pert.loc[fr_mask].shape)

            # 3. Perturb COT rows with release_date > dates[cut_idx] (unreleased as of cut_idx)
            cot_pert: dict[str, pd.DataFrame] = {}
            for k, df in cot_tables.items():
                d2 = df.copy()
                c_mask = d2["release_date"] > dates[cut_idx]
                d2.loc[c_mask, "spec_net"] = rng.uniform(-0.9, 0.9, size=int(c_mask.sum()))
                cot_pert[k] = d2

            sched_pert, _ = R.build_roster_v2_schedules(adj_pert, fred_pert, cot_pert, mode="train")
            for slug in ALL_7_SLUGS:
                d_o, t_o = sched_orig[slug]
                d_p, t_p = sched_pert[slug]
                np.testing.assert_array_equal(d_o, d_p)
                mask = d_o <= cut_idx
                np.testing.assert_allclose(t_o[mask], t_p[mask], rtol=0.0, atol=1e-15)

    def test_5_synthetic_holdout_end_to_end_and_gate_logic(self) -> None:
        """End-to-end holdout pipeline on synthetic 2004-2023 ETF+FRED+COT with isolated temp token."""
        tmp_base = Path(tempfile.mkdtemp(prefix="n1_synth_ho_", dir=self.td / "tmp"))
        try:
            etf_df, fred_df, cot_df = _make_synthetic_bundle_frames("2023-12-29", seed=2026)
            bundle = tmp_base / "bundle"
            m_sha = _write_manifest_bundle(bundle, etf_df, fred_df, cot_df)

            frozen_prereg = tmp_base / "PREREG_V2_FROZEN.md"
            frozen_prereg.write_text("# FROZEN V2 SYNTHETIC TEST\n", encoding="utf-8")
            p_sha = sha256(frozen_prereg.read_bytes()).hexdigest()

            tok = tmp_base / "US_HOLDOUT_V2_OK"
            tok.write_text(
                f"APPROVED_US_HOLDOUT_V2=1\nPREREG_SHA256={p_sha}\nMANIFEST_SHA256={m_sha}\nAPPROVED_BY=unit_test\n",
                encoding="utf-8",
            )

            res = R.run_holdout_mode(
                data_root=bundle, token_path=tok, prereg_path=frozen_prereg, n_null=30, null_seed=99,
            )
            self.assertEqual(res["mode"], "holdout")
            self.assertEqual(res["cells_counted_in_denominator"], 7)
            self.assertEqual(res["provenance"]["manifest_sha256"], m_sha)
            self.assertGreaterEqual(res["holdout_window"]["start_date"], "2018-10-27")
            self.assertEqual(res["holdout_window"]["end_date"], "2023-12-29")
            for slug in ALL_7_SLUGS:
                self.assertIn(slug, res["roster"])
                self.assertIn(slug, res["verdicts"])
                self.assertEqual(res["verdicts"][slug]["holm_m"], 7)
                self.assertEqual(len(res["verdicts"][slug]["checks"]), 8)
                self.assertIn(
                    res["verdicts"][slug]["verdict"],
                    ("HOLDOUT_PASS_FORWARD_CANDIDATE", "REJECT_FINAL_NO_RETUNE"),
                )
            for cmb in ("COMBO_4CL_EW", "COMBO_5CL_EW"):
                self.assertIn("non_netted_check", res["roster"][cmb])

            # Verify Holm-Bonferroni monotonicity for M=7
            hp = R.holm_bonferroni({f"s{i}": p for i, p in enumerate((0.005, 0.01, 0.02, 0.03, 0.04, 0.05, 0.20))})
            self.assertAlmostEqual(hp["s0"], 0.035, places=12)
            self.assertAlmostEqual(hp["s1"], 0.06, places=12)
            self.assertAlmostEqual(hp["s6"], 0.20, places=12)
        finally:
            shutil.rmtree(tmp_base, ignore_errors=True)

    def test_6_era_split_diagnostic_present_and_consistent(self) -> None:
        """TRAIN era-split diagnostic (2006-2011 vs 2012-2018) chains exactly across all 7 items."""
        for slug in ALL_7_SLUGS:
            item = self.train_res["roster"][slug]
            e1 = item["eras"]["base"]["era1_2006_2011_common"]
            e2 = item["eras"]["base"]["era2_2012_2018"]
            ef = item["eras"]["base"]["full_common"]
            self.assertIsNotNone(e1)
            self.assertIsNotNone(e2)
            chained = (1.0 + e1["net_return"]) * (1.0 + e2["net_return"]) - 1.0
            self.assertAlmostEqual(chained, ef["net_return"], delta=1e-12)
        c_full = self.train_res["era_correlations"]["full_common"]["matrix"]
        for a in R.SLEEVE_ORDER_5:
            for b in R.SLEEVE_ORDER_5:
                self.assertAlmostEqual(c_full[a][b], c_full[b][a], places=4)
                if a != b:
                    self.assertLess(c_full[a][b], 0.70)

    def test_7_gate_falsifiability_every_single_gate(self) -> None:
        """All 8 holdout gates must pass for HOLDOUT_PASS; failing ANY single gate forces REJECT."""
        def _passing_item() -> dict:
            return {
                "holdout_metrics": {
                    "base": {"net_return": 0.90, "mdd": 0.14, "spy_mdd": 0.34, "b6040_mdd": 0.21,
                             "sharpe": 1.10, "spy_sharpe": 0.75, "b6040_sharpe": 0.65},
                    "cost_2x": {"net_return": 0.75, "mdd": 0.15, "spy_mdd": 0.34, "b6040_mdd": 0.21,
                                "sharpe": 0.95, "spy_sharpe": 0.75, "b6040_sharpe": 0.65},
                    "delay_1bar": {"net_return": 0.80, "mdd": 0.15, "spy_mdd": 0.34, "b6040_mdd": 0.21,
                                   "sharpe": 1.00, "spy_sharpe": 0.75, "b6040_sharpe": 0.65},
                },
                "annual_base": {
                    "annual_vs_spy": {2020: 0.02, 2022: 0.08},
                    "annual_vs_60_40": {2020: 0.04, 2022: 0.05},
                    "max_annual_positive_gain_share": 0.32,
                },
                "annual_cost_2x": {"annual_vs_spy": {2020: 0.01, 2022: 0.06}},
                "covid_2020_base": {"mdd": 0.12, "spy_mdd": 0.34},
                "ex_best_year_base": {"net_return": 0.55, "sharpe": 0.95, "b6040_sharpe": 0.70,
                                      "mdd": 0.12, "spy_mdd": 0.34},
            }

        v_ok = R.evaluate_holdout_gates_v2({"X": _passing_item()}, {"X": 0.02})["X"]
        self.assertTrue(v_ok["pass_all"])
        self.assertEqual(v_ok["verdict"], "HOLDOUT_PASS_FORWARD_CANDIDATE")

        mutations = [
            ("positive_base_and_stress", lambda d: d["holdout_metrics"]["cost_2x"].update({"net_return": -0.01}), 0.02),
            ("mdd_vs_spy", lambda d: d["holdout_metrics"]["base"].update({"mdd": 0.28}), 0.02),
            ("mdd_vs_60_40", lambda d: d["holdout_metrics"]["base"].update({"mdd": 0.22}), 0.02),
            ("sharpe_vs_spy_and_60_40", lambda d: d["holdout_metrics"]["base"].update({"sharpe": 0.70}), 0.02),
            ("bear_2022_relative", lambda d: d["annual_base"]["annual_vs_60_40"].update({2022: -0.01}), 0.02),
            ("covid_2020_defense", lambda d: d["covid_2020_base"].update({"mdd": 0.30}), 0.02),
            ("no_single_event_dependency", lambda d: d["annual_base"].update({"max_annual_positive_gain_share": 0.55}), 0.02),
            ("circular_shift_null_holm", lambda d: None, 0.051),
        ]
        for gate_name, mutate, p_holm in mutations:
            item = _passing_item()
            mutate(item)
            v = R.evaluate_holdout_gates_v2({"X": item}, {"X": p_holm})["X"]
            self.assertFalse(v["checks"][gate_name], f"expected gate {gate_name} to fail")
            self.assertFalse(v["pass_all"])
            self.assertEqual(v["verdict"], "REJECT_FINAL_NO_RETUNE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
