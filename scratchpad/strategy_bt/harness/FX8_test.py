"""FX8 regression suite for all SA8 BA5 & BA6 MAJOR and MINOR findings.

Offline only: 0 real AWS calls, 0 paid APIs, 0 holdout/sealed data reads,
0 new research denominator trials.
"""
from datetime import date
from io import BytesIO
import json
import math
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

import ba5_common
import ba5_launch
import ba5_teardown
import ba5_test
import ba5_worker
import ba6_effective_trials
import ba6_gates
import ba6_ingest
import ba6_report
import ba6_surface
import ba6_test


BAR_FIELDS = (
    "open", "close", "high", "low", "volume", "qvol",
    "funding", "settle0", "settle8", "settle16", "active", "exit",
)


def _valid_panel_parquet(days, *, extra_cols=None, stats=True):
    n = len(days)
    data = {
        "date": pa.array(days, type=pa.date32()),
        "symbol": pa.array(["BTCUSDT"] * n, type=pa.string()),
        "open": pa.array([100.0] * n, type=pa.float64()),
        "close": pa.array([101.0] * n, type=pa.float64()),
        "high": pa.array([102.0] * n, type=pa.float64()),
        "low": pa.array([99.0] * n, type=pa.float64()),
        "volume": pa.array([1000.0] * n, type=pa.float64()),
        "qvol": pa.array([100000.0] * n, type=pa.float64()),
        "funding": pa.array([0.0] * n, type=pa.float64()),
        "settle0": pa.array([0.0] * n, type=pa.float64()),
        "settle8": pa.array([0.0] * n, type=pa.float64()),
        "settle16": pa.array([0.0] * n, type=pa.float64()),
        "active": pa.array([1] * n, type=pa.int64()),
        "exit": pa.array([0] * n, type=pa.int64()),
    }
    if extra_cols:
        data.update(extra_cols)
    buf = BytesIO()
    pq.write_table(pa.table(data), buf, compression="zstd", write_statistics=stats, row_group_size=1)
    return buf.getvalue()


def _consistent_returns(n_obs=120, target_sharpe=3.0, ann=365):
    """Build deterministic daily returns matching target_sharpe exactly."""
    pattern = np.array([1.0 if i % 3 else -0.5 for i in range(n_obs)], dtype=float)
    z = (pattern - pattern.mean()) / pattern.std(ddof=1)
    # Choose small daily std so all returns > -1
    sd = 0.005
    mu = (target_sharpe / math.sqrt(ann)) * sd
    r = mu + z * sd
    assert (r > -1.0).all()
    z_act = (r - r.mean()) / r.std(ddof=1)
    return (
        r.tolist(),
        float(math.sqrt(ann) * r.mean() / r.std(ddof=1)),
        float((z_act ** 3).mean()),
        float((z_act ** 4).mean() - 3.0),
    )


def _fx8_ba6_row(slot, mode, cost=1, lag=1, plugin="example", p_val=1 / 1001, sharpe=3.0):
    core = dict(
        interface_version=ba6_ingest.VERSION,
        market="coin",
        plugin=plugin,
        params={"slot": slot},
        lag=lag,
        cost_mult=float(cost),
        delist_haircut=0.0,
        min_qvol_usd=0.0,
    )
    payload = dict(core, universe_mode=mode)
    ids = dict(cell_id=ba6_ingest.digest(payload), pair_key=ba6_ingest.digest(core))
    rets, sh, sk, ku = _consistent_returns(n_obs=1500, target_sharpe=sharpe, ann=365)
    metrics = dict(
        net_return=0.8,
        sharpe=sh,
        mdd=0.12,
        forced_delist_exits=0,
        max_year_log_share=0.4,
        n_obs=len(rets),
        skew=sk,
        ex_kurt=ku,
    )
    checks = dict(
        time_oos_pass=True,
        symbol_oos_pass=True,
        ex_event_year=2021,
        ex_event_year_in_panel=True,
        ex_event_pass=True,
        ex_event_net=0.25,
        ex_event_sharpe=1.1,
        symbol_half_a_symbols=["A", "B"],
        symbol_half_b_symbols=["C", "D"],
    )
    for name in ("time_first_half", "time_second_half", "symbol_half_a", "symbol_half_b"):
        checks[f"{name}_sharpe"], checks[f"{name}_excess"] = 1.1, 0.15
    return dict(
        payload,
        **ids,
        family_id=plugin.upper(),
        status="OK",
        counts_in_denominator=True,
        start=ba6_test.START,
        end=ba6_test.END,
        metrics=metrics,
        benchmarks=dict(static_ew_net=0.2, static_ew_sharpe=0.5),
        oos_checks=checks,
        null_stats=dict(
            n_shifts=1000,
            n_unique_sampled_shifts=1000,
            null_resolution_warning=False,
            null_skipped=False,
            min_achievable_p=1 / 1001,
            emp_p_net=p_val,
            emp_p_sharpe=p_val,
        ),
        return_calendar_id="synthetic/common",
        daily_returns=rets,
    )


