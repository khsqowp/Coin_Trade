"""SA9 regression probes, runnable without credentials or a network."""
import socket
import unittest
from unittest.mock import Mock, patch

import ba5_common as common
import ba5_launch as launch
import ba5_teardown as teardown
from botocore.exceptions import ClientError
from ba5_cost import estimate
from ba6_gates import null_p


class SA9Tests(unittest.TestCase):
    def test_b1_no_factory_without_approval(self):
        with patch("boto3.session.Session") as session:
            with self.assertRaises((ValueError, PermissionError)):
                common.aws_clients("us-east-1", "ec2")
            session.assert_not_called()

    def test_signed_authority_and_watchdog(self):
        import json
        import os
        import subprocess
        import tempfile
        from datetime import datetime, timezone
        from pathlib import Path
        from types import SimpleNamespace
        from ba5_authority import Authority, WATCHDOG_FIELDS

        def openssl(*args, payload=None, fds=()):
            return subprocess.run(["/usr/bin/openssl", *args], input=payload, pass_fds=fds,
                                  capture_output=True, check=True, timeout=10).stdout

        private = openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
        public = openssl("pkey", "-pubout", payload=private)
        claim = dict(purpose="ba5-execution/v1", start_at=500, deadline=1000, cleanup_until=1120,
                     code_sha256="a" * 64, run_id="ba5-syn", region="us-east-1", account="123456789012",
                     bucket="synthetic", budget_usd="2", spot_usd_hour=".3", overhead_reserve_usd=".1",
                     attempts=2, timeout_seconds=1800,
                     watchdog=dict(name="example", group="ba5", target=
                                   "arn:aws:lambda:us-east-1:123456789012:function:ba5-watchdog:1"))
        fd = os.memfd_create("fx9-synthetic-key")
        try:
            os.write(fd, private)
            signature = openssl("dgst", "-sha256", "-sign", f"/proc/self/fd/{fd}",
                                payload=common.encode(claim), fds=(fd,)).hex()
        finally:
            os.close(fd)
        token = dict(claims=claim, signature=signature)
        envelope = tuple(claim[k] for k in ("region", "bucket", "account", "run_id", "deadline", "code_sha256"))
        with tempfile.TemporaryDirectory(dir=common.data("."), prefix="ba5_fx9_key_") as temp:
            pem = Path(temp) / "test_public.pem"
            pem.write_bytes(public)
            pem.chmod(0o600)
            # The filesystem ownership requirement is checked independently of this test key.
            original = os.fstat
            def root_metadata(handle):
                info = original(handle)
                return SimpleNamespace(st_mode=info.st_mode, st_uid=0)

            with patch("ba5_authority.TRUST_KEY", pem), patch("ba5_authority.os.fstat", root_metadata), \
                 patch("ba5_authority.time.time", return_value=800):
                auth = Authority(token, phase="worker", envelope=envelope)
                auth.check("GetObject", now=999)
                with self.assertRaises(TimeoutError):
                    auth.check("GetObject", now=1000)
                with self.assertRaises(PermissionError):
                    auth.check("RunInstances", now=800)
                with self.assertRaises(PermissionError):
                    Authority(dict(token, claims=dict(claim, deadline=1001)), phase="worker", envelope=envelope)
                with self.assertRaises(ValueError):
                    Authority(token, phase="worker", envelope=(*envelope[:-1], "different"))
                event = {key: claim[key] for key in WATCHDOG_FIELDS}
                cleanup = Authority(token, phase="cleanup", watchdog_event=event)
                cleanup.check("TerminateInstances", now=1000)
                with self.assertRaises(PermissionError):
                    cleanup.check("RunInstances", now=1000)
                scheduler = Mock()
                stamp = datetime.fromtimestamp(900, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
                scheduler.get_schedule.return_value = dict(
                    State="ENABLED", FlexibleTimeWindow={"Mode": "OFF"}, ScheduleExpression=f"at({stamp})",
                    Target={"Arn": claim["watchdog"]["target"], "Input": json.dumps(event)})
                launch.check_watchdog(scheduler, auth)
                scheduler.get_schedule.return_value["State"] = "DISABLED"
                with self.assertRaisesRegex(ValueError, "independent"):
                    launch.check_watchdog(scheduler, auth)

    def test_causal_static_tape_and_first_half(self):
        import numpy as np
        import pandas as pd
        from ba1_panel import Execution, Panel
        from ba5_evidence import static_nav, time_sharpes

        days = pd.date_range("2020-01-01", periods=60, tz="UTC")
        price = np.column_stack((100 + np.arange(60) + np.sin(np.arange(60)),
                                 90 + np.arange(60) / 2))
        zeros = np.zeros_like(price)
        active = np.ones_like(price)
        active[44:, 1] = 0
        exits = zeros.copy()
        exits[44, 1] = 1
        settle = np.full_like(price, .001)
        values = dict(open=price, close=price, active=active, exit=exits, settle0=settle,
                      settle8=settle, settle16=settle)
        original = Panel(days, ("A", "B"), values, ("B",), "um")
        altered = price.copy()
        altered[30:] *= 1.4
        future = Panel(days, original.symbols, dict(values, open=altered, close=altered), ("B",), "um")
        engines = [Execution(panel, "crypto", .0006, 1, panel.symbols, .02) for panel in (original, future)]
        tapes = [static_nav(engine, 1) for engine in engines]
        np.testing.assert_array_equal(tapes[0][:30], tapes[1][:30])
        for engine, tape in zip(engines, tapes, strict=True):
            self.assertAlmostEqual(tape[-1] - 1., engine.benchmark(1))
        orders = np.arange(0, 58, 3)
        weights = np.repeat([[.7, .3]], len(orders), axis=0)
        scores = [time_sharpes(engine, orders, weights, 30, 365) for engine in engines]
        self.assertEqual(scores[0][0], scores[1][0])

    def test_b2_deadline_during_discovery(self):
        ec2, store = Mock(), Mock()
        ec2.exceptions.ClientError = ClientError
        ec2.run_instances.side_effect = [ClientError({"Error": {"Code": "InsufficientInstanceCapacity"}},
                                                     "RunInstances"), AssertionError("duplicate request")]
        ec2.describe_instances.return_value = {"Reservations": [{"Instances": [
            {"State": {"Name": "terminated"}}]}]}
        store.keys.return_value = []
        now = [800]

        def discovery(*_):
            now[0] = 1001
            return []

        with patch.object(launch, "request", return_value={}), patch.object(launch, "tagged", discovery):
            launch.supervise(ec2, store, {"attempts": 2, "run_id": "ba5-syn"}, b"", 1000,
                             set(), clock=lambda: now[0], sleep=Mock())
        self.assertEqual(ec2.run_instances.call_count, 1)

    def test_b3_source_required_before_staging(self):
        from ba5_authority import verify_train_source
        config = dict(market="crypto", train_end="2023-11-06",
                      panel={"sha256": "d" * 64, "delisted": {"Z": "delisted/Z"}})
        claims = dict(config_sha256=common.digest(common.encode(config)), panel_sha256="d" * 64,
                      market="crypto", train_end="2023-11-06", point_in_time=True,
                      sources=[dict(source="delisted/Z", sha256="e" * 64, last_close="2023-11-06")],
                      min_close="2020-01-01", max_close="2023-11-06", rows=42)
        bounds = dict(min_close="2020-01-01", max_close="2023-11-06", rows=42)
        with self.assertRaisesRegex(ValueError, "signed"):
            verify_train_source(None, config, bounds)
        with patch("ba5_authority.signed", return_value=claims):
            self.assertEqual(verify_train_source({}, config, bounds), claims)
            with self.assertRaisesRegex(ValueError, "metadata"):
                verify_train_source({}, config, bounds | {"rows": 43})
            with self.assertRaisesRegex(ValueError, "TRAIN provenance"):
                verify_train_source({}, config | {"prior_trials": 1}, bounds)
            claims["sources"][0]["last_close"] = "2023-11-07"
            with self.assertRaises(ValueError):
                verify_train_source({}, config, bounds)

    def test_b3_ba6_unsigned_manifest_rejected_before_any_shard(self):
        import json
        from pathlib import Path
        from ba6_ingest import Batch

        manifest = dict(market="coin", train_start="2020-01-01", train_end="2023-11-06",
                        scope="TRAIN", interface_version="ba_interface/v1")
        with patch.object(Path, "read_text", return_value=json.dumps(manifest)), \
             patch.object(Path, "open", side_effect=AssertionError("unsigned shard opened")):
            with self.assertRaisesRegex(ValueError, "signed"):
                Batch("ba6_unsigned_fixture.json")

    def test_m1_known_instance_must_have_exact_tags(self):
        ec2 = Mock()
        ec2.describe_instances.return_value = {"Reservations": []}
        with patch.object(teardown, "resources", return_value=[]), \
             patch.object(teardown, "tagged", return_value=[]), \
             patch.object(teardown, "drop_orphans", return_value=True):
            with self.assertRaises(RuntimeError):
                teardown.terminate(ec2, "ba5-syn", ["i-12345678"], sleep=Mock())
        ec2.terminate_instances.assert_not_called()

    def test_m2_pending_spot_blocks_retry(self):
        ec2, store = Mock(), Mock()
        ec2.exceptions.ClientError = ClientError
        ec2.run_instances.side_effect = [ClientError({"Error": {"Code": "InsufficientInstanceCapacity"}},
                                                     "RunInstances"), AssertionError("duplicate request")]
        ec2.describe_instances.return_value = {"Reservations": [{"Instances": [
            {"State": {"Name": "terminated"}}]}]}
        store.keys.return_value = []
        with patch.object(launch, "request", return_value={}), \
             patch.object(launch, "tagged", return_value=[]), \
             patch.object(launch, "resources", create=True, return_value=[{"State": "open"}]):
            with self.assertRaises(RuntimeError):
                launch.supervise(ec2, store, {"attempts": 2, "run_id": "ba5-syn"}, b"", 1000,
                                 set(), clock=lambda: 800, sleep=Mock())
        self.assertEqual(ec2.run_instances.call_count, 1)

    def test_m3_collector_exports_ba6_manifest(self):
        import tempfile
        from pathlib import Path

        import ba5_evidence
        from ba1_batch import chunks
        from ba5_collect import collect
        from ba5_test import MemoryS3
        from ba5_worker import publish, restore
        from ba6_ingest import Batch
        from ba6_report import Analysis
        import os
        from ba6_test import row, START, END

        config = dict(market="crypto", train_end=END,
                      universe_modes=["survivor_only", "with_delisted"],
                      scenarios=[dict(cost=c, delay=d) for c, d in ((1, 0), (2, 0), (1, 1))],
                      families={"example": {"slot": [0, 1, 2]}}, survivorship_gap=.05,
                      checkpoint_groups=1, null_draws=1000)
        from ba1_panel import batch_identity

        batch = batch_identity(config)
        expected = {f"ba1_part_{n:08d}.parquet": cells for n, cells in chunks(config)}

        class SyntheticEvaluator:
            def evaluate(self, cell):
                fixture = row(cell["params"]["slot"], cell["mode"])
                return dict(net=.8, excess=.6, sharpe=fixture["metrics"]["sharpe"], mdd=.12,
                            benchmark=.2, benchmark_60_40=None, time=[.1, .1], symbols=[.1, .1],
                            concentration=[.4], returns=fixture["daily_returns"], null=[0.] * 1000,
                            null_sharpe_exceed=0, null_unique_shifts=1000, null_min_p=1/1001,
                            null_resolution_warning=False, forced_delist_exits=0)

        def extra(_, cell, metrics):
            fixture = row(cell["params"]["slot"], cell["mode"])
            return dict(version="ba5-ba6/v1", start=START, end=END,
                        daily_returns=metrics["returns"], return_calendar_id="synthetic/common",
                        benchmarks=fixture["benchmarks"], oos_checks=fixture["oos_checks"])

        with tempfile.TemporaryDirectory(dir=common.data("."), prefix="ba5_fx9_") as temp:
            root = Path(temp)
            config_path = root / "config.json"
            config_path.write_bytes(common.encode(config))
            original, resumed, recovered = (root / name for name in ("original", "resumed", "recovered"))
            resumed.mkdir()
            store = common.Store(MemoryS3(), dict(bucket="offline", account="123456789012",
                                                  run_id="ba5-synthetic"))
            with patch.object(ba5_evidence, "build_evaluator", return_value=SyntheticEvaluator().evaluate), \
                 patch.object(ba5_evidence, "augment", side_effect=extra):
                ba5_evidence.main([str(config_path), str(original), "0/2"])
                committed = set()
                publish(store, original, expected, committed, batch)
                self.assertEqual(len(committed), 2)
                self.assertEqual(restore(store, resumed, expected, batch), committed)
                ba5_evidence.main([str(config_path), str(resumed), "1/2"])
                publish(store, resumed, expected, committed, batch)
            source = dict(min_close=START, max_close=END)
            with patch("ba5_authority.verify_train_source", return_value=source), \
                 patch("ba5_collect.verify_train_source", return_value=source):
                collected = collect(store, config, recovered, batch, 2, source={"fixture": True})
                import json

                manifest_path = recovered / collected["ba6_manifest"]
                generated = json.loads(manifest_path.read_bytes()) | {"synthetic": True}
                analyzed = Analysis(Batch(manifest_path, _generated=generated, synthetic=True)).run()
            self.assertEqual(analyzed["cells_counted_in_denominator"], 18)
            self.assertEqual(collected["status_counts"], {"ok": 18})
            self.assertEqual(analyzed["candidate_count"], 1)
            self.assertEqual(analyzed["g_candidates"], 0)
            self.assertTrue(all(value["passed"] for value in analyzed["gate_counts"].values()))
            if os.environ.get("BA5_FX9_REPORT"):
                common.atomic(common.data(os.environ["BA5_FX9_REPORT"]), common.encode(dict(
                    synthetic_gate_counts=analyzed["gate_counts"], synthetic_batch_cells=18,
                    synthetic_candidates=1, cells_counted_in_denominator=0, aws_calls=0,
                    g_candidates=0)))

    def test_m4_off_grid_p(self):
        evidence = dict(n_shifts=1000, n_unique_sampled_shifts=1000,
                        null_resolution_warning=False, null_skipped=False,
                        min_achievable_p=1/1001, net_exceed=0, sharpe_exceed=0,
                        emp_p_net=.0012, emp_p_sharpe=1/1001)
        self.assertEqual(null_p({"null_stats": evidence}), 1.0)

    def test_m4_null_grid_requires_both_counts_and_explicit_flags(self):
        good = dict(n_shifts=1000, n_unique_sampled_shifts=1000,
                    null_resolution_warning=False, null_skipped=False,
                    min_achievable_p=1/1001, net_exceed=2, sharpe_exceed=3,
                    emp_p_net=3/1001, emp_p_sharpe=4/1001)
        self.assertEqual(null_p({"null_stats": good}), 4/1001)
        for key in ("null_skipped", "min_achievable_p", "net_exceed", "sharpe_exceed"):
            with self.subTest(key=key):
                self.assertEqual(null_p({"null_stats": {k: v for k, v in good.items() if k != key}}), 1.0)
        for key, value in (("net_exceed", True), ("sharpe_exceed", 2), ("min_achievable_p", .002)):
            self.assertEqual(null_p({"null_stats": good | {key: value}}), 1.0)

    def test_minor_cost_scope(self):
        self.assertIsNone(estimate(3200, 4)[0]["estimated_total_usd"])


if __name__ == "__main__":
    with patch.object(socket.socket, "connect", side_effect=AssertionError("network disabled")), \
         patch.object(socket.socket, "connect_ex", side_effect=AssertionError("network disabled")):
        unittest.main()
