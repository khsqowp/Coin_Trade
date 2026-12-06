"""Lane N1 regression suite for us_roster_v2_runner.py (parity, approval gate, manifest SHA, causality, synthetic holdout)."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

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
HOLDOUT_SLUGS = ("LOWDUR_315", "B25X_15", "M123_06", "M231_13")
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
    fred_df["first_available_at"] = fred_df["date"].dt.tz_localize("America/New_York") + pd.Timedelta(hours=17)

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
    cot_df["release_date"] = cot_df["as_of_date"] + pd.Timedelta(days=3)
    cot_df = cot_df[cot_df["release_date"] <= end_ts].copy()
    cot_df["first_available_at"] = cot_df["release_date"].dt.tz_localize("America/New_York") + pd.Timedelta(hours=15, minutes=30)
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
    evidence = {
        "etf": {"standard": "PIT_ADJUSTMENT_AND_RESEARCH_RIGHTS"},
        "fred": {"standard": "ALFRED_FIRST_VINTAGE"},
        "cot": {"standard": "CFTC_ACTUAL_FIRST_PUBLICATION"},
    }
    for index, role in enumerate(evidence, start=1):
        evidence[role].update(sha256=lines[index].split(",")[-1], source_record="synthetic", reviewed_by="test")
    raw = json.dumps(evidence).encode()
    (bundle_dir / "pit_evidence.json").write_bytes(raw)
    lines.append(f"raw/pit_evidence.json,{len(raw)},{sha256(raw).hexdigest()}")
    mpath = bundle_dir / "MANIFEST.csv"
    mpath.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sha256(mpath.read_bytes()).hexdigest()


class TestN1UsRosterV2Runner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if os.environ.get("TRADING_DATA_DIR") != str(EXPECTED_TD):
            raise RuntimeError(f"TRADING_DATA_DIR must be {EXPECTED_TD}")
        cls.td = EXPECTED_TD
        op, cl, qa, prov = R.H8.load_train_panel()
        dates = cl.index
        fred = pd.DataFrame(
            {"DFII10": 1 + np.cos(np.arange(len(dates) + 5) / 30),
             "T10YIE": 2 + np.sin(np.arange(len(dates) + 5) / 20)},
            index=pd.DatetimeIndex(list(pd.bdate_range(end=dates[0] - pd.Timedelta(days=1), periods=5)) + list(dates)),
        )
        weekly = pd.date_range("2001-01-02", "2018-10-23", freq="W-TUE")
        cot = {alias: pd.DataFrame({"as_of_date": weekly, "release_date": weekly + pd.Timedelta(days=3),
                                  "spec_net": np.sin(np.arange(len(weekly)) / 7 + i)})
               for i, alias in enumerate(R.COT_REQUIRED_CONTRACTS)}
        cls.inputs = (op, cl, fred, cot, qa, prov)
        with patch.object(R, "load_train_inputs", return_value=cls.inputs):
            cls.train_res = R.run_train_mode()

    def test_1_train_exact_parity_with_harness_jsons_and_navs(self) -> None:
        """All 7 v2 roster items match source JSONs and hx_nav CSVs to < 1e-10."""
        from n1_us_roster_v2_analysis import TRAIN_REFERENCE_SHA
        if not R.TRAIN_MANIFEST_SHA or not TRAIN_REFERENCE_SHA:
            self.skipTest("approved isolated TRAIN FRED/COT or reference lineage unavailable")
        from n1_us_roster_v2_analysis import _train_json, _train_reference
        from io import BytesIO
        self.train_res = R.run_train_mode()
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
            d = _train_json(fname)
            ref = [c for c in d["families"][fam]["cells"] if c["id"] == cid][0]
            got = self.train_res["roster"][slug]["paths"]
            for sc in ("base", "cost_2x", "delay_1bar"):
                self.assertAlmostEqual(got[sc]["net_return"], ref["paths"][sc]["net_return"], delta=1e-10)
                self.assertAlmostEqual(got[sc]["max_drawdown"], ref["paths"][sc]["max_drawdown"], delta=1e-10)
                self.assertAlmostEqual(
                    got[sc]["annualized_turnover"], ref["paths"][sc]["annualized_turnover"], delta=1e-10,
                )

        # Verify both combinations against N1 analysis JSON
        n1_json = _train_json("n1_us_roster_v2_analysis_20261206.json")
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

            ref_df = pd.read_csv(BytesIO(_train_reference(rel_csv)), parse_dates=["date"])
            self.assertTrue(pd.DatetimeIndex(ref_df["date"]).equals(dates[int(days[0]):]))
            got_slice = nav_l[int(days[0]):]
            self.assertEqual(len(ref_df), len(got_slice))
            self.assertLess(float(np.max(np.abs(got_slice - ref_df[col].to_numpy(dtype=float)))), 1e-10)

    def test_2_holdout_rejected_without_approval_token_before_io(self):
        with tempfile.TemporaryDirectory(dir=self.td / "tmp") as tmp:
            rel = Path(tmp).relative_to(self.td)
            with patch.object(R, "APPROVAL_TOKEN_REL", rel / "absent"), patch.object(
                    R, "_verify_manifest_bundle", side_effect=AssertionError("input read")):
                with self.assertRaisesRegex(R.HoldoutApprovalError, "approval token missing"):
                    R.run_holdout_mode()
                with self.assertRaises(R.HoldoutApprovalError):
                    R.load_holdout_inputs(self.td)
                with self.assertRaises(R.HoldoutApprovalError):
                    R.H8.load_holdout_panel(self.td)

    def test_3_train_pre_read_gate_and_path_race(self):
        from n1_us_roster_v2_analysis import _atomic_write_text, _train_reference
        with patch.object(R, "TRAIN_MANIFEST_SHA", None), patch.object(
                R.H8, "read_data_file", side_effect=AssertionError("unapproved bytes read")):
            with self.assertRaisesRegex(R.ManifestValidationError, "TRAIN"):
                R.load_train_inputs()
            with self.assertRaisesRegex(ValueError, "lineage"):
                _train_reference("unapproved.csv")
            with self.assertRaisesRegex(R.ManifestValidationError, "fixed split"):
                R.H8.load_train_panel(self.td / "tmp")
        with tempfile.TemporaryDirectory(dir=self.td / "tmp") as tmp:
            base = Path(tmp)
            (base / "target").mkdir()
            (base / "target/data").write_bytes(b"synthetic")
            (base / "alias").symlink_to(base / "target", target_is_directory=True)
            # Simulate the symlink appearing immediately after the lexical check.
            with patch.object(R.H8, "_safe_data_path", side_effect=lambda path: path):
                with self.assertRaises(OSError):
                    R.H8.read_data_file(base / "alias/data", 100)
                with self.assertRaises(OSError):
                    R.H8.write_data_file(base / "alias/out.json", b"{}")
            self.assertFalse((base / "target/out.json").exists())
            new_output = base / "new" / "analysis.csv"
            self.assertEqual(_atomic_write_text(new_output, "synthetic"), sha256(b"synthetic").hexdigest())
            with self.assertRaises(FileExistsError):
                _atomic_write_text(new_output, "replacement")
            with self.assertRaisesRegex(RuntimeError, "symlink"):
                _atomic_write_text(base / "alias" / "analysis.csv", "replacement")
            self.assertEqual(new_output.read_text(), "synthetic")
            self.assertFalse((base / "target" / "analysis.csv").exists())


    def test_4_strict_causality_all_seven_roster_items_etf_fred_cot(self) -> None:
        """Perturbing future ETF (>d), FRED (>=d-1 for lag=2), and COT (release_date > dates[d]) leaves <=d identical."""
        _, adj_c, fred_wide, cot_tables, _, _ = self.inputs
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

    def test_5_synthetic_holdout_end_to_end_and_gate_logic(self):
        with tempfile.TemporaryDirectory(dir=self.td / "tmp") as tmp:
            root = Path(tmp)
            relative = root.relative_to(self.td)
            token = root / "US_HOLDOUT_V2_OK"
            prereg = root / "prereg.md"
            bundle = root / "bundle"
            frames = _make_synthetic_bundle_frames("2026-05-29", seed=2026)
            manifest = _write_manifest_bundle(bundle, *frames)
            contract = {
                "status": "FROZEN", "evaluation_end": "2026-05-29",
                "null_runs": 1000, "null_seed": 202612069, "roles": R.HOLDOUT_KEYS,
                "roster_slugs": list(HOLDOUT_SLUGS),
                "diagnostic_combo": "COMBO_4CL_NO_B01X_EW",
                "python_version": ".".join(map(str, sys.version_info[:3])),
                "dependencies": {name: R.version(name) for name in R.RUNTIME_DISTRIBUTIONS},
                "runtime_sha256": {name: R._file_sha256(R.HERE.parent / name) for name in R.RUNTIME_FILES},
            }

            def approve(overrides=None, *, omit=()):
                fields = {
                    "APPROVED_US_HOLDOUT_V2": "1", "APPROVED_BY": "synthetic",
                    "APPROVED_AT": "2026-12-06T18:00:00+09:00", "MANIFEST_SHA256": manifest,
                    "PREREG_SHA256": sha256(prereg.read_bytes()).hexdigest(),
                }
                fields.update(overrides or {})
                token.write_text("".join(f"{k}={v}\n" for k, v in fields.items() if k not in omit))

            def freeze(**changes):
                prereg.write_text("```json freeze-contract\n" + json.dumps({**contract, **changes}) + "\n```\n")
                approve()

            with patch.multiple(R, APPROVAL_TOKEN_REL=relative / token.name,
                                PREREG_FILENAME=prereg, HOLDOUT_ROOT_REL=relative / "bundle"):
                for mutation in ({"status": "DRAFT_UNFROZEN"}, {"null_runs": 30}, {"null_seed": 99},
                                 {"roster_slugs": list(ALL_7_SLUGS)},
                                 {"runtime_sha256": {**contract["runtime_sha256"], R.RUNTIME_FILES[0]: "0" * 64}}):
                    freeze(**mutation)
                    with patch.object(R, "_verify_manifest_bundle", side_effect=AssertionError("data read")):
                        with self.assertRaises(R.HoldoutApprovalError):
                            R.run_holdout_mode()
                freeze()
                for key in ("APPROVED_AT", "APPROVED_BY", "MANIFEST_SHA256"):
                    approve(omit=(key,))
                    with self.assertRaises(R.HoldoutApprovalError):
                        R.run_holdout_mode()
                approve()
                with self.assertRaises(R.HoldoutApprovalError):
                    R.run_holdout_mode(data_root=root / "replacement")
                with self.assertRaises(TypeError):
                    R.run_holdout_mode(etf_key="raw/fred_h15_tips.parquet")
                with self.assertRaises(TypeError):
                    R.run_holdout_mode(token_path=token, prereg_path=prereg, n_null=30)
                original_read = R.H8.read_data_file
                with patch.object(R.H8, "read_data_file", wraps=original_read) as opened:
                    with self.assertRaisesRegex(R.ManifestValidationError, "manifest SHA"):
                        R._verify_manifest_bundle(bundle, R.HOLDOUT_KEYS, expected_manifest_sha="0" * 64)
                    self.assertEqual([call.args[0].name for call in opened.call_args_list], ["MANIFEST.csv"])

                target = bundle / "fred_h15_tips.parquet"
                good = target.read_bytes()
                target.write_bytes(b"X" + good[1:])
                with self.assertRaisesRegex(R.ManifestValidationError, "SHA/size"):
                    R._verify_manifest_bundle(bundle, R.HOLDOUT_KEYS, expected_manifest_sha=manifest)
                target.write_bytes(good)
                token.write_text(token.read_text() + "APPROVED_BY=duplicate\n")
                with self.assertRaisesRegex(R.HoldoutApprovalError, "duplicate"):
                    R.run_holdout_mode()
                approve()

                with ThreadPoolExecutor(max_workers=2) as pool:
                    futures = [pool.submit(R.run_holdout_mode, out_path=root / f"result-{i}.json") for i in range(2)]
                    successes = []
                    rejected = 0
                    for future in futures:
                        try:
                            successes.append(future.result())
                        except R.HoldoutApprovalError:
                            rejected += 1
                self.assertEqual((len(successes), rejected), (1, 1))
                result = successes[0]
                self.assertEqual(len(list(root.glob("result-*.json"))), 1)
                self.assertEqual((root / "US_HOLDOUT_V2_CONSUMED.status").read_text(), "completed")
                self.assertEqual(result["holdout_window"], {"start_date": "2018-10-29", "end_date": "2026-05-29"})
                self.assertEqual(result["cells_counted_in_denominator"], 4)
                self.assertEqual(set(result["roster"]), set(HOLDOUT_SLUGS))
                self.assertEqual(set(result["verdicts"]), set(HOLDOUT_SLUGS))
                for slug in HOLDOUT_SLUGS:
                    self.assertEqual(result["verdicts"][slug]["holm_m"], 4)
                    raw = result["roster"][slug]["circular_shift_null"]
                    self.assertEqual(raw["n_runs"], min(1000, raw["available_offsets"]))
                    self.assertEqual(raw["n_runs"], raw["distinct_offsets"])
                    self.assertEqual(result["roster"][slug]["random_entry_null"]["n_runs"], 200)
                combo = result["combo_diagnostic"]
                self.assertEqual(combo["slug"], "COMBO_4CL_NO_B01X_EW")
                self.assertEqual(combo["sleeves"], list(HOLDOUT_SLUGS))
                self.assertEqual(set(combo["metrics"]), set(R.SCENARIOS))
                self.assertEqual(set(combo["non_netted_check"]), {"base", "cost_2x"})
                approve({"APPROVED_BY": "replacement"})
                with self.assertRaisesRegex(R.HoldoutApprovalError, "consumed"):
                    R.run_holdout_mode(out_path=root / "new-name.json")

    def test_b4_rejects_short_panel_and_stale_pit(self):
        with tempfile.TemporaryDirectory(dir=self.td / "tmp") as tmp:
            root = Path(tmp)
            etf, fred, cot = _make_synthetic_bundle_frames("2026-05-29")
            stale_2018 = cot.copy()
            stale_2018["first_available_at"] = cot["first_available_at"].clip(
                lower=pd.Timestamp("2018-02-01T20:30Z"),
            )
            stale_2018["release_date"] = stale_2018["first_available_at"].dt.tz_convert(
                "America/New_York",
            ).dt.tz_localize(None).dt.normalize()
            cases = (
                ("COT publication coverage", etf, fred, stale_2018),
                ("evaluation period", etf[etf["date"] <= "2022-06-30"], fred, cot),
                ("XNYS", etf[etf["date"] != "2020-03-16"], fred, cot),
                ("XNYS", etf[etf["date"] != "2022-06-15"], fred, cot),
                ("FRED vintage coverage", etf, fred[fred["date"] < "2025-01-01"], cot),
                ("COT observation coverage", etf, fred, cot[cot["as_of_date"] < "2025-01-01"]),
            )
            for message, e, f, c in cases:
                with self.subTest(message=message):
                    digest = _write_manifest_bundle(root, e, f, c)
                    args = R._verify_manifest_bundle(root, R.HOLDOUT_KEYS, expected_manifest_sha=digest)
                    with self.assertRaisesRegex(ValueError, message):
                        R._decode_holdout_inputs(*args)

    def test_m1_actual_publication_after_early_close(self):
        dates = pd.DatetimeIndex(["2024-11-29", "2024-12-02", "2024-12-06"])
        frame = pd.DataFrame({
            "as_of_date": pd.to_datetime(["2024-11-19", "2024-11-26"]),
            "release_date": pd.to_datetime(["2024-11-22", "2024-11-29"]),
            "first_available_at": pd.to_datetime(["2024-11-22T20:30Z", "2024-11-29T20:30Z"], utc=True),
        })
        np.testing.assert_array_equal(R._align_cot_feature(frame, pd.Series([1, 2]), dates, dates[-1]), [1, 2, 2])
        sessions = pd.bdate_range("2024-11-25", periods=10)
        shortened = sessions.delete(4)
        self.assertNotIn(sessions[3], shortened[R.m2_cot_data.scheduled_friday_signals(shortened, 0)])

    def test_b3_aborted_reservation_is_permanent(self):
        with tempfile.TemporaryDirectory(dir=self.td / "tmp") as tmp:
            rel = Path(tmp).relative_to(self.td)
            with patch.object(R, "APPROVAL_TOKEN_REL", rel / "approval"):
                with self.assertRaisesRegex(RuntimeError, "synthetic failure"):
                    with R._consume_approval({"token_sha256": "fake"}):
                        raise RuntimeError("synthetic failure")
                self.assertEqual((Path(tmp) / "US_HOLDOUT_V2_CONSUMED.status").read_text(), "aborted")
                with self.assertRaisesRegex(R.HoldoutApprovalError, "consumed"):
                    with R._consume_approval({"token_sha256": "replacement"}):
                        self.fail("aborted approval was reusable")

    def test_m2_vintage_delays_and_evidence_is_role_bound(self):
        dates = pd.bdate_range("2024-11-25", "2024-12-06").difference(pd.DatetimeIndex(["2024-11-28"]))
        vintages = pd.DataFrame({
            "series": ["DFII10", "DFII10", "DFII10"],
            "date": pd.to_datetime(["2024-11-25", "2024-11-26", "2024-11-27"]),
            "value": [1.0, 99.0, 3.0],
            "first_available_at": pd.to_datetime(
                ["2024-11-25T22:00Z", "2024-12-06T21:01Z", "2024-11-29T19:00Z"], utc=True,
            ),
        })
        f = R._first_vintage_asof(vintages, dates)
        self.assertTrue(pd.isna(f.loc["2024-11-26", "DFII10"]))
        self.assertEqual(f.loc["2024-11-29", "DFII10"], 1.0)
        self.assertEqual(f.loc["2024-12-02", "DFII10"], 3.0)
        self.assertEqual(f.loc["2024-12-06", "DFII10"], 3.0)
        with self.assertRaisesRegex(R.ManifestValidationError, "PIT evidence"):
            R._verify_pit_evidence(b"{}", {})

    def test_m4_best_year_tie_partial_year_and_chaining(self):
        dates = pd.bdate_range("2019-01-01", "2021-02-01")
        nav = pd.Series(np.cumprod(np.full(len(dates), 1.001)), index=dates)
        benchmark = pd.Series(np.cumprod(np.full(len(dates), 1.0005)), index=dates)
        annual = R.M.annual_summary(nav, benchmark, benchmark)
        annual["annual_vs_spy"] = {2019: 0.4, 2020: 0.4, 2021: 0.8}
        result = R.M.ex_best_year_metrics(nav, benchmark, benchmark, annual, require_full=True)
        self.assertEqual(result["excluded_best_rel_year"], 2019)
        keep = nav.pct_change().dropna().loc["2020":]
        self.assertAlmostEqual(result["net_return"], (1 + keep).prod() - 1, delta=1e-12)
        annual["full_years"] = []
        with self.assertRaisesRegex(ValueError, "complete"):
            R.M.ex_best_year_metrics(nav, benchmark, benchmark, annual, require_full=True)

    def test_minor_lowdur_formula_scale_is_in_machine_spec(self):
        _, cl, *_ = self.inputs
        d = 455
        credit = np.log(cl["LQD"] / cl["IEF"]).to_numpy()
        denom = np.diff(credit[d - 63:d + 1]).std(ddof=1) * np.sqrt(315)
        z = (credit[d] - credit[d - 315]) / denom
        expected = (R._vec(SPY=0.6, QQQ=0.4) if z >= 0.30 else R._vec(IEF=0.8, GLD=0.2)
                    if z <= -0.30 else R._vec(SPY=0.6, IEF=0.3, GLD=0.1))
        np.testing.assert_array_equal(R.H8.targets_lowdur_315(cl, np.array([d]))[0], expected)
        self.assertEqual(R.ROSTER_V2_SPECS[0].params["volatility_scale_sqrt_sessions"], 315)

    def test_m3_invalid_p_values_and_missing_hypotheses(self):
        for p in (float("nan"), float("inf"), -0.001, 1.001):
            with self.assertRaises(ValueError):
                R.holm_bonferroni({"x": p})
        with self.assertRaisesRegex(ValueError, "four"):
            R.evaluate_holdout_gates_v2({}, {})

    def test_m5_calendar_month_and_first_unnetted_fill(self):
        op, cl, *_ = self.inputs
        dates = cl.index
        actual = R.H8.month_end_signals(dates, 455)
        self.assertFalse(np.array_equal(actual, np.arange(455, len(dates) - 2, 21)))
        self.assertTrue(all(dates[d].month != dates[d + 1].month for d in actual[1:]))
        n = 10
        opens = np.ones((n, len(R.SYMBOLS)))
        closes = opens * 1.015
        names = ("first", "second")
        schedules = {k: (np.array([0]), np.array([R._vec(SPY=1.0)])) for k in names}
        nav = R._simulate_unnetted(opens, closes, dates[:n], schedules, names, 0, 0.001, 1)
        self.assertAlmostEqual(nav.iloc[1], 1.015 / 1.001, delta=1e-14)
        self.assertAlmostEqual(nav.iloc[-1], 0.999 / 1.001, delta=1e-14)

    def test_m6_dx_sign_and_zero_cost_have_independent_oracles(self):
        op, cl, fred, cot, *_ = self.inputs
        days = np.array([455])
        with patch.object(R, "_align_cot_feature", side_effect=[np.full(len(cl), 3.), np.zeros(len(cl)), np.zeros(len(cl))]):
            actual = R.targets_m231_13(cot, cl.index, days, R.TRAIN_CUTOFF)[0]
        np.testing.assert_array_equal(actual, R._vec(IEF=0.8, GLD=0.2))
        self.assertFalse(np.array_equal(actual, R._vec(SPY=1.0)))
        days = np.arange(253, len(cl) - 2, 5)
        targets = R.H8.targets_b01x_18(cl, days)
        fee, lag = R.SCENARIOS["base"]
        nav = L.simulate(op.to_numpy(), cl.to_numpy(), days, targets, fee, lag)[0]
        zero = L.simulate(op.to_numpy(), cl.to_numpy(), days, targets, 0, lag)[0]
        self.assertAlmostEqual(nav[-1], 4.662112194336213, delta=1e-10)
        self.assertGreater(abs(zero[-1] - nav[-1]), 1e-10)
        fred_aligned = R._align_fred_pit(fred, cl.index, R.TRAIN_CUTOFF)
        self.assertAlmostEqual(fred_aligned.iloc[100]["DFII10"], fred.loc[cl.index[98], "DFII10"])
        self.assertNotAlmostEqual(fred_aligned.iloc[100]["DFII10"], fred.loc[cl.index[100], "DFII10"])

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
                    self.assertTrue(np.isfinite(c_full[a][b]))

    def test_7_gate_falsifiability_every_single_gate(self) -> None:
        """All 10 holdout gates must pass for HOLDOUT_PASS; failing ANY single gate forces REJECT."""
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
                "bear_2018_vs_spy": 0.02,
                "random_entry_null": {"net_return_p": 0.02},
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

        def evaluate(item, p):
            return R.evaluate_holdout_gates_v2(
                {slug: item for slug in HOLDOUT_SLUGS}, {slug: p for slug in HOLDOUT_SLUGS}
            )[HOLDOUT_SLUGS[0]]

        v_ok = evaluate(_passing_item(), 0.02)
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
            ("bear_2018_relative", lambda d: d.update(bear_2018_vs_spy=-0.01), 0.02),
            ("random_entry_null", lambda d: d["random_entry_null"].update(net_return_p=0.06), 0.02),
        ]
        for gate_name, mutate, p_holm in mutations:
            item = _passing_item()
            mutate(item)
            v = evaluate(item, p_holm)
            self.assertFalse(v["checks"][gate_name], f"expected gate {gate_name} to fail")
            self.assertFalse(v["pass_all"])
            self.assertEqual(v["verdict"], "REJECT_FINAL_NO_RETUNE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
