"""Lane H8 tests for us_roster_runner.py (TRAIN parity, approval gate, manifest SHA, causality, synthetic holdout)."""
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

import us_roster_runner as R  # noqa: E402
import lane_t_us_etf as L  # noqa: E402


EXPECTED_TD = Path("/home/noroot/CODE/Coin_Trade/trading_data")


def _make_synthetic_panel(end_date: str, seed: int = 42) -> pd.DataFrame:
    """Build a purely synthetic XNYS 11-ETF panel (zero real holdout data ever touched)."""
    start_ts = R.TRAIN_START
    end_ts = pd.Timestamp(end_date)
    sessions = xcals.get_calendar("XNYS", start=start_ts, end=end_ts).sessions_in_range(start_ts, end_ts)
    rng = np.random.default_rng(seed)
    n = len(sessions)
    rows = []
    for i, sym in enumerate(R.SYMBOLS):
        mu = 0.0003 if sym in ("SPY", "QQQ", "DIA", "IWM", "MDY") else 0.00015
        vol = 0.011 if sym in ("SPY", "QQQ", "EEM", "IWM") else 0.006
        rets = rng.normal(mu, vol, size=n)
        close = 100.0 * np.exp(np.cumsum(rets))
        open_p = close * np.exp(rng.normal(0.0, 0.002, size=n))
        adj_c = close * (1.0 + 0.00005 * np.arange(n))
        df_s = pd.DataFrame({
            "date": sessions,
            "ticker": sym,
            "open": open_p,
            "close": close,
            "adj_close": adj_c,
        })
        rows.append(df_s)
    out = pd.concat(rows, ignore_index=True)
    out["date"] = pd.to_datetime(out["date"]).astype("datetime64[ns]")
    return out


def _write_manifest_bundle(bundle_dir: Path, df: pd.DataFrame, key: str = "raw/us_synth_panel.parquet") -> tuple[str, str]:
    rel = key[4:] if key.startswith("raw/") else key
    pq_path = bundle_dir / rel
    pq_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), pq_path, compression="zstd")
    raw = pq_path.read_bytes()
    pq_sha = sha256(raw).hexdigest()
    manifest_text = f"key,size_bytes,sha256\n{key},{len(raw)},{pq_sha}\n"
    mpath = bundle_dir / "MANIFEST.csv"
    mpath.write_text(manifest_text, encoding="utf-8")
    return sha256(mpath.read_bytes()).hexdigest(), pq_sha