class FX8BA5RegressionTests(unittest.TestCase):
    def setUp(self):
        data_root = ba5_common.data(".")
        self.temp = tempfile.TemporaryDirectory(prefix="fx8_ba5_", dir=data_root)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        prepared = ba5_common.data("cache/ba1_inputs")
        prepared.mkdir(parents=True, exist_ok=True)
        panel_tmp = tempfile.TemporaryDirectory(prefix="fx8_panel_", dir=prepared)
        self.addCleanup(panel_tmp.cleanup)
        self.panel_dir = Path(panel_tmp.name)

    def _make_config_and_spec(self, blob, *, families=None, market="crypto", train_end="2023-11-06", disk_gib=64):
        panel = self.panel_dir / "fx8_panel.parquet"
        panel.write_bytes(blob)
        if families is None:
            families = {"ba2_coin_funding_carry": {"lb": [7, 14], "k": [5], "rebal_step": [2], "weighting": ["inv_vol"]}}
        cfg = dict(
            market=market,
            train_end=train_end,
            universe_modes=["survivor_only", "with_delisted"],
            survivorship_gap=0.05,
            null_draws=1000,
            checkpoint_groups=1,
            families=families,
            scenarios=[dict(cost=c, delay=d) for c, d in [(1, 0), (2, 0), (1, 1)]],
            panel=dict(
                path=str(panel.relative_to(ba5_common.data("."))),
                sha256=ba5_common.digest(blob),
                universe="um",
                delisted={"SYN_DELIST": "external/crypto/binance_delisted/syn_delist.parquet"},
            ),
        )
        cfg_file = self.root / "fx8_cfg.json"
        cfg_file.write_bytes(ba5_common.encode(cfg))
        spec = dict(
            config=str(cfg_file),
            run_id="ba5-fx8-test",
            account="123456789012",
            region="us-east-1",
            bucket="ba5-example-training",
            ami="ami-12345678",
            subnet="subnet-12345678",
            security_group="sg-12345678",
            profile="BA5Worker",
            device="/dev/sda1",
            shards=2,
            attempts=2,
            disk_gib=disk_gib,
            instance_type="c7i.2xlarge",
            spot_usd_hour="0.30",
            budget_usd="1.00",
            overhead_reserve_usd="0.10",
            timeout_seconds=1800,
        )
        return cfg, spec

    def test_MAJOR_BA5_1_extra_column_sealed_date_and_row_level_date_validation(self):
        # 1) Extra column carrying sealed date 2026-06-01 must be rejected in footer() & panel_snapshot()
        blob_extra = _valid_panel_parquet(
            [date(2023, 11, 5), date(2023, 11, 6)],
            extra_cols={
                "future_exit_date": pa.array([date(2026, 6, 1), date(2026, 6, 2)], type=pa.date32()),
                "sealed_price": pa.array([99999.0, 100000.0], type=pa.float64()),
            },
        )
        cfg, _ = self._make_config_and_spec(blob_extra)
        with self.assertRaises(ValueError):
            ba5_common.footer(BytesIO(blob_extra), date(2023, 11, 6))
        with self.assertRaises(ValueError):
            ba5_common.panel_snapshot(cfg)

        # 2) Allowed column name with forbidden date/timestamp type must be rejected
        bad_type_buf = BytesIO()
        pq.write_table(
            pa.table({
                "date": pa.array([date(2023, 11, 5)], type=pa.date32()),
                "symbol": pa.array(["BTCUSDT"], type=pa.string()),
                "open": pa.array([date(2026, 6, 1)], type=pa.date32()),
            }),
            bad_type_buf,
            compression="zstd",
        )
        with self.assertRaises(ValueError):
            ba5_common.footer(BytesIO(bad_type_buf.getvalue()), date(2023, 11, 6))

        # 3) Sealed limit passed directly to footer() must be rejected
        good_blob = _valid_panel_parquet([date(2023, 11, 5), date(2023, 11, 6)])
        with self.assertRaises(ValueError):
            ba5_common.footer(BytesIO(good_blob), date(2026, 6, 1))

        # 4) Forged/bypassed footer with out-of-bounds row date MUST still be blocked by row-level check
        sealed_row_blob = _valid_panel_parquet([date(2023, 11, 5), date(2026, 6, 1)])
        cfg_forged, _ = self._make_config_and_spec(sealed_row_blob)
        with patch.object(
            ba5_common,
            "footer",
            return_value={"rows": 2, "min_close": "2023-11-05", "max_close": "2023-11-06"},
        ):
            with self.assertRaises(ValueError):
                ba5_common.panel_snapshot(cfg_forged)

        # 5) Valid BA1 panel with optional spot_close must succeed
        ok_blob = _valid_panel_parquet(
            [date(2023, 11, 5), date(2023, 11, 6)],
            extra_cols={"spot_close": pa.array([100.5, 101.5], type=pa.float64())},
        )
        cfg_ok, _ = self._make_config_and_spec(ok_blob)
        got_blob, meta = ba5_common.panel_snapshot(cfg_ok)
        self.assertEqual(got_blob, ok_blob)
        self.assertEqual(meta["max_close"], "2023-11-06")

    def test_MAJOR_BA5_2_teardown_rejects_wildcards_and_enforces_exact_tags_and_ids(self):
        ec2 = Mock()
        for bad_run_id in ("*", "ba5-*", "ba5-smoke*", "ba5-smoke?", "", "other-run", "ba5-UPPER", None, 123):
            with self.assertRaises(ValueError, msg=f"should reject run_id={bad_run_id!r}"):
                ba5_teardown.resources(ec2, "describe_instances", "Reservations", bad_run_id)
            with self.assertRaises(ValueError, msg=f"terminate should reject run_id={bad_run_id!r}"):
                ba5_teardown.terminate(ec2, bad_run_id, sleep=Mock())
            with self.assertRaises(ValueError, msg=f"drop_orphans should reject run_id={bad_run_id!r}"):
                ba5_teardown.drop_orphans(ec2, bad_run_id)
        ec2.get_paginator.assert_not_called()

        # Wildcard in known instance IDs must be rejected
        with self.assertRaises(ValueError):
            ba5_teardown.terminate(ec2, "ba5-fx8-test", known={"i-*"}, sleep=Mock())
        with self.assertRaises(ValueError):
            ba5_teardown.terminate(ec2, "ba5-fx8-test", known={"*"}, sleep=Mock())
        ec2.terminate_instances.assert_not_called()

        # Client-side exact tag match: resources with wrong/missing tags returned by EC2 must NOT be terminated/deleted
        ec2_rogue = Mock()
        rogue_pages = {
            "describe_instances": [{"Reservations": [{"Instances": [
                {"InstanceId": "i-0123456789abcdef0", "State": {"Name": "running"},
                 "Tags": [{"Key": "Project", "Value": "CoinTradeBA5"}, {"Key": "BA5Run", "Value": "ba5-other-run"}]},
                {"InstanceId": "i-fedcba9876543210f", "State": {"Name": "running"}},
            ]}]}],
            "describe_spot_instance_requests": [{"SpotInstanceRequests": [
                {"SpotInstanceRequestId": "sir-01234567",
                 "Tags": [{"Key": "Project", "Value": "Other"}, {"Key": "BA5Run", "Value": "ba5-fx8-test"}]},
            ]}],
            "describe_volumes": [{"Volumes": [
                {"VolumeId": "vol-0123456789abcdef0", "State": "available", "Attachments": [],
                 "Tags": [{"Key": "Project", "Value": "CoinTradeBA5"}, {"Key": "BA5Run", "Value": "ba5-other"}]},
            ]}],
            "describe_network_interfaces": [{"NetworkInterfaces": [
                {"NetworkInterfaceId": "eni-0123456789abcdef0", "Status": "available",
                 "TagSet": [{"Key": "Project", "Value": "CoinTradeBA5"}, {"Key": "BA5Run", "Value": "ba5-other"}]},
            ]}],
        }
        ec2_rogue.get_paginator.side_effect = lambda op: Mock(paginate=lambda **_: rogue_pages[op])
        ba5_teardown.terminate(ec2_rogue, "ba5-fx8-test", sleep=Mock())
        ec2_rogue.terminate_instances.assert_not_called()
        ec2_rogue.cancel_spot_instance_requests.assert_not_called()
        ec2_rogue.delete_volume.assert_not_called()
        ec2_rogue.delete_network_interface.assert_not_called()

        # Store must also reject wildcard run_id
        with self.assertRaises(ValueError):
            ba5_common.Store(Mock(), dict(bucket="b", account="123456789012", run_id="*"))

    def test_MAJOR_BA5_3_prepare_rejects_unknown_family_and_bundles_ba4(self):
        # 1) BA4 files must be included in ba5_launch.CODE
        self.assertIn("scratchpad/strategy_bt/harness/ba4_registry.py", ba5_launch.CODE)
        self.assertIn("scratchpad/strategy_bt/harness/ba4_signals.py", ba5_launch.CODE)

        # 2) prepare() must reject unregistered family "demo"
        blob = _valid_panel_parquet([date(2023, 11, 5), date(2023, 11, 6)])
        _, spec_bad = self._make_config_and_spec(blob, families={"demo": {"lb": [2, 3]}})
        with self.assertRaisesRegex(ValueError, "unsupported|family|families"):
            ba5_launch.prepare(spec_bad)

        # 3) prepare() must reject non-ISO earlier_end
        cfg_early, spec_early = self._make_config_and_spec(blob)
        cfg_early["earlier_end"] = "not-a-date"
        ba5_common.data(spec_early["config"]).write_bytes(ba5_common.encode(cfg_early))
        with self.assertRaises(ValueError):
            ba5_launch.prepare(spec_early)

        # 4) prepare() must accept valid BA4 family and bundle ba4_registry/ba4_signals cleanly
        _, spec_ba4 = self._make_config_and_spec(
            blob, families={"ba4_coin_funding_change": {"lb": [10, 21], "k": [2], "rebal_step": [5]}}
        )
        plan, _, _, _ = ba5_launch.prepare(spec_ba4)
        self.assertEqual(plan["planned_cells"], 12)
        self.assertIn("scratchpad/strategy_bt/harness/ba4_registry.py", plan["sources"])

    def test_MAJOR_BA5_4_iam_policy_enforces_spot_volume_and_trust_conditions(self):
        iam_path = ba5_common.HERE / "ba5_iam_policy.json"
        iam = json.loads(iam_path.read_text())
        launcher_stmts = iam["launcher_identity_policy"]["Statement"]
        trust_stmts = iam["worker_trust_policy"]["Statement"]

        run_inst = [
            s for s in launcher_stmts
            if s.get("Action") == "ec2:RunInstances"
            or (isinstance(s.get("Action"), list) and "ec2:RunInstances" in s["Action"])
        ]
        # Spot market type condition on instance/*
        inst_stmts = [
            s for s in run_inst
            if "instance/*" in json.dumps(s.get("Resource", ""))
        ]
        self.assertTrue(inst_stmts)
        self.assertTrue(
            all(s.get("Condition", {}).get("StringEquals", {}).get("ec2:InstanceMarketType") == "spot"
                for s in inst_stmts),
            "All instance/* RunInstances statements must require ec2:InstanceMarketType=spot",
        )
        # Volume encryption & volume size cap on volume/*
        vol_stmts = [
            s for s in run_inst
            if "volume/*" in json.dumps(s.get("Resource", ""))
        ]
        self.assertTrue(vol_stmts)
        for s in vol_stmts:
            cond = s.get("Condition", {})
            self.assertEqual(cond.get("Bool", {}).get("ec2:Encrypted"), "true")
            self.assertIn("ec2:VolumeSize", cond.get("NumericLessThanEquals", {}))
            self.assertLessEqual(int(cond["NumericLessThanEquals"]["ec2:VolumeSize"]), 256)

        # Worker trust policy must guard against confused deputy via aws:SourceAccount
        self.assertTrue(trust_stmts)
        for s in trust_stmts:
            self.assertEqual(
                s.get("Condition", {}).get("StringEquals", {}).get("aws:SourceAccount"),
                "ACCOUNT",
            )

    def test_MINOR_BA5_1_2_3_bootstrap_trap_disk_floor_and_fifo_approval(self):
        # MINOR-BA5-1: trap must precede argument validation in ba5_bootstrap.sh
        lines = (ba5_common.HERE / "ba5_bootstrap.sh").read_text().splitlines()
        trap_idx = next(i for i, l in enumerate(lines) if "trap '/sbin/shutdown -P now' EXIT" in l)
        arg_idx = next(i for i, l in enumerate(lines) if "$# == 6" in l)
        self.assertLess(trap_idx, arg_idx, "shutdown EXIT trap must be registered before argument validation")

        # MINOR-BA5-2: disk_gib < 64 must be rejected (worker requires >= 40 GiB free + OS/venv)
        blob = _valid_panel_parquet([date(2023, 11, 5), date(2023, 11, 6)])
        _, spec_small_disk = self._make_config_and_spec(blob, disk_gib=50)
        with self.assertRaisesRegex(ValueError, "disk_gib"):
            ba5_launch.settings(spec_small_disk)

        # MINOR-BA5-3: FIFO named pipe as approval file must be rejected without blocking
        _, spec_ok = self._make_config_and_spec(blob, disk_gib=64)
        plan, _, _, _ = ba5_launch.prepare(spec_ok)
        fifo = self.root / "ba5_fifo_approval.json"
        os.mkfifo(fifo, 0o600)
        with self.assertRaises(ValueError):
            ba5_launch.approved(fifo, plan)


