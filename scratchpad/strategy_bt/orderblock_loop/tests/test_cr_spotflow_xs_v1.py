"""Synthetic, causal, path-guard, and accounting tests for CR-SPOTFLOW-XS-V1."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from pathlib import Path
import pickle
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
import cr_spotflow_xs_v1 as sf
from research_paths import require_trading_data_dir, require_within_trading_data


def _make_panel(
    symbol: str,
    *,
    spot_tb_ratio: float = 0.5,
    um_tb_ratio: float = 0.5,
    base_price: float = 100.0,
    drift_per_bar: float = 0.0,
    funding_rate: float = 0.0,
    missing_open_bars: set[int] | None = None,
    incomplete_bars: set[int] | None = None,
    funding_gap_ts: set[int] | None = None,
    funding_missing_mark_ts: set[int] | None = None,
) -> cc.SymbolPanel:
    missing_open_bars = missing_open_bars or set()
    incomplete_bars = incomplete_bars or set()
    funding_gap_ts = funding_gap_ts or set()
    funding_missing_mark_ts = funding_missing_mark_ts or set()

    um_comp = np.ones(cc.N_BARS, dtype=bool)
    sp_comp = np.ones(cc.N_BARS, dtype=bool)
    for b in incomplete_bars:
        um_comp[b] = False
        sp_comp[b] = False
    prices = base_price * np.exp(drift_per_bar * np.arange(cc.N_BARS, dtype=np.float64))
    um_eo = prices.copy()
    sp_eo = prices.copy()
    for b in missing_open_bars:
        um_eo[b] = np.nan
    um_cl = np.where(um_comp, prices, np.nan)
    um_qv = np.full(cc.N_BARS, 1000.0, dtype=np.float64)
    um_tbq = um_qv * um_tb_ratio
    sp_qv = np.full(cc.N_BARS, 1000.0, dtype=np.float64)
    sp_tbq = sp_qv * spot_tb_ratio
    basis = np.where(um_comp & sp_comp, 0.0, np.nan)
    l1_ts = np.array([cc.GRID_MS[i] + 239 * cc.MINUTE_MS for i in range(cc.N_BARS)], dtype=np.int64)
    l1_cl = prices.copy()
    for b in missing_open_bars:
        l1_ts[b] = -1
        l1_cl[b] = np.nan
    um_dlc: dict[int, float] = {}
    sp_dlc: dict[int, float] = {}
    for i in range(cc.N_BARS):
        d = cc.GRID_MS[i] // cc.DAY_MS
        if np.isfinite(prices[i]):
            um_dlc[d] = float(prices[i])
            sp_dlc[d] = float(prices[i])
    # 8h funding grid across TRAIN
    f_ts_list: list[int] = []
    f_ev_list: list[cc.FundingEventRec] = []
    ts = cc.GRID_START_MS
    while ts <= cc.TRAIN_CLOSE_MS:
        if ts in funding_gap_ts:
            f_ev_list.append(cc.FundingEventRec(ts, 0.0, None, coverage_gap=True))
        elif ts in funding_missing_mark_ts:
            f_ev_list.append(cc.FundingEventRec(ts, funding_rate, None, coverage_gap=False))
        else:
            b_idx = min(cc.N_BARS - 1, max(0, (ts - cc.GRID_START_MS) // cc.BAR_MS))
            f_ev_list.append(cc.FundingEventRec(ts, funding_rate, float(prices[b_idx]), coverage_gap=False))
        f_ts_list.append(ts)
        ts += 8 * 3_600_000
    return cc.SymbolPanel(
        symbol=symbol,
        um_complete=um_comp,
        spot_complete=sp_comp,
        um_cum_complete=np.cumsum(um_comp, dtype=np.int32),
        um_exec_open=um_eo,
        spot_exec_open=sp_eo,
        um_open=um_cl.copy(),
        um_high=um_cl.copy(),
        um_low=um_cl.copy(),
        um_close=um_cl,
        spot_open=um_cl.copy(),
        spot_high=um_cl.copy(),
        spot_low=um_cl.copy(),
        spot_close=um_cl.copy(),
        um_qv=um_qv,
        um_tbq=um_tbq,
        spot_qv=sp_qv,
        spot_tbq=sp_tbq,
        basis_4h=basis,
        um_bar_last_1m_ts=l1_ts,
        um_bar_last_1m_close=l1_cl,
        um_day_last_close=um_dlc,
        spot_day_last_close=sp_dlc,
        funding_ts=tuple(f_ts_list),
        funding_events=tuple(f_ev_list),
        cadence_transitions=0,
        mark_fallback_count=0,
        coverage_gap_count=len(funding_gap_ts),
    )


def _make_dataset(n_syms: int = 12, **panel_overrides) -> cc.LoadedTrainData:
    syms = tuple(f"SYM{i:02d}USDT" for i in range(n_syms))
    panels = {}
    for i, s in enumerate(syms):
        kw = dict(panel_overrides.get(s, {}))
        kw.setdefault("spot_tb_ratio", 0.5 + 0.01 * i)
        kw.setdefault("um_tb_ratio", 0.5)
        panels[s] = _make_panel(s, **kw)
    return cc.LoadedTrainData(syms, panels, "0" * 64, 0, 0, 0, 0)


class TestCrSpotflowXsV1(unittest.TestCase):
    def test_prereg_digest_and_path_guards_fail_closed(self) -> None:
        _, sha = cc.verify_prereg_document(sf.FAMILY)
        self.assertEqual(sha, cc.PREREG_DOCS[sf.FAMILY][1])
        with mock.patch.dict(os.environ, {"TRADING_DATA_DIR": "/tmp/invalid_dir"}):
            with self.assertRaises(RuntimeError):
                cc.load_train_data(["BTCUSDT"], max_workers=1)

    def test_disjoint_tie_breaking_when_all_scores_equal(self) -> None:
        scores = {f"SYM{i:02d}USDT": 0.0 for i in range(10)}
        res = ce.select_candidates(scores, reverse_for_basis=False)
        self.assertIsNotNone(res)
        longs, shorts = res
        self.assertEqual(longs, ("SYM00USDT", "SYM01USDT", "SYM02USDT"))
        self.assertEqual(shorts, ("SYM09USDT", "SYM08USDT", "SYM07USDT"))
        self.assertTrue(set(longs).isdisjoint(set(shorts)))

    def test_causal_prefix_invariance_spotflow_signal(self) -> None:
        data1 = _make_dataset(10)
        data2 = _make_dataset(10)
        k = 500
        for s in data2.symbols:
            data2.panels[s].spot_tbq[k + 1 :] = 100.0
            data2.panels[s].um_tbq[k + 1 :] = 900.0
        sig1 = sf.build_spotflow_signals(data1, 12)
        sig2 = sf.build_spotflow_signals(data2, 12)
        for s in data1.symbols:
            np.testing.assert_array_equal(sig1[s][: k + 1], sig2[s][: k + 1])

    def test_deferred_exit_slot_cap_and_no_rank_promotion_on_entry_missing(self) -> None:
        # Cycle 0 enters at bar 180 (sig 179), scheduled exit at 192 (H=12).
        # Cycle 0 longs: SYM11 (missing open at 192 -> defers), SYM07 (missing open at 192 -> defers), SYM06 (exits).
        # At bar 192: open_l = 2 (SYM11, SYM07) -> free_L = 1!
        # Cycle 1 long candidates: [SYM11, SYM10, SYM09]:
        # - SYM11 is already open -> skipped_deferred_overlap (1)
        # - SYM10 gets the sole free_L=1 assignment, has missing open at 192 -> entry_missing (1)
        # - SYM09 exceeds free_L=1 -> skipped_slot_cap (1), NOT promoted even though SYM10 missed!
        data = _make_dataset(
            12,
            SYM11USDT={"missing_open_bars": {192}},
            SYM07USDT={"missing_open_bars": {192}},
            SYM10USDT={"missing_open_bars": {192}},
        )
        sels = {
            0: (("SYM11USDT", "SYM07USDT", "SYM06USDT"), ("SYM00USDT", "SYM01USDT", "SYM02USDT")),
            1: (("SYM11USDT", "SYM10USDT", "SYM09USDT"), ("SYM00USDT", "SYM01USDT", "SYM02USDT")),
        }
        sim = ce._simulate_legs(data, sels, horizon=12, delay=0)
        self.assertEqual(sim["counts"]["skipped_deferred_overlap"], 1)
        self.assertEqual(sim["counts"]["entry_missing"], 1)
        self.assertEqual(sim["counts"]["skipped_slot_cap"], 1)
        self.assertEqual(sim["counts"]["exit_deferred_legs"], 2)
        self.assertLessEqual(sim["max_slot_occupancy"], 1.0 + 1e-12)
        entered_syms_c1 = {lg.symbol for lg in sim["closed"] if lg.cycle_id == 1 and lg.sign == 1}
        self.assertEqual(entered_syms_c1, set())

    def test_end_fail_midnight_funding_reconciliation_and_1m_fallback(self) -> None:
        # With H=12, last_m=686 has e_idx=8412, x_idx=8424 = 2023-11-05T00:00Z (exact UTC midnight!).
        # Set missing opens & incomplete bars from 8424..N_BARS-1 so last complete 4h bar is u=8423,
        # whose close eval_ts = GRID_MS[8423] + BAR_MS = 2023-11-05T00:00Z (DAY_END - 1 midnight!).
        # Thus price exit_day = DAY_END - 2, while funding at t_f == eval_ts == 00:00Z posts to DAY_END - 1!
        h = 12
        last_m = 0
        while cc.WARMUP_BARS - 1 + (last_m + 1) * h + 1 + h < cc.N_BARS:
            last_m += 1
        e_idx = cc.WARMUP_BARS - 1 + last_m * h + 1
        x_idx = e_idx + h
        target_close = cc.GRID_MS[x_idx]  # exact 2023-11-05T00:00:00Z
        self.assertEqual(target_close % cc.DAY_MS, 0)
        missing_tail = set(range(x_idx, cc.N_BARS))
        data = _make_dataset(
            10,
            SYM09USDT={
                "spot_tb_ratio": 0.90,
                "funding_rate": 0.001,
                "missing_open_bars": missing_tail,
                "incomplete_bars": missing_tail,
            },
        )
        sels = {last_m: (("SYM09USDT", "SYM08USDT", "SYM07USDT"), ("SYM00USDT", "SYM01USDT", "SYM02USDT"))}
        sim = ce._simulate_legs(data, sels, horizon=h, delay=0)
        self.assertEqual(sim["counts"]["end_fail"], 1)
        ef_leg = [lg for lg in sim["closed"] if lg.is_end_fail][0]
        self.assertEqual(ef_leg.eval_ts, target_close)
        scored = ce.score_simulation(data, sim, side_cost=cc.BASE_SIDE_COST, include_daily=True)
        for p in cc.POLICIES:
            self.assertAlmostEqual(sum(scored[p]["daily_pnl"]), scored[p]["cum_net"], places=10)
            self.assertEqual(scored[p]["n_completed_cycles"], 0)
            self.assertEqual(scored[p]["n_ce_cycles"], 1)

        # Also test END_FAIL when NO complete 4h bar exists in [entry_idx..L] -> falls back to 1m close
        no_comp = set(range(e_idx, cc.N_BARS))
        data2 = _make_dataset(
            10,
            SYM09USDT={
                "spot_tb_ratio": 0.90,
                "missing_open_bars": set(range(e_idx + 1, cc.N_BARS)),
                "incomplete_bars": no_comp,
            },
        )
        data2.panels["SYM09USDT"].um_bar_last_1m_ts[e_idx] = cc.GRID_MS[e_idx]
        data2.panels["SYM09USDT"].um_bar_last_1m_close[e_idx] = 101.0
        sim2 = ce._simulate_legs(data2, sels, horizon=h, delay=0)
        ef2 = [lg for lg in sim2["closed"] if lg.is_end_fail][0]
        self.assertEqual(ef2.exit_price, 101.0)
        self.assertEqual(ef2.eval_ts, cc.GRID_MS[e_idx] + cc.MINUTE_MS)

    def test_adverse_only_prechecks_missing_mark_and_excludes_whole_cycle(self) -> None:
        # Put a missing mark at exact entry_ts of cycle 0 for SYM09 (even with favorable rate < 0 for long)
        entry_ts_0 = cc.GRID_MS[180]  # 2020-01-31T00:00Z -> exact 8h settlement boundary!
        data = _make_dataset(
            10,
            SYM09USDT={"spot_tb_ratio": 0.9, "funding_rate": -0.001, "funding_missing_mark_ts": {entry_ts_0}},
        )
        sels = {0: (("SYM09USDT", "SYM08USDT", "SYM07USDT"), ("SYM00USDT", "SYM01USDT", "SYM02USDT"))}
        sim = ce._simulate_legs(data, sels, horizon=12, delay=0)
        scored = ce.score_simulation(data, sim, side_cost=cc.BASE_SIDE_COST, include_daily=True)
        # adverse_only inspects [entry_ts, exit_ts] -> MUST mark funding_unscorable and exclude ALL 6 legs!
        self.assertEqual(scored["adverse_only"]["funding_unscorable_legs"], 1)
        self.assertEqual(scored["adverse_only"]["excluded_sibling_legs"], 5)
        self.assertEqual(scored["adverse_only"]["n_ce_cycles"], 0)
        self.assertEqual(scored["adverse_only"]["cum_net"], 0.0)
        self.assertEqual(sum(scored["adverse_only"]["daily_pnl"]), 0.0)
        # signed_strict inspects (entry_ts, exit_ts] -> entry boundary excluded, cycle 0 is fully scored!
        self.assertEqual(scored["signed_strict"]["funding_unscorable_legs"], 0)
        self.assertEqual(scored["signed_strict"]["n_ce_cycles"], 1)

    def test_nulls_determinism_and_bootstrap_degenerate(self) -> None:
        data = _make_dataset(10)
        sig = sf.build_spotflow_signals(data, 6)
        # Check circular shift exact formula & missing preservation on small synthetic run
        res1 = ce.run_null_tests(data, sig, horizon=48, reverse_for_basis=False, seed=cc.SEED)
        res2 = ce.run_null_tests(data, sig, horizon=48, reverse_for_basis=False, seed=cc.SEED)
        self.assertEqual(res1["random_entry"]["valid"], 200)
        self.assertEqual(res1["circular_shift"]["valid"], 1000)
        self.assertEqual(res1, res2)
        # Degenerate bootstrap (including floating-point [0.1, 0.1, 0.1]!)
        self.assertEqual(ce.moving_block_bootstrap_p([0.01]), (1.0, 1.0))
        self.assertEqual(ce.moving_block_bootstrap_p([0.01, 0.01, 0.01]), (1.0, 1.0))
        self.assertEqual(ce.moving_block_bootstrap_p([0.1, 0.1, 0.1]), (1.0, 1.0))
        # Unsorted data.symbols must yield identical nulls to sorted symbols
        unsorted_data = cc.LoadedTrainData(
            tuple(reversed(data.symbols)), data.panels, data.input_fingerprint_sha256, 0, 0, 0, 0
        )
        res_unsorted = ce.run_null_tests(unsorted_data, sig, horizon=48, reverse_for_basis=False, seed=cc.SEED)
        self.assertEqual(res1, res_unsorted)
        # Strong positive signal beats 250k min p < 8.06e-6
        rng = np.random.default_rng(7)
        strong = (0.05 + 0.005 * rng.standard_normal(200)).tolist()
        pn, pb = ce.moving_block_bootstrap_p(strong, reps=250_000, seed=cc.SEED)
        self.assertLess(pn, 8.06e-6)
        self.assertLess(pb, 8.06e-6)

    def test_no_out_of_window_volume_cancellation_and_run_invalid_ledger(self) -> None:
        # Huge bar-0 volume must NOT erase small positive window volume at bar 179
        data = _make_dataset(10)
        p = data.panels["SYM00USDT"]
        p.spot_qv[:] = 1.0
        p.spot_tbq[:] = 0.75  # I_spot = +0.5
        p.um_qv[:] = 1.0
        p.um_tbq[:] = 0.50    # I_um = 0.0 -> D = +0.5
        p.spot_qv[0] = 1e20
        p.spot_tbq[0] = 0.5e20
        sig = sf.build_spotflow_signals(data, 6)
        self.assertAlmostEqual(float(sig["SYM00USDT"][179]), 0.5, places=12)

        # _make_run_invalid_result encodes exact 12 rows x 11 columns with discard=X5 and opened_file_count
        inv = ce._make_run_invalid_result(
            sf.FAMILY, "synthetic qa error", cc.N_EFF_DEFAULT,
            opened_file_count=7, input_fingerprint_sha256="a" * 64,
        )
        self.assertEqual(inv["discard"], "X5")
        self.assertEqual(inv["opened_file_count"], 7)
        self.assertEqual(inv["input_fingerprint_sha256"], "a" * 64)
        raw = ce.encode_ledger_rows(inv, code_sha=ce.code_bundle_sha256(), prereg_sha=cc.PREREG_DOCS[sf.FAMILY][1])
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8"))))
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(len(r) == 11 for r in rows))
        m0 = json.loads(rows[0][8])
        self.assertEqual(m0["opened_file_count"], 7)
        self.assertEqual(m0["input_fingerprint_sha256"], "a" * 64)

    def test_locked_family_dispatch_and_atomic_ledger_rollback(self) -> None:
        # Family specs are internally bound; callers cannot override gates or pass unknown families
        fn_sf, rev_sf, po_sf = ce._resolve_approved_family_spec("CR-SPOTFLOW-XS-V1")
        self.assertIs(fn_sf, sf.build_spotflow_signals)
        self.assertEqual((rev_sf, po_sf), (False, False))
        fn_bs, rev_bs, po_bs = ce._resolve_approved_family_spec("CR-BASIS-XS-V1")
        self.assertEqual((rev_bs, po_bs), (True, True))
        self.assertTrue(callable(fn_bs))
        with self.assertRaises(cc.RunInvalid):
            ce._resolve_approved_family_spec("CR-UNKNOWN-V1")
        with self.assertRaises(TypeError):
            ce.execute_approved_family(  # type: ignore[call-arg]
                "CR-BASIS-XS-V1",
                require_price_only_gate=False,
                code_sha="0" * 64,
                static_approved=True,
                code_approved=True,
            )

        # Partial ledger write failure MUST ftruncate fixture ledger back to exact pre-write bytes
        root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        tmp_dir = require_within_trading_data(root / "cache/orderblock/test-tmp/cr_ledger_rollback")
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            fixture_ledger = require_within_trading_data(tmp_dir / "fixture_trials.csv")
            initial = b"header_row_1\nexisting_row_2\n"
            fixture_ledger.write_bytes(initial)
            fd = os.open(fixture_ledger, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW)
            try:
                real_write = os.write
                calls = {"n": 0}

                def _fail_second_write(f: int, buf: memoryview | bytes) -> int:
                    calls["n"] += 1
                    if calls["n"] == 1:
                        return real_write(f, bytes(buf[:10]))
                    raise OSError("simulated ENOSPC mid-batch")

                with mock.patch.object(os, "write", side_effect=_fail_second_write):
                    with self.assertRaises(OSError):
                        ce._append_ledger_atomic(fd, b"0123456789abcdefghijklmnopqrstuvwxyz\n")
                self.assertEqual(fixture_ledger.read_bytes(), initial)

                # If ftruncate ALSO fails during rollback, MUST raise loud RuntimeError (never swallow!)
                calls["n"] = 0
                with mock.patch.object(os, "write", side_effect=_fail_second_write), \
                     mock.patch.object(os, "ftruncate", side_effect=OSError("disk dead")):
                    with self.assertRaises(RuntimeError) as ctx_rb:
                        ce._append_ledger_atomic(fd, b"0123456789abcdefghijklmnopqrstuvwxyz\n")
                self.assertIn("LEDGER_ROLLBACK_FAILED", str(ctx_rb.exception))

                # If rollback fsync fails after ftruncate, MUST ALSO raise loud RuntimeError!
                calls["n"] = 0
                with mock.patch.object(os, "write", side_effect=_fail_second_write), \
                     mock.patch.object(os, "fsync", side_effect=OSError("fsync failed")):
                    with self.assertRaises(RuntimeError) as ctx_fs:
                        ce._append_ledger_atomic(fd, b"0123456789abcdefghijklmnopqrstuvwxyz\n")
                self.assertIn("LEDGER_ROLLBACK_FAILED", str(ctx_fs.exception))
            finally:
                os.close(fd)

            # Verify BOTH out_path.unlink() failure paths in execute_approved_family raise RESULT_CLEANUP_FAILED
            runs_dir = require_within_trading_data(tmp_dir / "cache/orderblock/runs")
            runs_dir.mkdir(parents=True, exist_ok=True)
            sha_now = ce.code_bundle_sha256()
            fake_res = ce._make_run_invalid_result(sf.FAMILY, "synth", cc.N_EFF_DEFAULT)
            for scenario in ("json_write_fail", "ledger_commit_fail"):
                marker_p = runs_dir / f".{sf.FAMILY}.attempted"
                out_p = runs_dir / f"{sf.FAMILY}-{sha_now[:8]}-result.json"
                for p in (marker_p, out_p):
                    if p.exists():
                        p.unlink()
                lpath = require_within_trading_data(tmp_dir / f"l_{scenario}.csv")
                lpath.write_bytes(b"hdr\n")
                lfd = os.open(lpath, os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW)
                real_unlink = Path.unlink

                def _fail_out_unlink(self_p: Path, *a: object, **kw: object) -> None:
                    if self_p == out_p:
                        raise OSError("unlink blocked")
                    return real_unlink(self_p, *a, **kw)

                patches = [
                    mock.patch.object(ce, "require_trading_data_dir", return_value=tmp_dir),
                    mock.patch.object(ce, "require_within_trading_data", side_effect=lambda p: Path(p)),
                    mock.patch("ledger_writer_lock.open_locked_append_fd", return_value=lfd),
                    mock.patch.object(ce, "load_train_data", side_effect=cc.RunInvalid("synth")),
                    mock.patch.object(ce, "_make_run_invalid_result", return_value=fake_res),
                    mock.patch.object(Path, "unlink", _fail_out_unlink),
                ]
                if scenario == "json_write_fail":
                    patches.append(mock.patch.object(ce, "_write_all", side_effect=OSError("json write fail")))
                else:
                    patches.append(mock.patch.object(ce, "_append_ledger_atomic", side_effect=OSError("ledger fail")))
                with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
                    with self.assertRaises(RuntimeError) as ctx_cl:
                        ce.execute_approved_family(
                            sf.FAMILY, code_sha=sha_now, static_approved=True, code_approved=True, max_workers=1
                        )
                self.assertIn("RESULT_CLEANUP_FAILED", str(ctx_cl.exception))
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)

        # Reject non-hex 64-char digests (e.g. "z"*64) in _compute_input_fingerprint
        cnt_bad, sha_bad, st_bad = cc._compute_input_fingerprint([("x/2020-01.parquet", 10, "z" * 64)])
        self.assertEqual((cnt_bad, sha_bad, st_bad), (1, None, "incomplete_read_error"))

        # RunInvalid preserves fp_entries, opened_file_count, status, and fingerprint across pickle
        err = cc.RunInvalid("bad schema", fp_entries=[("a/2020-01.parquet", 123, "c" * 64)])
        err2 = pickle.loads(pickle.dumps(err))
        self.assertEqual(str(err2), "bad schema")
        self.assertEqual(err2.opened_file_count, 1)
        self.assertEqual(err2.input_fingerprint_status, "partial_qa_failed")
        self.assertIsNotNone(err2.input_fingerprint_sha256)
        self.assertEqual(err2.input_fingerprint_sha256, err.input_fingerprint_sha256)

        # Post-open stream.read() OSError records opened file with incomplete_read_error status (not complete hash!)
        tmp_io = require_within_trading_data(root / "cache/orderblock/test-tmp/cr_post_open_err")
        if tmp_io.exists():
            shutil.rmtree(tmp_io)
        tmp_io.mkdir(parents=True, exist_ok=True)
        try:
            dummy = require_within_trading_data(tmp_io / "2020-01.parquet")
            dummy.write_bytes(b"abc")
            fp_acc: list[list[object]] = []

            class _FailingStream:
                def __enter__(self) -> "_FailingStream":
                    return self
                def __exit__(self, *a: object) -> None:
                    pass
                def read(self) -> bytes:
                    raise OSError("EIO after open")

            def _fake_fdopen(fd_num: int, mode: str = "r") -> _FailingStream:
                os.close(fd_num)
                return _FailingStream()

            with mock.patch.object(os, "fdopen", side_effect=_fake_fdopen):
                with self.assertRaises(cc.RunInvalid) as ctx_io:
                    cc._read_bytes_and_sha256(dummy, "rel/2020-01.parquet", fp_acc)
            self.assertEqual(ctx_io.exception.opened_file_count, 1)
            self.assertEqual(ctx_io.exception.input_fingerprint_status, "incomplete_read_error")
            self.assertIsNone(ctx_io.exception.input_fingerprint_sha256)
        finally:
            if tmp_io.exists():
                shutil.rmtree(tmp_io)

    def test_multiprocess_qa_failure_preserves_opened_files_and_fingerprint(self) -> None:
        root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        tmp_dir = require_within_trading_data(root / "cache/orderblock/test-tmp/cr_mp_fp")
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir)
        try:
            sym_dir = tmp_dir / "external/crypto/binance"
            for sym in ("AAAUSDT", "BBBUSDT"):
                for ds in ("um_klines_1m", "spot_klines_1m", "um_fundingRate", "um_markPriceKlines_1m"):
                    (sym_dir / ds / sym).mkdir(parents=True, exist_ok=True)
            base_slot = cc.TRAIN_CLOSE_MS - cc.BAR_MS
            ot = [base_slot + m * cc.MINUTE_MS for m in range(240)]
            good_tbl = pa.table({
                "open_time": pa.array(ot, type=pa.int64()),
                "open": pa.array([100.0] * 240), "high": pa.array([101.0] * 240),
                "low": pa.array([99.0] * 240), "close": pa.array([100.0] * 240),
                "quote_volume": pa.array([1000.0] * 240), "taker_buy_quote_volume": pa.array([500.0] * 240),
            })
            f_tbl = pa.table({
                "calc_time": pa.array([cc.TRAIN_CLOSE_MS], type=pa.int64()),
                "last_funding_rate": pa.array([0.0001], type=pa.float64()),
                "funding_interval_hours": pa.array([8], type=pa.int64()),
            })
            # AAAUSDT is completely valid (4 files opened: um, spot, funding, mark)
            pq.write_table(good_tbl, sym_dir / "um_klines_1m/AAAUSDT/2023-11.parquet")
            pq.write_table(good_tbl, sym_dir / "spot_klines_1m/AAAUSDT/2023-11.parquet")
            pq.write_table(f_tbl, sym_dir / "um_fundingRate/AAAUSDT/2023-11.parquet")
            pq.write_table(good_tbl.select(["open_time", "close"]), sym_dir / "um_markPriceKlines_1m/AAAUSDT/2023-11.parquet")
            # BBBUSDT has string open_time in um_klines_1m (1 file opened before failing QA)
            bad_tbl = pa.table({
                "open_time": pa.array([str(base_slot)], type=pa.string()),
                "open": pa.array([100.0]), "high": pa.array([101.0]),
                "low": pa.array([99.0]), "close": pa.array([100.0]),
                "quote_volume": pa.array([1000.0]), "taker_buy_quote_volume": pa.array([500.0]),
            })
            pq.write_table(bad_tbl, sym_dir / "um_klines_1m/BBBUSDT/2023-11.parquet")
            pq.write_table(good_tbl, sym_dir / "spot_klines_1m/BBBUSDT/2023-11.parquet")

            # Use real ProcessPoolExecutor(max_workers=2) by calling load_train_data with root patched via env
            # Wait: require_trading_data_dir enforces canonical TRADING_DATA_DIR, so pass relative dir via _load_one_symbol
            # Also verify pre-grid month file (< 2020-01) with off-minute ms open_time is NOT opened
            pre_grid_tbl = pa.table({
                "open_time": pa.array([1512367221820], type=pa.int64()),
                "open": pa.array([100.0]), "high": pa.array([101.0]),
                "low": pa.array([99.0]), "close": pa.array([100.0]),
                "quote_volume": pa.array([1000.0]), "taker_buy_quote_volume": pa.array([500.0]),
            })
            pq.write_table(pre_grid_tbl, sym_dir / "spot_klines_1m/AAAUSDT/2017-12.parquet")

            with mock.patch.object(cc, "require_trading_data_dir", return_value=tmp_dir), \
                 mock.patch.object(cc, "require_within_trading_data", side_effect=lambda p: Path(p)):
                d_aaa = cc.load_train_data(["AAAUSDT"], max_workers=1)
                self.assertEqual(d_aaa.opened_file_count, 4)  # 2017-12.parquet NOT opened!
                with self.assertRaises(cc.RunInvalid) as ctx_seq:
                    cc.load_train_data(["AAAUSDT", "BBBUSDT"], max_workers=1)
                self.assertEqual(ctx_seq.exception.opened_file_count, 5)
                self.assertEqual(ctx_seq.exception.input_fingerprint_status, "partial_qa_failed")
                self.assertIsNotNone(ctx_seq.exception.input_fingerprint_sha256)
                self.assertEqual(len(ctx_seq.exception.input_fingerprint_sha256), 64)
                with self.assertRaises(cc.RunInvalid) as ctx_mp:
                    cc.load_train_data(["AAAUSDT", "BBBUSDT"], max_workers=2)
                self.assertEqual(ctx_mp.exception.opened_file_count, 5)
                self.assertEqual(ctx_mp.exception.input_fingerprint_sha256, ctx_seq.exception.input_fingerprint_sha256)

            # Mark path guard RuntimeError AFTER opening um/spot/funding MUST convert to RunInvalid
            # preserving all 3 already-opened files, exact PREREG-serialized SHA-256, and JSON/ledger status!
            def _reject_mark(p: Path) -> Path:
                if "um_markPriceKlines_1m" in str(p):
                    raise RuntimeError("symlink escape in mark dir")
                return Path(p)

            with mock.patch.object(cc, "require_trading_data_dir", return_value=tmp_dir), \
                 mock.patch.object(cc, "require_within_trading_data", side_effect=_reject_mark):
                with self.assertRaises(cc.RunInvalid) as ctx_pg:
                    cc.load_train_data(["AAAUSDT"], max_workers=1)
                expected_rels = sorted([
                    "external/crypto/binance/spot_klines_1m/AAAUSDT/2023-11.parquet",
                    "external/crypto/binance/um_fundingRate/AAAUSDT/2023-11.parquet",
                    "external/crypto/binance/um_klines_1m/AAAUSDT/2023-11.parquet",
                ])
                actual_rels = sorted(e[0] for e in ctx_pg.exception.fp_entries)
                self.assertEqual(actual_rels, expected_rels)
                indep_entries = []
                for rel in expected_rels:
                    b = (tmp_dir / rel).read_bytes()
                    indep_entries.append([rel, len(b), hashlib.sha256(b).hexdigest()])
                indep_sha = hashlib.sha256(
                    json.dumps(indep_entries, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
                ).hexdigest()
                self.assertEqual(ctx_pg.exception.opened_file_count, 3)
                self.assertEqual(ctx_pg.exception.input_fingerprint_status, "partial_qa_failed")
                self.assertEqual(ctx_pg.exception.input_fingerprint_sha256, indep_sha)
                inv_res = ce._make_run_invalid_result(
                    sf.FAMILY,
                    str(ctx_pg.exception),
                    cc.N_EFF_DEFAULT,
                    opened_file_count=ctx_pg.exception.opened_file_count,
                    input_fingerprint_sha256=ctx_pg.exception.input_fingerprint_sha256,
                    input_fingerprint_status=ctx_pg.exception.input_fingerprint_status,
                )
                self.assertEqual(inv_res["opened_file_count"], 3)
                self.assertEqual(inv_res["input_fingerprint_status"], "partial_qa_failed")
                self.assertEqual(inv_res["input_fingerprint_sha256"], indep_sha)
                l_raw = ce.encode_ledger_rows(
                    inv_res, code_sha=ce.code_bundle_sha256(), prereg_sha=cc.PREREG_DOCS[sf.FAMILY][1]
                )
                l_rows = list(csv.reader(io.StringIO(l_raw.decode("utf-8"))))
                m_row = json.loads(l_rows[0][8])
                self.assertEqual(m_row["opened_file_count"], 3)
                self.assertEqual(m_row["input_fingerprint_status"], "partial_qa_failed")
                self.assertEqual(m_row["input_fingerprint_sha256"], indep_sha)
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)

    def test_ledger_11_columns_and_post_cutoff_and_intrabar_isolation(self) -> None:
        root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        tmp_dir = require_within_trading_data(root / "cache/orderblock/test-tmp/cr_spotflow_iso")
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir)
        try:
            # Build 10-symbol synthetic 2023-10 + 2023-11 parquet fixture spanning 204 complete 4h bars
            # ending at TRAIN_CLOSE_MS (enough for WARMUP=180 + >=1 completed H=12 cycle!), plus post-cutoff rows.
            syms = tuple(f"SYM{i:02d}USDT" for i in range(10))
            sym_dir = tmp_dir / "external/crypto/binance"
            for sym in syms:
                for ds in ("um_klines_1m", "spot_klines_1m", "um_fundingRate", "um_markPriceKlines_1m"):
                    (sym_dir / ds / sym).mkdir(parents=True, exist_ok=True)
            n_pre_bars = 204
            start_ms = cc.TRAIN_CLOSE_MS - n_pre_bars * cc.BAR_MS
            oct_end_ms = 1698796800000  # 2023-11-01T00:00:00Z
            pre_ot = np.arange(start_ms, cc.TRAIN_CLOSE_MS, cc.MINUTE_MS, dtype=np.int64)
            oct_ot = pre_ot[pre_ot < oct_end_ms]
            nov_pre_ot = pre_ot[pre_ot >= oct_end_ms]
            nov_post_ot = np.arange(cc.TRAIN_CLOSE_MS, cc.TRAIN_CLOSE_MS + 10 * cc.MINUTE_MS, cc.MINUTE_MS, dtype=np.int64)
            nov_all_ot = np.concatenate([nov_pre_ot, nov_post_ot])

            def _write_klines(path: Path, ot_arr: np.ndarray, price_arr: np.ndarray, tb_ratio: float) -> None:
                n = len(ot_arr)
                qv = np.full(n, 1000.0, dtype=np.float64)
                tbl = pa.table({
                    "open_time": pa.array(ot_arr, type=pa.int64()),
                    "open": pa.array(price_arr, type=pa.float64()),
                    "high": pa.array(price_arr + 1.0, type=pa.float64()),
                    "low": pa.array(price_arr - 1.0, type=pa.float64()),
                    "close": pa.array(price_arr, type=pa.float64()),
                    "quote_volume": pa.array(qv, type=pa.float64()),
                    "taker_buy_quote_volume": pa.array(qv * tb_ratio, type=pa.float64()),
                })
                pq.write_table(tbl, path)

            def _write_fixture(post_price: float, post_rate: float, mutate_intrabar_m1: bool) -> None:
                for i, sym in enumerate(syms):
                    um_px_oct = np.full(len(oct_ot), 100.0 + 0.2 * i, dtype=np.float64)
                    sp_px_oct = np.full(len(oct_ot), 100.0, dtype=np.float64)
                    _write_klines(sym_dir / "um_klines_1m" / sym / "2023-10.parquet", oct_ot, um_px_oct, 0.5)
                    _write_klines(sym_dir / "spot_klines_1m" / sym / "2023-10.parquet", oct_ot, sp_px_oct, 0.5 + 0.02 * i)
                    pq.write_table(
                        pa.table({"open_time": pa.array(oct_ot, type=pa.int64()), "close": pa.array(um_px_oct)}),
                        sym_dir / "um_markPriceKlines_1m" / sym / "2023-10.parquet",
                    )

                    ot_nov = nov_all_ot
                    if mutate_intrabar_m1 and sym == syms[0]:
                        # Mutate m=1..239 of slot 8424 (actual H=12 cycle exit slot for SYM00USDT!)
                        exit_bar_start = cc.GRID_MS[8424]
                        ot_nov = ot_nov[~((ot_nov > exit_bar_start) & (ot_nov < exit_bar_start + cc.BAR_MS))]
                    um_px_nov = np.where(ot_nov < cc.TRAIN_CLOSE_MS, 100.0 + 0.2 * i, post_price)
                    sp_px_nov = np.where(ot_nov < cc.TRAIN_CLOSE_MS, 100.0, post_price)
                    _write_klines(sym_dir / "um_klines_1m" / sym / "2023-11.parquet", ot_nov, um_px_nov, 0.5)
                    _write_klines(sym_dir / "spot_klines_1m" / sym / "2023-11.parquet", ot_nov, sp_px_nov, 0.5 + 0.02 * i)
                    pq.write_table(
                        pa.table({"open_time": pa.array(ot_nov, type=pa.int64()), "close": pa.array(um_px_nov)}),
                        sym_dir / "um_markPriceKlines_1m" / sym / "2023-11.parquet",
                    )

                    # 8h funding events across 2023-10 and 2023-11 (+1 post-cutoff row in 2023-11)
                    f_all = np.arange(
                        ((start_ms + 8 * 3_600_000 - 1) // (8 * 3_600_000)) * (8 * 3_600_000),
                        cc.TRAIN_CLOSE_MS + 1,
                        8 * 3_600_000,
                        dtype=np.int64,
                    )
                    f_oct = f_all[f_all < oct_end_ms]
                    f_nov_pre = f_all[f_all >= oct_end_ms]
                    f_nov = np.concatenate([f_nov_pre, np.array([cc.TRAIN_CLOSE_MS + 8 * 3_600_000], dtype=np.int64)])
                    r_nov = np.array([0.0001] * len(f_nov_pre) + [post_rate], dtype=np.float64)
                    pq.write_table(pa.table({
                        "calc_time": pa.array(f_oct, type=pa.int64()),
                        "last_funding_rate": pa.array([0.0001] * len(f_oct), type=pa.float64()),
                        "funding_interval_hours": pa.array([8] * len(f_oct), type=pa.int64()),
                    }), sym_dir / "um_fundingRate" / sym / "2023-10.parquet")
                    pq.write_table(pa.table({
                        "calc_time": pa.array(f_nov, type=pa.int64()),
                        "last_funding_rate": pa.array(r_nov, type=pa.float64()),
                        "funding_interval_hours": pa.array([8] * len(f_nov), type=pa.int64()),
                    }), sym_dir / "um_fundingRate" / sym / "2023-11.parquet")

            with mock.patch.object(cc, "require_trading_data_dir", return_value=tmp_dir), \
                 mock.patch.object(cc, "require_within_trading_data", side_effect=lambda p: Path(p)):
                _write_fixture(100.0, 0.0003, False)
                d1 = cc.load_train_data(syms, max_workers=1)
                _write_fixture(999.0, 0.5, False)
                d2 = cc.load_train_data(syms, max_workers=1)
                # 1) Raw file fingerprint MUST change when post-cutoff rows are mutated
                self.assertNotEqual(d1.input_fingerprint_sha256, d2.input_fingerprint_sha256)
                # 2) ALL aggregated TRAIN 4h OHLC, volumes, basis, and funding events MUST be bit-identical
                for sym in syms:
                    p1, p2 = d1.panels[sym], d2.panels[sym]
                    np.testing.assert_array_equal(p1.um_exec_open, p2.um_exec_open)
                    np.testing.assert_array_equal(p1.spot_exec_open, p2.spot_exec_open)
                    np.testing.assert_array_equal(p1.um_complete, p2.um_complete)
                    np.testing.assert_array_equal(p1.spot_complete, p2.spot_complete)
                    np.testing.assert_array_equal(p1.um_open, p2.um_open)
                    np.testing.assert_array_equal(p1.um_high, p2.um_high)
                    np.testing.assert_array_equal(p1.um_low, p2.um_low)
                    np.testing.assert_array_equal(p1.um_close, p2.um_close)
                    np.testing.assert_array_equal(p1.spot_open, p2.spot_open)
                    np.testing.assert_array_equal(p1.spot_high, p2.spot_high)
                    np.testing.assert_array_equal(p1.spot_low, p2.spot_low)
                    np.testing.assert_array_equal(p1.spot_close, p2.spot_close)
                    np.testing.assert_array_equal(p1.um_qv, p2.um_qv)
                    np.testing.assert_array_equal(p1.um_tbq, p2.um_tbq)
                    np.testing.assert_array_equal(p1.spot_qv, p2.spot_qv)
                    np.testing.assert_array_equal(p1.spot_tbq, p2.spot_tbq)
                    np.testing.assert_array_equal(p1.basis_4h, p2.basis_4h)
                    self.assertEqual(p1.funding_events, p2.funding_events)
                    # Verify complete 4h bar OHLC values (high=max, low=min)
                    self.assertAlmostEqual(float(p1.um_high[-1]), float(p1.um_open[-1]) + 1.0)
                    self.assertAlmostEqual(float(p1.um_low[-1]), float(p1.um_open[-1]) - 1.0)
                # 3) BOTH families' signals MUST be bit-identical
                sf_sig1, sf_sig2 = sf.build_spotflow_signals(d1, 6), sf.build_spotflow_signals(d2, 6)
                bs_sig1, bs_sig2 = bs.build_basis_signals(d1, 6), bs.build_basis_signals(d2, 6)
                for sym in syms:
                    np.testing.assert_array_equal(sf_sig1[sym], sf_sig2[sym])
                    np.testing.assert_array_equal(bs_sig1[sym], bs_sig2[sym])
                # 4) Exact leg-level simulated fills (entry/exit timestamps, prices, symbols) MUST be identical!
                sf_sels1 = ce.build_selections_from_matrix(sf_sig1, syms, horizon=12, delay=0, reverse_for_basis=False)
                sf_sels2 = ce.build_selections_from_matrix(sf_sig2, syms, horizon=12, delay=0, reverse_for_basis=False)
                bs_sels1 = ce.build_selections_from_matrix(bs_sig1, syms, horizon=12, delay=0, reverse_for_basis=True)
                bs_sels2 = ce.build_selections_from_matrix(bs_sig2, syms, horizon=12, delay=0, reverse_for_basis=True)
                sf_sim1 = ce._simulate_legs(d1, sf_sels1, horizon=12, delay=0)
                sf_sim2 = ce._simulate_legs(d2, sf_sels2, horizon=12, delay=0)
                bs_sim1 = ce._simulate_legs(d1, bs_sels1, horizon=12, delay=0)
                bs_sim2 = ce._simulate_legs(d2, bs_sels2, horizon=12, delay=0)
                self.assertGreaterEqual(len(sf_sim1["closed"]), 6)
                self.assertGreaterEqual(len(bs_sim1["closed"]), 6)
                self.assertEqual(sf_sim1["closed"], sf_sim2["closed"])
                self.assertEqual(bs_sim1["closed"], bs_sim2["closed"])
                # 5) End-to-end performance metrics for BOTH families MUST be identical
                sf_res1 = sf.run_family(d1, run_nulls_on_x3_pass=False)
                sf_res2 = sf.run_family(d2, run_nulls_on_x3_pass=False)
                bs_res1 = bs.run_family(d1, run_nulls_on_x3_pass=False)
                bs_res2 = bs.run_family(d2, run_nulls_on_x3_pass=False)
                self.assertGreaterEqual(sf_res1["rows"][0]["base"]["adverse_only"]["n_completed_cycles"], 1)
                self.assertGreaterEqual(bs_res1["rows"][0]["base"]["adverse_only"]["n_completed_cycles"], 1)
                self.assertEqual(sf_res1["rows"], sf_res2["rows"])
                self.assertEqual(sf_res1["discard"], sf_res2["discard"])
                self.assertEqual(bs_res1["rows"], bs_res2["rows"])
                self.assertEqual(bs_res1["discard"], bs_res2["discard"])
                # 6) Intrabar m=1..239 deletion on ACTUAL exit slot 8424 keeps m=0 exec_open & fill invariant
                # while clearing ALL 4h UM & Spot OHLC fields at slot 8424!
                _write_fixture(100.0, 0.0003, True)
                d3 = cc.load_train_data(syms, max_workers=1)
                mut_slot = 8424
                p0_d1, p0_d3 = d1.panels[syms[0]], d3.panels[syms[0]]
                self.assertEqual(p0_d1.um_exec_open[mut_slot], p0_d3.um_exec_open[mut_slot])
                self.assertEqual(p0_d1.spot_exec_open[mut_slot], p0_d3.spot_exec_open[mut_slot])
                self.assertFalse(bool(p0_d3.um_complete[mut_slot]))
                self.assertFalse(bool(p0_d3.spot_complete[mut_slot]))
                for arr in (
                    p0_d3.um_open, p0_d3.um_high, p0_d3.um_low, p0_d3.um_close,
                    p0_d3.spot_open, p0_d3.spot_high, p0_d3.spot_low, p0_d3.spot_close,
                ):
                    self.assertTrue(np.isnan(arr[mut_slot]))
                # Verify SYM00USDT actually exited at mut_slot=8424 in BOTH d1 and d3 with identical leg details!
                sf_sim3 = ce._simulate_legs(d3, sf_sels1, horizon=12, delay=0)
                sym0_legs_1 = [lg for lg in sf_sim1["closed"] if lg.symbol == syms[0] and lg.actual_exit_idx == mut_slot]
                sym0_legs_3 = [lg for lg in sf_sim3["closed"] if lg.symbol == syms[0] and lg.actual_exit_idx == mut_slot]
                self.assertEqual(len(sym0_legs_1), 1)
                self.assertEqual(sym0_legs_1, sym0_legs_3)
                self.assertEqual(sf_sim1["closed"], sf_sim3["closed"])
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir)

        # Ledger 11-column encoding check (including opened_file_count)
        data = _make_dataset(10)
        res = sf.run_family(data, run_nulls_on_x3_pass=False)
        raw = ce.encode_ledger_rows(res, code_sha=ce.code_bundle_sha256(), prereg_sha=cc.PREREG_DOCS[sf.FAMILY][1])
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8"))))
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(len(r) == 11 for r in rows))
        self.assertIn("opened_file_count", json.loads(rows[0][8]))


if __name__ == "__main__":
    unittest.main()