class TestH8UsRosterRunner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if os.environ.get("TRADING_DATA_DIR") != str(EXPECTED_TD):
            raise RuntimeError(f"TRADING_DATA_DIR must be {EXPECTED_TD}")
        cls.td = EXPECTED_TD
        cls.train_res = R.run_train_mode()

    def test_1_train_exact_parity_with_harness_jsons_and_navs(self) -> None:
        """All 4 fixed roster items match saved H1/H3/H6 JSONs and H4/H6 NAV CSVs to < 1e-10."""
        self.assertEqual(self.train_res["cells_counted_in_denominator"], 0)
        self.assertEqual(self.train_res["scope"], "TRAIN_ONLY_NOT_G")
        self.assertEqual(self.train_res["train_cutoff"], "2018-10-26")

        # Compare single sleeves against H1 / H3 harness JSONs
        checks = [
            ("B01X_18", "hx_us_h1_r2_20261206.json", "US-VOL-RATIO-REGIME-X", "B01X-18"),
            ("B25X_15", "hx_us_h1_r3_20261206.json", "US-PURE-CORR-REGIME-X", "B25X-15"),
            ("LOWDUR_315", "hx_us_h3_r3_20261206.json", "H3-LOWDUR-CADENCE", "H3J-14"),
        ]
        for slug, fname, fam, cid in checks:
            d = json.loads((self.td / fname).read_text())
            ref = [c for c in d["families"][fam]["cells"] if c["id"] == cid][0]
            got = self.train_res["roster"][slug]["paths"]
            for sc in ("base", "cost_2x", "delay_1bar"):
                self.assertAlmostEqual(got[sc]["net_return"], ref["paths"][sc]["net_return"], delta=1e-10)
                self.assertAlmostEqual(got[sc]["max_drawdown"], ref["paths"][sc]["max_drawdown"], delta=1e-10)
                self.assertAlmostEqual(
                    got[sc]["annualized_turnover"], ref["paths"][sc]["annualized_turnover"], delta=1e-10,
                )
                self.assertEqual(got[sc]["first_fill"], ref["paths"][sc]["first_fill"])
                for yr in (2008, 2018):
                    self.assertAlmostEqual(
                        got[sc]["bear_relative"][yr], ref["paths"][sc]["bear_relative"][str(yr)], delta=1e-10,
                    )

        # Compare COMBO_EW against H6C-03 (3rep_lowdur_ew)
        h6 = json.loads((self.td / "hx_us_h6_combo_20261206.json").read_text())
        c3 = h6["combos"]["H6C-03"]
        got_c = self.train_res["roster"]["COMBO_EW"]
        for sc in ("base", "cost_2x", "delay_1bar"):
            self.assertAlmostEqual(
                got_c["eras"][sc]["full_common"]["net_return"],
                c3["periods"][sc]["full_combo"]["net_return"], delta=1e-10,
            )
            self.assertAlmostEqual(
                got_c["eras"][sc]["full_common"]["mdd"],
                c3["periods"][sc]["full_combo"]["mdd"], delta=1e-10,
            )
            self.assertAlmostEqual(
                got_c["eras"][sc]["full_common"]["sharpe"],
                c3["periods"][sc]["full_combo"]["sharpe"], delta=1e-10,
            )
            self.assertAlmostEqual(
                got_c["paths"][sc]["annualized_turnover"], c3["turnovers"][sc], delta=1e-10,
            )

        # Verify daily NAV parity against H4 & H6 NAV CSVs + simulate_fast == L.simulate
        adj_o, adj_c, _, _ = R.load_train_panel()
        op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)
        schedules, _ = R.build_roster_schedules(adj_c, mode="train")
        nav_refs = [
            ("B01X_18", "hx_nav/us_b01x_volratio.csv", "nav"),
            ("B25X_15", "hx_nav/us_b25x_purecorr.csv", "nav"),
            ("LOWDUR_315", "hx_nav/us_h3_lowdur.csv", "nav"),
            ("COMBO_EW", "hx_nav/us_combo_3rep_lowdur_ew.csv", "nav_base"),
        ]
        for slug, rel_csv, col in nav_refs:
            days, tgts = schedules[slug]
            nav_l, first_l, _, turn_l = L.simulate(op, cl, days, tgts, R.BASE_FEE, R.BASE_LAG)
            nav_f, first_f, turn_f = R.simulate_fast(op, cl, days, tgts, R.BASE_FEE, R.BASE_LAG)
            self.assertEqual(first_l, first_f)
            self.assertAlmostEqual(turn_l, turn_f, delta=1e-12)
            self.assertLess(float(np.max(np.abs(nav_l - nav_f))), 1e-12)

            ref_df = pd.read_csv(self.td / rel_csv)
            start_i = int(days[0])
            got_slice = nav_l[start_i:]
            self.assertEqual(len(ref_df), len(got_slice))
            max_diff = float(np.max(np.abs(got_slice - ref_df[col].to_numpy(dtype=float))))
            self.assertLess(max_diff, 1e-10, f"NAV mismatch for {slug}: {max_diff}")

    def test_2_holdout_rejected_without_approval_token_before_io(self) -> None:
        """Holdout mode MUST refuse execution when trading_data/approvals/US_HOLDOUT_OK is missing."""
        real_token = self.td / R.APPROVAL_TOKEN_REL
        self.assertFalse(real_token.exists(), "Real US_HOLDOUT_OK must NOT exist during H8 development")

        # Point to a non-existent data_root to prove approval check fires BEFORE any manifest/data I/O
        bogus_root = self.td / "tmp/nonexistent_holdout_root_h8"
        with self.assertRaises(R.HoldoutApprovalError) as ctx:
            R.run_holdout_mode(data_root=bogus_root)
        self.assertIn("approval token missing", str(ctx.exception).lower())

        # Also test CLI subprocess exit code != 0 and zero output file created
        out_path = self.td / "tmp/test_h8_should_not_exist.json"
        if out_path.exists():
            out_path.unlink()
        proc = subprocess.run(
            [
                sys.executable, "-B", str(HERE / "us_roster_runner.py"),
                "--mode", "holdout", "--data-root", str(bogus_root), "--out", str(out_path),
            ],
            env={**os.environ, "TRADING_DATA_DIR": str(self.td)},
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("approval token missing", proc.stderr.lower())
        self.assertFalse(out_path.exists())

    def test_3_token_edge_cases_manifest_sha_and_seal_boundary(self) -> None:
        """Reject symlink/malformed/draft tokens, tampered manifest SHA, post-2026-05-31 seal, and bad paths."""
        tmp_base = Path(tempfile.mkdtemp(prefix="h8_test_", dir=self.td / "tmp"))
        try:
            # 3a. Bad token cases
            frozen_prereg = tmp_base / "PREREG_SYNTH.md"
            frozen_prereg.write_text("# FROZEN SYNTHETIC PREREG\nstatus: FROZEN\n", encoding="utf-8")
            p_sha = sha256(frozen_prereg.read_bytes()).hexdigest()

            # Empty token
            t_empty = tmp_base / "tok_empty"
            t_empty.write_text("", encoding="utf-8")
            with self.assertRaises(R.HoldoutApprovalError):
                R.verify_holdout_approval_token(token_path=t_empty, prereg_path=frozen_prereg)

            # Symlink token
            t_real = tmp_base / "tok_real"
            t_real.write_text(f"APPROVED_US_HOLDOUT=1\nPREREG_SHA256={p_sha}\n", encoding="utf-8")
            t_link = tmp_base / "tok_link"
            t_link.symlink_to(t_real)
            with self.assertRaises(R.HoldoutApprovalError):
                R.verify_holdout_approval_token(token_path=t_link, prereg_path=frozen_prereg)

            # Wrong PREREG SHA
            t_badsha = tmp_base / "tok_badsha"
            t_badsha.write_text(f"APPROVED_US_HOLDOUT=1\nPREREG_SHA256={'0'*64}\n", encoding="utf-8")
            with self.assertRaises(R.HoldoutApprovalError):
                R.verify_holdout_approval_token(token_path=t_badsha, prereg_path=frozen_prereg)

            # Unfrozen draft marker in PREREG
            draft_prereg = tmp_base / "PREREG_DRAFT.md"
            draft_prereg.write_text("# DRAFT_UNFROZEN\n", encoding="utf-8")
            d_sha = sha256(draft_prereg.read_bytes()).hexdigest()
            t_draft = tmp_base / "tok_draft"
            t_draft.write_text(f"APPROVED_US_HOLDOUT=1\nPREREG_SHA256={d_sha}\n", encoding="utf-8")
            with self.assertRaises(R.HoldoutApprovalError):
                R.verify_holdout_approval_token(token_path=t_draft, prereg_path=draft_prereg)

            # 3b. Tampered parquet fails manifest SHA check
            df_short = _make_synthetic_panel("2019-06-28", seed=7)
            b_tamper = tmp_base / "bundle_tamper"
            _write_manifest_bundle(b_tamper, df_short)
            pq_file = b_tamper / "us_synth_panel.parquet"
            orig = bytearray(pq_file.read_bytes())
            orig[-1] ^= 0xFF
            pq_file.write_bytes(bytes(orig))
            with self.assertRaises(R.ManifestValidationError):
                R.verify_manifest_entry(b_tamper)

            # 3c. Post-2026-05-31 date violates seal cutoff
            df_sealed = _make_synthetic_panel("2026-06-02", seed=9)
            b_sealed = tmp_base / "bundle_sealed"
            _write_manifest_bundle(b_sealed, df_sealed)
            with self.assertRaises(R.ManifestValidationError) as ctx_s:
                R.load_holdout_panel(b_sealed)
            self.assertIn("sealed", str(ctx_s.exception).lower())

            # 3d. Path outside TRADING_DATA_DIR rejected
            with self.assertRaises((ValueError, RuntimeError)):
                R._safe_data_path(Path("/tmp/outside_h8_forbidden.json"))
        finally:
            shutil.rmtree(tmp_base, ignore_errors=True)

    def test_4_strict_causality_all_four_roster_items(self) -> None:
        """Perturbing future prices strictly after day d leaves targets at <= d bit-identical."""
        _, adj_c, _, _ = R.load_train_panel()
        sched_orig, _ = R.build_roster_schedules(adj_c, mode="train")
        rng = np.random.default_rng(12345)

        for cut_idx in (600, 1500, 2600):
            adj_pert = adj_c.copy()
            shock = rng.uniform(0.5, 2.0, size=(len(adj_c) - cut_idx - 1, len(R.SYMBOLS)))
            adj_pert.iloc[cut_idx + 1:] = adj_pert.iloc[cut_idx + 1:].to_numpy(dtype=float) * shock
            sched_pert, _ = R.build_roster_schedules(adj_pert, mode="train")
            for slug in ("B01X_18", "B25X_15", "LOWDUR_315", "COMBO_EW"):
                d_o, t_o = sched_orig[slug]
                d_p, t_p = sched_pert[slug]
                np.testing.assert_array_equal(d_o, d_p)
                mask = d_o <= cut_idx
                np.testing.assert_allclose(t_o[mask], t_p[mask], rtol=0.0, atol=1e-15)

    def test_5_synthetic_holdout_end_to_end_and_gate_logic(self) -> None:
        """End-to-end holdout pipeline on synthetic 2004-2023 data with isolated temp token."""
        tmp_base = Path(tempfile.mkdtemp(prefix="h8_synth_ho_", dir=self.td / "tmp"))
        try:
            df_synth = _make_synthetic_panel("2023-12-29", seed=2026)
            bundle = tmp_base / "bundle"
            m_sha, _ = _write_manifest_bundle(bundle, df_synth)

            frozen_prereg = tmp_base / "PREREG_FROZEN.md"
            frozen_prereg.write_text("# FROZEN SYNTHETIC TEST\n", encoding="utf-8")
            p_sha = sha256(frozen_prereg.read_bytes()).hexdigest()

            tok = tmp_base / "US_HOLDOUT_OK"
            tok.write_text(
                f"APPROVED_US_HOLDOUT=1\nPREREG_SHA256={p_sha}\nMANIFEST_SHA256={m_sha}\nAPPROVED_BY=unit_test\n",
                encoding="utf-8",
            )

            res = R.run_holdout_mode(
                data_root=bundle, token_path=tok, prereg_path=frozen_prereg, n_null=30, null_seed=99,
            )
            self.assertEqual(res["mode"], "holdout")
            self.assertEqual(res["cells_counted_in_denominator"], 4)
            self.assertEqual(res["provenance"]["manifest_sha256"], m_sha)
            self.assertGreaterEqual(res["holdout_window"]["start_date"], "2018-10-27")
            self.assertEqual(res["holdout_window"]["end_date"], "2023-12-29")
            for slug in ("B01X_18", "B25X_15", "LOWDUR_315", "COMBO_EW"):
                self.assertIn(slug, res["roster"])
                self.assertIn(slug, res["verdicts"])
                self.assertEqual(len(res["verdicts"][slug]["checks"]), 8)
                self.assertIn(
                    res["verdicts"][slug]["verdict"],
                    ("HOLDOUT_PASS_FORWARD_CANDIDATE", "REJECT_FINAL_NO_RETUNE"),
                )
            self.assertIn("non_netted_check", res["roster"]["COMBO_EW"])

            # Verify Holm-Bonferroni monotonicity
            hp = R.holm_bonferroni({"a": 0.01, "b": 0.02, "c": 0.04, "d": 0.20})
            self.assertAlmostEqual(hp["a"], 0.04, places=12)
            self.assertAlmostEqual(hp["b"], 0.06, places=12)
            self.assertAlmostEqual(hp["c"], 0.08, places=12)
            self.assertAlmostEqual(hp["d"], 0.20, places=12)
        finally:
            shutil.rmtree(tmp_base, ignore_errors=True)

    def test_6_era_split_diagnostic_present_and_consistent(self) -> None:
        """TRAIN era-split diagnostic (2005-2011 vs 2012-2018) is present and chained."""
        for slug in ("B01X_18", "B25X_15", "LOWDUR_315", "COMBO_EW"):
            item = self.train_res["roster"][slug]
            e1 = item["eras"]["base"]["era1_2005_2011_common"]
            e2 = item["eras"]["base"]["era2_2012_2018"]
            ef = item["eras"]["base"]["full_common"]
            self.assertIsNotNone(e1)
            self.assertIsNotNone(e2)
            self.assertIsNotNone(item["era1_sleeve_full_span"])
            # Exact return chaining: (1 + r_era1) * (1 + r_era2) == (1 + r_full_common)
            chained = (1.0 + e1["net_return"]) * (1.0 + e2["net_return"]) - 1.0
            self.assertAlmostEqual(chained, ef["net_return"], delta=1e-12)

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

        v_ok = R.evaluate_holdout_gates({"X": _passing_item()}, {"X": 0.02})["X"]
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
            v = R.evaluate_holdout_gates({"X": item}, {"X": p_holm})["X"]
            self.assertFalse(v["checks"][gate_name], f"expected gate {gate_name} to fail")
            self.assertFalse(v["pass_all"])
            self.assertEqual(v["verdict"], "REJECT_FINAL_NO_RETUNE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