class FX8BA6RegressionTests(unittest.TestCase):
    def test_MAJOR_BA6_1_effective_holm_never_exceeds_effective_bonferroni(self):
        raw_200 = {f"c{i:03d}": 0.001 + i * 1e-6 for i in range(200)}
        adj = ba6_effective_trials.adjustments(raw_200, full=1000, effective=50)
        for cid, (b_full, h_full, b_eff, h_eff) in adj.items():
            self.assertLessEqual(h_eff, b_eff + 1e-15, f"{cid}: eff_holm {h_eff} > eff_bonf {b_eff}")
            self.assertLessEqual(h_full, b_full + 1e-15)
            self.assertLessEqual(h_eff, h_full + 1e-15)
            self.assertLessEqual(b_eff, b_full + 1e-15)

        # Equal p values case from SA8
        raw_eq = {f"c{i:03d}": 0.001 for i in range(200)}
        adj_eq = ba6_effective_trials.adjustments(raw_eq, full=1000, effective=50)
        _, _, b_eff, h_eff = adj_eq["c000"]
        self.assertLessEqual(h_eff, b_eff + 1e-15)

    def test_MAJOR_BA6_2_survivor_only_cannot_relax_holm_for_with_delisted(self):
        # Exact SA8 counterexample: N=18, 3 survivor_only at p=1/1001, 3 with_delisted at p=0.0032
        # True Holm for with_delisted rank 0 is 18 * 0.0032 = 0.0576 > 0.05 -> MUST BE REJECTED!
        rows = [
            _fx8_ba6_row(slot, mode, cost, lag, p_val=(1 / 1001 if mode == "survivor_only" else 0.0032))
            for slot in range(3)
            for mode in ("survivor_only", "with_delisted")
            for cost, lag in ba6_gates.SCENARIOS
        ]
        result = ba6_report.Analysis(ba6_test.in_memory(rows)).run()
        self.assertEqual(result["candidate_count"], 0)
        self.assertEqual(len(result["multiple_testing_rejections"]), 1)
        self.assertAlmostEqual(result["multiple_testing_rejections"][0]["holm"], 18 * 0.0032, places=12)

    def test_MAJOR_BA6_3_null_p_blocks_resolution_warning_and_missing_unique_shifts(self):
        base = _fx8_ba6_row(1, "with_delisted")
        self.assertLessEqual(ba6_gates.null_p(base), 0.05)

        # 1) null_resolution_warning = True -> must fail closed (1.0)
        warn_row = dict(base, null_stats=dict(base["null_stats"], null_resolution_warning=True))
        self.assertEqual(ba6_gates.null_p(warn_row), 1.0)

        # 2) null_resolution_warning missing -> must fail closed (1.0)
        no_warn_key = dict(base, null_stats={k: v for k, v in base["null_stats"].items() if k != "null_resolution_warning"})
        self.assertEqual(ba6_gates.null_p(no_warn_key), 1.0)

        # 3) n_unique_sampled_shifts missing -> must fail closed (1.0)
        no_unique_key = dict(base, null_stats={k: v for k, v in base["null_stats"].items() if k != "n_unique_sampled_shifts"})
        self.assertEqual(ba6_gates.null_p(no_unique_key), 1.0)

        # 4) n_unique_sampled_shifts < n_shifts -> must fail closed (1.0)
        low_unique = dict(base, null_stats=dict(base["null_stats"], n_unique_sampled_shifts=999))
        self.assertEqual(ba6_gates.null_p(low_unique), 1.0)

    def test_MAJOR_BA6_4_surface_2x2_corner_int_float_unsorted_and_none_center(self):
        # 1) 2x2 numeric grid corners must NOT pass plateau
        s2x2 = ba6_surface.Surface({"a": [1, 2], "b": [10, 20]})
        scores2x2 = {(0, 0): 2.0, (0, 1): 2.0, (1, 0): 2.0, (1, 1): 2.0}
        for coord in scores2x2:
            self.assertFalse(s2x2.plateau(coord, scores2x2)["pass"], f"2x2 corner {coord} must not pass")

        # 2) int vs float parameter lookup must NOT raise KeyError
        s_int = ba6_surface.Surface({"k": [1, 2, 3]})
        self.assertEqual(s_int.coordinate({"k": 1.0}), s_int.coordinate({"k": 1}))
        self.assertEqual(s_int.coordinate({"k": 2.0}), (1,))
        # Duplicate int/float in axis definition must be rejected
        with self.assertRaises(ValueError):
            ba6_surface.Surface({"k": [1, 1.0, 2]})

        # 3) Unsorted numeric axis must be sorted so min/max are outer edges, median is interior
        s_unsorted = ba6_surface.Surface({"lb": [42, 10, 21]})
        self.assertEqual(s_unsorted.neighbors(s_unsorted.coordinate({"lb": 10})), ())
        self.assertEqual(s_unsorted.neighbors(s_unsorted.coordinate({"lb": 42})), ())
        self.assertEqual(len(s_unsorted.neighbors(s_unsorted.coordinate({"lb": 21}))), 2)

        # 4) center=None must return pass=False without raising TypeError
        res_none = s_int.plateau((1,), {(0,): 2.0, (1,): None, (2,): 2.0})
        self.assertFalse(res_none["pass"])

    def test_MAJOR_BA6_5_dsr_checks_tape_metrics_consistency_and_impossible_moments(self):
        # 1) Consistent tape + metrics passes cleanly
        good = _fx8_ba6_row(1, "with_delisted", sharpe=3.0)
        self.assertGreater(ba6_effective_trials.dsr(good, 18), 0.95)

        # 2) Gross mismatch between daily_returns Sharpe/n_obs and metrics must fail closed (0.0)
        mismatch_sh = dict(good, metrics=dict(good["metrics"], sharpe=1.0))
        self.assertEqual(ba6_effective_trials.dsr(mismatch_sh, 18), 0.0)
        mismatch_n = dict(good, metrics=dict(good["metrics"], n_obs=1750))
        self.assertEqual(ba6_effective_trials.dsr(mismatch_n, 18), 0.0)

        # 3) Impossible moments violating Pearson inequality / DSR variance <= 0 must fail closed (0.0)
        bad_mom = {
            "market": "coin",
            "metrics": {"sharpe": 2.0, "n_obs": 500, "skew": 15.0, "ex_kurt": 0.0},
        }
        self.assertEqual(ba6_effective_trials.dsr(bad_mom, 100), 0.0)

        # 4) Short tape (< 3) must fail closed (0.0), not silently ignore tape
        short_tape = dict(good, daily_returns=[0.01, 0.02])
        self.assertEqual(ba6_effective_trials.dsr(short_tape, 18), 0.0)

    def test_MINOR_BA6_1_verify_identity_rejects_bool_numeric_fields(self):
        base = _fx8_ba6_row(1, "with_delisted")
        for field in ("cost_mult", "min_qvol_usd", "delist_haircut"):
            bad = dict(base)
            bad[field] = True if field == "cost_mult" else False
            with self.assertRaises(ValueError, msg=f"bool {field} must be rejected"):
                ba6_ingest.verify_identity(bad)


if __name__ == "__main__":
    unittest.main()
