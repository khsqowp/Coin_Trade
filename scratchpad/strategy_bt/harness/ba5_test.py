"""Offline test suite. No AWS credentials or real client are used."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import pyarrow as pa
import pyarrow.parquet as pq

import ba5_common as common
import ba5_launch as launch
from ba5_collect import collect
from ba5_cost import limits
from ba5_teardown import terminate
from ba5_worker import publish, restore
from ba1_batch import chunks, write_chunk


def parquet(days, *, stats=True):
    n = len(days)
    buffer = BytesIO()
    pq.write_table(pa.table({
        "date": pa.array(days, type=pa.date32()),
        "symbol": pa.array(["BTCUSDT"] * n, type=pa.string()),
        "open": pa.array([100.0 + i for i in range(n)], type=pa.float64()),
        "close": pa.array([101.0 + i for i in range(n)], type=pa.float64()),
        "high": pa.array([102.0 + i for i in range(n)], type=pa.float64()),
        "low": pa.array([99.0 + i for i in range(n)], type=pa.float64()),
        "volume": pa.array([1000.0] * n, type=pa.float64()),
        "qvol": pa.array([100000.0] * n, type=pa.float64()),
        "funding": pa.array([0.0] * n, type=pa.float64()),
        "settle0": pa.array([0.0] * n, type=pa.float64()),
        "settle8": pa.array([0.0] * n, type=pa.float64()),
        "settle16": pa.array([0.0] * n, type=pa.float64()),
        "active": pa.array([1] * n, type=pa.int64()),
        "exit": pa.array([0] * n, type=pa.int64()),
    }), buffer, compression="zstd", write_statistics=stats, row_group_size=1)
    return buffer.getvalue()


class MemoryS3:
    """Mock the subset of the boto3 S3 client used by BA5."""
    def __init__(self):
        self.objects = {}

    def put_object(self, *, Key, Body, Metadata, IfNoneMatch=None, **_):
        if IfNoneMatch == "*" and Key in self.objects:
            raise RuntimeError("mock conditional write rejected")
        self.objects[Key] = (Body, Metadata)

    def get_object(self, *, Key, **_):
        blob, metadata = self.objects[Key]
        return dict(Body=BytesIO(blob), ContentLength=len(blob), Metadata=metadata)

    def get_paginator(self, operation):
        assert operation == "list_objects_v2"
        return self

    def paginate(self, *, Prefix, **_):
        return [{"Contents": [{"Key": key} for key in sorted(self.objects) if key.startswith(Prefix)]}]

    def delete_object(self, *, Key, **_):
        self.objects.pop(Key, None)


def fixture(root, panel_root):
    panel = panel_root / "ba5_train.parquet"
    blob = parquet([date(2023, 11, 5), date(2023, 11, 6)])
    panel.write_bytes(blob)
    config = dict(market="crypto", train_end="2023-11-06",
                  universe_modes=["survivor_only", "with_delisted"], survivorship_gap=.05,
                  null_draws=1000, checkpoint_groups=1,
                  families={"ba2_coin_funding_carry": {"lb": [7, 14], "k": [5], "rebal_step": [2], "weighting": ["inv_vol"]}},
                  scenarios=[dict(cost=c, delay=d) for c, d in [(1, 0), (2, 0), (1, 1)]],
                  panel=dict(path=str(panel.relative_to(common.data("."))), sha256=common.digest(blob),
                             universe="um",
                             delisted={"SYN_DELIST": "external/crypto/binance_delisted/syn_delist.parquet"}))
    config_file = root / "ba5_config.json"
    config_file.write_bytes(common.encode(config))
    spec = dict(config=str(config_file), run_id="ba5-smoke", account="123456789012",
                region="us-east-1", bucket="ba5-example-training", ami="ami-12345678",
                subnet="subnet-12345678", security_group="sg-12345678", profile="BA5Worker",
                device="/dev/sda1", shards=2, attempts=2, disk_gib=64,
                instance_type="c7i.2xlarge", spot_usd_hour="0.30", budget_usd="1.00",
                overhead_reserve_usd="0.10", timeout_seconds=1800)
    spec_file = root / "ba5_spec.json"
    spec_file.write_bytes(common.encode(spec))
    return spec_file, spec, config


class BA5Tests(unittest.TestCase):
    def setUp(self):
        data_root = common.data(".")
        self.temp = tempfile.TemporaryDirectory(prefix="ba5_test_", dir=data_root)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        prepared = common.data("cache/ba1_inputs")
        prepared.mkdir(parents=True, exist_ok=True)
        panel = tempfile.TemporaryDirectory(prefix="ba5_test_", dir=prepared)
        self.addCleanup(panel.cleanup)
        self.spec_file, self.spec, self.config = fixture(self.root, Path(panel.name))

    def test_offline_and_execute_gate(self):
        with patch.object(launch, "aws_clients", side_effect=AssertionError) as client:
            with redirect_stdout(StringIO()):
                launch.main([str(self.spec_file)])
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                launch.main([str(self.spec_file), "--execute"])
            approval = self.root / "ba5_approval.json"
            approval.write_text('{"plan_sha256":"bad","expires_at":9999999999}')
            approval.chmod(0o600)
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                launch.main([str(self.spec_file), "--execute", "--approval-file", str(approval)])
            client.assert_not_called()

    def test_plan_determinism_and_approval_mutation(self):
        plan, _, blobs, boot = launch.prepare(self.spec)
        self.assertEqual((plan, blobs), (launch.prepare(self.spec)[0], launch.prepare(self.spec)[2]))
        self.assertEqual(set(blobs), {"input/code.tar", "input/config.json", "input/panel.parquet"})
        self.assertEqual(plan["planned_cells"], 12)
        self.assertEqual(plan["cells_counted_in_denominator"], 0)
        approval = self.root / "ba5_approval.json"
        approval.write_bytes(common.encode(dict(plan_sha256=common.digest(common.encode(plan)),
                                               expires_at=9999999999)))
        approval.chmod(0o600)
        with self.assertRaisesRegex(ValueError, "signed"):
            launch.approved(approval, plan)
        req = launch.request(plan, boot, 9999, 0)
        self.assertEqual(req, launch.request(plan, boot, 9999, 0))
        self.assertNotEqual(req["ClientToken"], launch.request(plan, boot, 9999, 1)["ClientToken"])
        self.assertTrue(req["BlockDeviceMappings"][0]["Ebs"]["DeleteOnTermination"])
        self.assertFalse(req["NetworkInterfaces"][0]["AssociatePublicIpAddress"])
        self.assertNotIn("ValidUntil", req["InstanceMarketOptions"]["SpotOptions"])

    def test_future_sentinel_stops_before_snapshot_and_aws(self):
        target = common.data(self.config["panel"]["path"])
        good = launch.prepare(self.spec)[2]
        self.assertEqual(good["input/panel.parquet"], target.read_bytes())
        for future in (date(2023, 11, 7), date(2026, 6, 1)):
            bad = parquet([date(2023, 11, 5), future])
            target.write_bytes(bad)
            self.config["panel"]["sha256"] = common.digest(bad)
            common.data(self.spec["config"]).write_bytes(common.encode(self.config))
            with patch.object(common, "digest", side_effect=AssertionError("body reached")), \
                 patch.object(launch, "aws_clients", side_effect=AssertionError("AWS reached")):
                with self.assertRaisesRegex(ValueError, "out of bounds"):
                    launch.prepare(self.spec)
        # Bypassing footer alone is still stopped by row-level date verification.
        with patch.object(common, "footer", return_value={"rows": 2, "min_close": "2023-11-05", "max_close": "2023-11-06"}):
            with self.assertRaisesRegex(ValueError, "out of bounds"):
                common.panel_snapshot(self.config)
        # Only bypassing both footer and row-level checks admits the exact sentinel.
        fake_meta = {"rows": 2, "min_close": "2023-11-05", "max_close": "2023-11-06"}
        with patch.object(common, "footer", return_value=fake_meta), \
             patch.object(common, "verify_panel_dates", return_value=fake_meta):
            self.assertEqual(common.panel_snapshot(self.config)[0], bad)

    def test_unknown_dates_null_dates_wrong_root_and_market_cutoffs(self):
        limit = date(2018, 10, 26)
        for blob in (parquet([limit], stats=False), parquet([limit, None]),
                     parquet([limit, date(2018, 10, 27)])):
            with self.assertRaises(ValueError):
                common.footer(BytesIO(blob), limit)
        for market in ("us", "kr"):
            self.assertEqual(common.train_cutoff(dict(market=market, train_end=str(limit))), limit)
            with self.assertRaises(ValueError):
                common.train_cutoff(dict(market=market, train_end="2018-10-27"))
        with patch.dict(os.environ, {"TRADING_DATA_DIR": ""}):
            with self.assertRaises(RuntimeError):
                common.data(self.root)
        link = self.root / "ba5_link"
        link.symlink_to(common.data(self.config["panel"]["path"]))
        with self.assertRaisesRegex(RuntimeError, "symlink"):
            common.data(link)

    def test_footer_reads_only_metadata_at_cutoff_mutation(self):
        import struct

        raw = parquet([date(2023, 11, 7)])
        footer_start = len(raw) - 8 - struct.unpack("<I", raw[-8:-4])[0]

        class Fence(BytesIO):
            def read(self, size=-1):
                start = self.tell()
                if (start, size) != (0, 4) and (start < footer_start or size < 0):
                    raise AssertionError("row pages read")
                return super().read(size)

        with self.assertRaisesRegex(ValueError, "out of bounds"):
            common.footer(Fence(raw), date(2023, 11, 6))

    def test_paired_survivorship_and_sdk_request(self):
        import boto3
        from botocore.stub import Stubber

        plan, _, _, boot = launch.prepare(self.spec)
        ec2 = boto3.client("ec2", region_name="us-east-1",
                           aws_access_key_id="mock", aws_secret_access_key="mock")
        request = launch.request(plan, boot, 9999, 0)
        with Stubber(ec2) as stub:
            stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-123"}]}, request)
            ec2.run_instances(**request)
            stub.assert_no_pending_responses()

        output = self.root / "ba5_paired"
        output.mkdir()
        for n, expected in chunks(self.config):
            rows = []
            for cid, cell in expected:
                net = .16 if cell["mode"] == "survivor_only" else .06
                rows.append(dict(id=cid, status="ok", metrics=dict(
                    net=net, excess=.05, time=[.04, .05], symbols=[.04, .05],
                    concentration=[.5], sharpe=1., mdd=.1,
                    null_exceed=0, dsr={"dsr": .96}, forced_delist_exits=0)))
            write_chunk(output / f"ba1_part_{n:08d}.parquet", rows, plan["batch"])
        from ba1_batch import aggregate
        from ba5_collect import write_catalog

        report = aggregate(self.config, output, 2, plan["batch"])
        catalog = pq.read_table(output / write_catalog(self.config, output, plan["batch"]))
        self.assertEqual(catalog.num_rows, 12)
        self.assertEqual(catalog["SURVIVORSHIP_FLAG"].to_pylist(), [True] * 12)
        self.assertEqual(report["cells_counted_in_denominator"], 12)
        self.assertTrue(all(row["SURVIVORSHIP_FLAG"] for row in report["cells"]))
        self.assertTrue(all(not row["g_eligible"] for row in report["cells"]))
        self.assertEqual(report["gate_pass_counts"]["benchmark"], 12)
        if os.environ.get("BA5_SMOKE_REPORT"):
            common.atomic(common.data(os.environ["BA5_SMOKE_REPORT"]), common.encode({
                "synthetic_fixture": report, "cells_counted_in_denominator": 0,
                "actual_market_cells": 0, "aws_calls": 0,
            }))

    def test_checkpoint_roundtrip_partial_and_resume(self):
        bucket = MemoryS3()
        store = common.Store(bucket, self.spec)
        plan, _, _, _ = launch.prepare(self.spec)
        one, two, local = (self.root / name for name in ("ba5_first", "ba5_second", "ba5_local"))
        for path in (one, two):
            path.mkdir()
        expected = {f"ba1_part_{n:08d}.parquet": cells for n, cells in chunks(self.config)}
        first, second = sorted(expected)
        write_chunk(one / first, [dict(id=cid, status="failed", error="synthetic")
                                  for cid, _ in expected[first]], plan["batch"])
        published = set()
        publish(store, one, expected, published, plan["batch"])
        publish(store, one, expected, published, plan["batch"])
        restored = restore(store, two, expected, plan["batch"])
        self.assertEqual(restored, {first})
        partial = collect(store, self.config, local, plan["batch"], 2)
        self.assertEqual(partial["status_counts"], {"failed": 6, "missing": 6})
        self.assertEqual(partial["cells_counted_in_denominator"], 12)
        self.assertTrue(all(row["g_eligible"] is False for row in partial["cells"]))
        write_chunk(two / second, [dict(id=cid, status="failed", error="synthetic")
                                   for cid, _ in expected[second]], plan["batch"])
        publish(store, two, expected, restored, plan["batch"])
        finished = collect(store, self.config, local, plan["batch"], 2)
        self.assertTrue(finished["complete"])
        self.assertEqual(finished["status_counts"], {"failed": 12})
        self.assertEqual(finished, collect(store, self.config, local, plan["batch"], 2))
        key = store.prefix + "results/" + second
        blob, metadata = bucket.objects[key]
        bucket.objects[key] = (blob[:-1] + bytes([blob[-1] ^ 1]), metadata)
        with self.assertRaisesRegex(ValueError, "checksum"):
            collect(store, self.config, local, plan["batch"], 2)

    def test_spot_accepted_worker_is_not_restarted(self):
        ec2, store = Mock(), Mock()
        ids = iter(["i-first", "i-second"])
        ec2.run_instances.side_effect = lambda **_: {"Instances": [{"InstanceId": next(ids)}]}
        ec2.describe_instances.return_value = {"Reservations": [{"Instances": [
            {"State": {"Name": "terminated"}}]}]}
        store.keys.side_effect = [[], [], ["results/done.json"]]
        plan, _, _, boot = launch.prepare(self.spec)
        known = set()
        with patch.object(launch, "tagged", return_value=[]):
            launch.supervise(ec2, store, plan, boot, 1000, known, clock=lambda: 800, sleep=Mock())
        calls = [call.kwargs for call in ec2.run_instances.call_args_list]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["InstanceMarketOptions"]["SpotOptions"]["MaxPrice"], "0.30")
        self.assertEqual(known, set())
        ec2.reset_mock()
        launch.supervise(ec2, store, plan, boot, 1000, known, clock=lambda: 900, sleep=Mock())
        ec2.run_instances.assert_not_called()

    def test_budget_reduces_deadline_and_rejects_infeasible_specs(self):
        spec = dict(self.spec, budget_usd="0.215")
        seconds, cost = limits(spec)
        self.assertEqual(seconds, 360)
        self.assertLessEqual(float(cost), .215)
        with self.assertRaises(ValueError):
            limits(dict(spec, budget_usd="0.11"))
        with self.assertRaises(ValueError):
            limits(dict(spec, spot_usd_hour="NaN"))

    def test_controller_run_collect_and_purge_with_mock_clients(self):
        plan, config, payloads, boot = launch.prepare(self.spec)
        s3, ec2, sts = MemoryS3(), Mock(), Mock()
        sts.get_caller_identity.return_value = {"Account": plan["account"]}
        from time import time
        plan["train_source"] = {"synthetic": True}
        authority = Mock(claims={"deadline": int(time()) + 3600, "cleanup_until": int(time()) + 3900})

        def mock_work(_ec2, store, *_, **__):
            for number, expected in chunks(config):
                filename = f"ba1_part_{number:08d}.parquet"
                local = self.root / filename
                write_chunk(local, [dict(id=cid, status="failed", error="synthetic")
                                    for cid, _ in expected], plan["batch"])
                store.put("results/" + filename, local.read_bytes(), exclusive=True)

        # Redirect only the two local controller output locations into the test root.
        real_data = common.data
        def under_fixture(path):
            if str(path).startswith("cache/ba5_runs/"):
                return real_data(self.root / "ba5_results")
            return real_data(path)

        def clients(_region, *names, **kwargs):
            return tuple({"ec2": ec2, "s3": s3, "sts": sts, "scheduler": Mock()}[name] for name in names)

        with patch.object(launch, "aws_clients", side_effect=clients), \
             patch.object(launch, "Authority", return_value=authority), \
             patch.object(launch, "verify_train_source"), \
             patch("ba5_collect.verify_train_source", return_value={"min_close": "2023-11-05"}), \
             patch.object(launch, "data", side_effect=under_fixture), \
             patch.object(launch, "check_infrastructure"), \
             patch.object(launch, "check_watchdog"), \
             patch.object(launch, "supervise", side_effect=mock_work), \
             patch.object(launch, "terminate") as stopped:
            report = launch.execute(plan, config, payloads, boot, int(time()) + 3600)
            self.assertEqual(report["status_counts"], {"failed": 12})
            self.assertEqual(set(s3.objects), {"ba5/ba5-smoke/claim.json"})
            with self.assertRaisesRegex(ValueError, "already contains"):
                launch.execute(plan, config, payloads, boot, int(time()) + 3600)
            again = launch.execute(plan, config, payloads, boot, 0, cleanup=True)
            self.assertEqual(report, again)
            self.assertEqual(stopped.call_count, 2)

    def test_packaged_imports_offline(self):
        import subprocess
        import tarfile

        bundle, _, _ = launch.code_bundle()
        with tarfile.open(fileobj=BytesIO(bundle)) as archive:
            for member in archive:
                target = self.root / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.extractfile(member).read())
        runner = self.root / "scratchpad/strategy_bt/harness"
        subprocess.run([str(common.REPO / ".venv/bin/python"), "-B", "-c",
                        "import ba5_worker, ba2_registry, ba2_adapters, ba4_registry, ba4_signals; "
                        "assert ba2_registry.list_plugins() and ba4_registry.NEW_PLUGINS"],
                       cwd=runner, check=True)

    def test_teardown_tags_and_orphans(self):
        ec2 = Mock()
        tags = [{"Key": "Project", "Value": "CoinTradeBA5"}, {"Key": "BA5Run", "Value": "ba5-smoke"}]
        pages = {
            "describe_instances": iter([[{"Reservations": [{"Instances": [
                {"InstanceId": "i-0123456789abcdef0", "State": {"Name": "running"}, "Tags": tags}]}]}],
                *([[{"Reservations": []}]] * 5)]),
            "describe_spot_instance_requests": iter([[{"SpotInstanceRequests": [
                {"SpotInstanceRequestId": "sir-0123abcd", "Tags": tags}]}], *([[{"SpotInstanceRequests": []}]] * 5)]),
            "describe_volumes": iter([[{"Volumes": [
                {"VolumeId": "vol-0123456789abcdef0", "State": "available", "Attachments": [], "Tags": tags}]}],
                [{"Volumes": []}]]),
            "describe_network_interfaces": iter([[{"NetworkInterfaces": [
                {"NetworkInterfaceId": "eni-0123456789abcdef0", "Status": "available", "TagSet": tags}]}],
                [{"NetworkInterfaces": []}]]),
        }

        def paginator(operation):
            def page(*, Filters):
                self.assertIn({"Name": "tag:BA5Run", "Values": ["ba5-smoke"]}, Filters)
                self.assertIn({"Name": "tag:Project", "Values": ["CoinTradeBA5"]}, Filters)
                return next(pages[operation])
            return Mock(paginate=page)

        ec2.get_paginator.side_effect = paginator
        terminate(ec2, "ba5-smoke", sleep=Mock())
        ec2.cancel_spot_instance_requests.assert_called_once_with(SpotInstanceRequestIds=["sir-0123abcd"])
        ec2.terminate_instances.assert_called_once_with(InstanceIds=["i-0123456789abcdef0"])
        ec2.delete_volume.assert_called_once_with(VolumeId="vol-0123456789abcdef0")
        ec2.delete_network_interface.assert_called_once_with(NetworkInterfaceId="eni-0123456789abcdef0")


if __name__ == "__main__":
    unittest.main()
