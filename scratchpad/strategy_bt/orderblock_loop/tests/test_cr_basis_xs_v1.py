"""Synthetic, causal, funding-QA, price_only gate, and conv(j) tests for CR-BASIS-XS-V1."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

LOOP_DIR = Path(__file__).resolve().parents[1]
if str(LOOP_DIR) not in sys.path:
    sys.path.insert(0, str(LOOP_DIR))

import cr_basis_xs_v1 as bs
import cr_common_v1 as cc
import cr_engine_v1 as ce
from research_paths import require_trading_data_dir, require_within_trading_data
from tests.test_cr_spotflow_xs_v1 import _make_dataset, _make_panel


class TestCrBasisXsV1(unittest.TestCase):
    def test_prereg_digest_and_disjoint_reverse_ranking(self) -> None:
        _, sha = cc.verify_prereg_document(bs.FAMILY)
        self.assertEqual(sha, cc.PREREG_DOCS[bs.FAMILY][1])
        scores = {f"SYM{i:02d}USDT": float(i) for i in range(10)}
        longs, shorts = ce.select_candidates(scores, reverse_for_basis=True)
        # Highest basis shorted, lowest basis longed
        self.assertEqual(shorts, ("SYM09USDT", "SYM08USDT", "SYM07USDT"))
        self.assertEqual(longs, ("SYM00USDT", "SYM01USDT", "SYM02USDT"))
        self.assertTrue(set(longs).isdisjoint(set(shorts)))
        # All-equal tie still strictly disjoint
        tied = {f"SYM{i:02d}USDT": 0.001 for i in range(10)}
        tl, ts = ce.select_candidates(tied, reverse_for_basis=True)
        self.assertTrue(set(tl).isdisjoint(set(ts)))

    def test_causal_prefix_invariance_basis_signal(self) -> None:
        data1 = _make_dataset(10)
        data2 = _make_dataset(10)
        k = 600
        for i, s in enumerate(data1.symbols):
            data1.panels[s].basis_4h[:] = 0.001 * (i - 5)
            data2.panels[s].basis_4h[:] = 0.001 * (i - 5)
            data2.panels[s].basis_4h[k + 1 :] = -0.05
        sig1 = bs.build_basis_signals(data1, 12)
        sig2 = bs.build_basis_signals(data2, 12)
        for s in data1.symbols:
            np.testing.assert_array_equal(sig1[s][: k + 1], sig2[s][: k + 1])

    def test_x2_funding_dependent_discard_same_sample_price_only_gate(self) -> None:
        # Flat prices (price_only loses -12bp/RT) but huge favorable funding makes total net huge!
        # BASIS X2 MUST reject with discard='X2', discard_detail='X2_FUNDING_DEPENDENT'!
        syms = tuple(f"SYM{i:02d}USDT" for i in range(10))
        panels = {}
        for i, s in enumerate(syms):
            # High basis symbols (7,8,9) get shorted with positive funding (+0.005/8h -> short receives!)
            # Low basis symbols (0,1,2) get longed with negative funding (-0.005/8h -> long receives!)
            fr = 0.005 if i >= 7 else (-0.005 if i <= 2 else 0.0)
            p = _make_panel(s, base_price=100.0, drift_per_bar=0.0, funding_rate=fr)
            p.basis_4h[:] = 0.001 * (i - 5)
            panels[s] = p
        data = cc.LoadedTrainData(syms, panels, "0" * 64, 0, 0, 0, 0)
        res = bs.run_family(data, run_nulls_on_x3_pass=False)
        self.assertEqual(res["discard"], "X2")
        self.assertEqual(res["discard_detail"], "X2_FUNDING_DEPENDENT")

    def test_conv_diagnostic_and_zero_denominator_nulls(self) -> None:
        data = _make_dataset(10)
        # Zero completed legs -> all rates None
        z_diag = ce._basis_conv_diag(data, [])
        self.assertEqual(z_diag["n_total"], 0)
        self.assertIsNone(z_diag["missing_rate"])
        self.assertIsNone(z_diag["mean_conv_bps"])
        self.assertIsNone(z_diag["positive_shift_rate"])
        self.assertIsNone(z_diag["abs_narrowing_rate"])

        # All spot_open missing -> missing_rate=1.0, others None
        data.panels["SYM00USDT"].spot_exec_open[:] = np.nan
        leg_miss = ce.ClosedLeg(0, "SYM00USDT", 1, 180, 100.0, 192, 101.0, cc.GRID_MS[192], False, False)
        m_diag = ce._basis_conv_diag(data, [leg_miss])
        self.assertEqual(m_diag["missing_rate"], 1.0)
        self.assertIsNone(m_diag["mean_conv_bps"])

        # Directional shift vs abs narrowing distinction:
        # Long entry: perp=99, spot=100 (b=-1.005%), exit: perp=102, spot=100 (b=+1.980%)
        # conv > 0 (favorable directional shift) YET |b_exit| > |b_entry| (NOT narrowed)!
        data.panels["SYM01USDT"].spot_exec_open[180] = 100.0
        data.panels["SYM01USDT"].spot_exec_open[192] = 100.0
        leg_shift = ce.ClosedLeg(0, "SYM01USDT", 1, 180, 99.0, 192, 102.0, cc.GRID_MS[192], False, False)
        s_diag = ce._basis_conv_diag(data, [leg_shift])
        self.assertGreater(s_diag["mean_conv_bps"], 0.0)
        self.assertEqual(s_diag["positive_shift_rate"], 1.0)
        self.assertEqual(s_diag["abs_narrowing_rate"], 0.0)

    def test_funding_qa_offgrid_collision_gaps_and_cadence_transitions(self) -> None:
        root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        tmp_dir = require_within_trading_data(root / "cache/orderblock/test-tmp/cr_basis_fqa")
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir)
        try:
            sym_dir = tmp_dir / "external/crypto/binance"
            for ds in ("um_klines_1m", "spot_klines_1m", "um_fundingRate", "um_markPriceKlines_1m"):
                (sym_dir / ds / "BTCUSDT").mkdir(parents=True, exist_ok=True)
            t0 = cc.GRID_START_MS  # 2020-01-01T00:00Z
            um_ot = np.array([t0 + m * cc.MINUTE_MS for m in range(60 * 30)], dtype=np.int64)
            um_c = np.full(len(um_ot), 100.0, dtype=np.float64)

            def _write_funding(cts: list[int], hours: list[int], write_mark: bool = True, dup_mark: bool = False) -> None:
                f_tbl = pa.table({
                    "calc_time": pa.array(cts, type=pa.int64()),
                    "last_funding_rate": pa.array([0.0001] * len(cts), type=pa.float64()),
                    "funding_interval_hours": pa.array(hours, type=pa.int64()),
                })
                pq.write_table(f_tbl, sym_dir / "um_fundingRate/BTCUSDT/2020-01.parquet")
                m_path = sym_dir / "um_markPriceKlines_1m/BTCUSDT/2020-01.parquet"
                if write_mark:
                    mts = [c - (c % cc.MINUTE_MS) - cc.MINUTE_MS for c in cts if c - cc.MINUTE_MS >= t0]
                    if dup_mark and mts:
                        mts = [mts[0], mts[0]] + mts[1:]
                    m_tbl = pa.table({
                        "open_time": pa.array(mts, type=pa.int64()),
                        "close": pa.array([100.0] * len(mts), type=pa.float64()),
                    })
                    pq.write_table(m_tbl, m_path)
                elif m_path.exists():
                    m_path.unlink()

            with mock.patch.object(cc, "require_trading_data_dir", return_value=tmp_dir), \
                 mock.patch.object(cc, "require_within_trading_data", side_effect=lambda p: Path(p)):
                # 0) Float or string open_time / calc_time MUST raise RunInvalid (not ArrowInvalid)
                # BEFORE row-filter pushdown, carrying opened_file_count >= 1!
                bad_kline = pa.table({
                    "open_time": pa.array([float(t0) + 0.5], type=pa.float64()),
                    "open": pa.array([100.0]), "high": pa.array([101.0]),
                    "low": pa.array([99.0]), "close": pa.array([100.0]),
                    "quote_volume": pa.array([1000.0]), "taker_buy_quote_volume": pa.array([500.0]),
                })
                bad_k_path = sym_dir / "um_klines_1m/BTCUSDT/2020-01.parquet"
                pq.write_table(bad_kline, bad_k_path)
                with self.assertRaises(cc.RunInvalid) as ctx_k:
                    cc._read_1m_klines_checked([(bad_k_path, "external/crypto/binance/um_klines_1m/BTCUSDT/2020-01.parquet")])
                self.assertEqual(ctx_k.exception.opened_file_count, 1)

                str_kline = pa.table({
                    "open_time": pa.array([str(t0)], type=pa.string()),
                    "open": pa.array([100.0]), "high": pa.array([101.0]),
                    "low": pa.array([99.0]), "close": pa.array([100.0]),
                    "quote_volume": pa.array([1000.0]), "taker_buy_quote_volume": pa.array([500.0]),
                })
                pq.write_table(str_kline, bad_k_path)
                with self.assertRaises(cc.RunInvalid) as ctx_sk:
                    cc._read_1m_klines_checked([(bad_k_path, "external/crypto/binance/um_klines_1m/BTCUSDT/2020-01.parquet")])
                self.assertEqual(ctx_sk.exception.opened_file_count, 1)

                bad_f_tbl = pa.table({
                    "calc_time": pa.array([float(t0 + 8 * 3_600_000) + 0.5], type=pa.float64()),
                    "last_funding_rate": pa.array([0.0001]),
                    "funding_interval_hours": pa.array([8], type=pa.int64()),
                })
                pq.write_table(bad_f_tbl, sym_dir / "um_fundingRate/BTCUSDT/2020-01.parquet")
                with self.assertRaises(cc.RunInvalid) as ctx_f:
                    cc._load_funding_checked(tmp_dir, "BTCUSDT", t0, um_ot, um_c)
                self.assertEqual(ctx_f.exception.opened_file_count, 1)

                str_f_tbl = pa.table({
                    "calc_time": pa.array([str(t0 + 8 * 3_600_000)], type=pa.string()),
                    "last_funding_rate": pa.array([0.0001]),
                    "funding_interval_hours": pa.array([8], type=pa.int64()),
                })
                pq.write_table(str_f_tbl, sym_dir / "um_fundingRate/BTCUSDT/2020-01.parquet")
                with self.assertRaises(cc.RunInvalid) as ctx_sf:
                    cc._load_funding_checked(tmp_dir, "BTCUSDT", t0, um_ot, um_c)
                self.assertEqual(ctx_sf.exception.opened_file_count, 1)

                # 1) Normalized key collision -> RunInvalid
                _write_funding([t0 + 8 * 3_600_000, t0 + 8 * 3_600_000 + 200], [8, 8])
                with self.assertRaises(cc.RunInvalid):
                    cc._load_funding_checked(tmp_dir, "BTCUSDT", t0, um_ot, um_c)

                # 2) Off-grid funding timestamp (05:00 on 4h cadence) -> RunInvalid
                _write_funding([t0 + 5 * 3_600_000], [4])
                with self.assertRaises(cc.RunInvalid):
                    cc._load_funding_checked(tmp_dir, "BTCUSDT", t0, um_ot, um_c)

                # 3) Duplicate mark row -> RunInvalid
                _write_funding([t0 + 8 * 3_600_000, t0 + 16 * 3_600_000], [8, 8], write_mark=True, dup_mark=True)
                with self.assertRaises(cc.RunInvalid):
                    cc._load_funding_checked(tmp_dir, "BTCUSDT", t0, um_ot, um_c)

                # 4) Consecutive interior missing settlements + cadence transition + leading/trailing gaps
                # 08:00 (8h) -> skip 16:00 and 24:00 -> 32:00 (4h) -> 36:00 (4h)
                _write_funding(
                    [t0 + 8 * 3_600_000, t0 + 32 * 3_600_000, t0 + 36 * 3_600_000],
                    [8, 4, 4],
                    write_mark=False,  # triggers um_c fallback for the 3 obs rows
                )
                f_ts, f_evs, trans, fb_cnt, gap_cnt, _ = cc._load_funding_checked(
                    tmp_dir, "BTCUSDT", t0, um_ot, um_c
                )
                self.assertEqual(trans, 1)  # 8h -> 4h counted even with gap!
                self.assertEqual(fb_cnt, 1)  # only t0+8h has mark inside um_ot (30h range); others None
                gap_set = {ev.timestamp for ev in f_evs if ev.coverage_gap}
                self.assertIn(t0, gap_set)                  # leading gap at 00:00
                self.assertIn(t0 + 12 * 3_600_000, gap_set) # interior 4h step gaps
                self.assertIn(t0 + 16 * 3_600_000, gap_set)
                self.assertIn(t0 + 28 * 3_600_000, gap_set)
                self.assertIn(t0 + 40 * 3_600_000, gap_set) # trailing gap
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)

    def test_cross_family_correlation_and_lane_b_candidate_aggregation(self) -> None:
        def _fake_res(
            family: str, *, selected: list[int] | None, discard: str | None,
            cum_adv: float, cum_sig: float, daily_adv: list[float], daily_sig: list[float],
        ) -> dict[str, object]:
            return {
                "family": family,
                "discard": discard,
                "selected_candidate": selected,
                "rows": [{
                    "trial_id": f"{family}-05",
                    "setting": [12, 24], "interior": True, "x5_fail": False,
                    "base": {
                        "adverse_only": {"cum_net": cum_adv, "daily_pnl": daily_adv},
                        "signed_strict": {"cum_net": cum_sig, "daily_pnl": daily_sig},
                    },
                }],
            }

        # 1) Zero-variance -> undetermined -> independent_lt_0_5=False; 0 candidates -> count=0
        z = [0.0] * cc.N_DAYS
        r0_sf = _fake_res("CR-SPOTFLOW-XS-V1", selected=None, discard="X2", cum_adv=0.0, cum_sig=0.0, daily_adv=z, daily_sig=z)
        r0_bs = _fake_res("CR-BASIS-XS-V1", selected=None, discard="X2", cum_adv=0.0, cum_sig=0.0, daily_adv=z, daily_sig=z)
        agg0 = ce.aggregate_lane_b_candidates(r0_sf, r0_bs)
        self.assertIsNone(agg0["correlation"]["adverse_only"])
        self.assertEqual(agg0["correlation"]["status_adv"], "undetermined")
        self.assertFalse(agg0["correlation"]["independent_lt_0_5"])
        self.assertEqual(agg0["independent_candidate_count"], 0)
        self.assertEqual(agg0["cluster_mode"], "none")

        # 2) Single family passes -> count=1, single_family
        rng = np.random.default_rng(42)
        d1 = rng.standard_normal(cc.N_DAYS).tolist()
        d2 = rng.standard_normal(cc.N_DAYS).tolist()  # near-zero corr with d1
        r1_sf = _fake_res("CR-SPOTFLOW-XS-V1", selected=[12, 24], discard=None, cum_adv=0.40, cum_sig=0.35, daily_adv=d1, daily_sig=d1)
        agg1 = ce.aggregate_lane_b_candidates(r1_sf, r0_bs)
        self.assertEqual(agg1["independent_candidate_count"], 1)
        self.assertEqual(agg1["cluster_mode"], "single_family")
        self.assertEqual(agg1["representatives"][0]["family"], "CR-SPOTFLOW-XS-V1")

        # 3) Both pass with corr_adv < 0.5 AND corr_sig < 0.5 -> independent_2 (count=2)
        r2_bs = _fake_res("CR-BASIS-XS-V1", selected=[12, 24], discard=None, cum_adv=0.50, cum_sig=0.45, daily_adv=d2, daily_sig=d2)
        agg2 = ce.aggregate_lane_b_candidates(r1_sf, r2_bs)
        self.assertTrue(agg2["correlation"]["independent_lt_0_5"])
        self.assertEqual(agg2["independent_candidate_count"], 2)
        self.assertEqual(agg2["cluster_mode"], "independent_2")

        # 4) Both pass with corr >= 0.5 -> correlated_cluster_1 selecting higher min(cum_net_adv, cum_net_sig)
        r_corr_bs = _fake_res("CR-BASIS-XS-V1", selected=[12, 24], discard=None, cum_adv=0.60, cum_sig=0.55, daily_adv=d1, daily_sig=d1)
        agg_c = ce.aggregate_lane_b_candidates(r1_sf, r_corr_bs)
        self.assertFalse(agg_c["correlation"]["independent_lt_0_5"])
        self.assertEqual(agg_c["independent_candidate_count"], 1)
        self.assertEqual(agg_c["cluster_mode"], "correlated_cluster_1")
        self.assertEqual(agg_c["representatives"][0]["family"], "CR-BASIS-XS-V1")
        self.assertAlmostEqual(agg_c["representatives"][0]["min_cum_net"], 0.55)

        # 5) Both pass with undetermined correlation (zero variance on one) -> correlated_cluster_1
        r_und_bs = _fake_res("CR-BASIS-XS-V1", selected=[12, 24], discard=None, cum_adv=0.25, cum_sig=0.20, daily_adv=z, daily_sig=z)
        agg_u = ce.aggregate_lane_b_candidates(r1_sf, r_und_bs)
        self.assertEqual(agg_u["correlation"]["status_adv"], "undetermined")
        self.assertEqual(agg_u["independent_candidate_count"], 1)
        self.assertEqual(agg_u["cluster_mode"], "correlated_cluster_1")
        self.assertEqual(agg_u["representatives"][0]["family"], "CR-SPOTFLOW-XS-V1")

        # 6) End-to-end CLI validation: valid pair succeeds; duplicate/mismatched family or SHA raises RunInvalid
        root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        tmp_dir = require_within_trading_data(root / "cache/orderblock/test-tmp/cr_agg_cli")
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            sha_now = ce.code_bundle_sha256()
            sf_payload = {
                **r1_sf,
                "prereg_sha256": cc.PREREG_DOCS["CR-SPOTFLOW-XS-V1"][1],
                "code_sha256": sha_now,
            }
            bs_payload = {
                **r2_bs,
                "prereg_sha256": cc.PREREG_DOCS["CR-BASIS-XS-V1"][1],
                "code_sha256": sha_now,
            }
            p_sf = require_within_trading_data(tmp_dir / "sf.json")
            p_bs = require_within_trading_data(tmp_dir / "bs.json")
            p_bad = require_within_trading_data(tmp_dir / "bad.json")
            p_bad_prereg = require_within_trading_data(tmp_dir / "bad_prereg.json")
            p_sf.write_text(json.dumps(sf_payload), encoding="utf-8")
            p_bs.write_text(json.dumps(bs_payload), encoding="utf-8")
            p_bad.write_text(json.dumps({**bs_payload, "code_sha256": "0" * 64}), encoding="utf-8")
            p_bad_prereg.write_text(json.dumps({**bs_payload, "prereg_sha256": "0" * 64}), encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ce._aggregate_cli(["--spotflow-json", str(p_sf), "--basis-json", str(p_bs)])
            self.assertEqual(rc, 0)
            cli_out = json.loads(buf.getvalue())
            self.assertEqual(cli_out["independent_candidate_count"], 2)
            self.assertEqual(cli_out["cluster_mode"], "independent_2")

            # Passing SPOTFLOW twice MUST be rejected!
            with self.assertRaises(cc.RunInvalid):
                ce._aggregate_cli(["--spotflow-json", str(p_sf), "--basis-json", str(p_sf)])
            # Mismatched code_sha256 MUST be rejected!
            with self.assertRaises(cc.RunInvalid):
                ce._aggregate_cli(["--spotflow-json", str(p_sf), "--basis-json", str(p_bad)])
            # Valid code_sha256 with mismatched prereg_sha256 MUST be rejected!
            with self.assertRaises(cc.RunInvalid):
                ce._aggregate_cli(["--spotflow-json", str(p_sf), "--basis-json", str(p_bad_prereg)])
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)


if __name__ == "__main__":
    unittest.main()
