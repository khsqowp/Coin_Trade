"""Synthetic tests. AWS CLI subprocess creation is forbidden during the suite."""
import argparse
import base64
from decimal import Decimal
import io
import json
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import audit
from common import Aws, AwsError, ROOT, STAGED_BUCKET, spend, workspace
import launch
from runner import SMOKE_LIMIT, STAGED_MANIFEST, main as runner_main, run
from storage import LocalStorage, S3Storage, checksum64, fingerprint, publish
from teardown import cleanup, main as teardown_main
import upload

BUCKET = "coin-trade-sprint-123456789012-test0001"
RUN = "smoke-test-01"


class SprintTest(unittest.TestCase):
    def setUp(self):
        runtime = workspace(".runtime")
        runtime.mkdir(mode=0o700, exist_ok=True)
        temporary = TemporaryDirectory(dir=runtime)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.sample = self.root / "input"
        self.sample.write_bytes(launch.FIXTURE)
        self.info = fingerprint(self.sample)
        self.args = argparse.Namespace(run_id=RUN, ami="ami-" + "a" * 17,
                                       subnet="subnet-" + "b" * 17,
                                       security_group="sg-" + "c" * 17,
                                       spot_hour_usd=Decimal("0.50"))
        blocker = patch.object(Aws, "call", side_effect=AssertionError("AWS must remain offline"))
        blocker.start()
        self.addCleanup(blocker.stop)

    def test_dry_run_commands(self):
        cases = [
            (launch.main, ["--run-id", RUN, "--ami", self.args.ami,
                           "--subnet", self.args.subnet, "--security-group",
                           self.args.security_group, "--spot-hour-usd", "0.50"]),
            (audit.main, []),
            (runner_main, ["--input", "raw/source", "--result", "results/smoke",
                          "--bucket", BUCKET]),
            (teardown_main, ["--run-id", RUN]),
        ]
        for main, args in cases:
            with self.subTest(main=main), patch("sys.argv", ["tool", *args]), \
                    patch("sys.stdout", new=io.StringIO()), patch("common.shutil.which") as cli:
                main()
                cli.assert_not_called()

    def test_spend_guard(self):
        amount = launch.reserve(self.args)
        self.assertLess(amount, Decimal("5"))
        for raw in (None, "NaN", "Infinity", "-1", "5.01", "0.01"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                spend(argparse.Namespace(yes_spend=True,
                                         max_cost_usd=None if raw is None else Decimal(raw)),
                      amount, launch.MAX_COST_USD)
        self.assertFalse(spend(argparse.Namespace(yes_spend=False, max_cost_usd=Decimal("5")),
                               amount, launch.MAX_COST_USD))

    def test_price_guard(self):
        for price in ("NaN", "0", "0.50001", "0.012345"):
            with self.subTest(price=price), self.assertRaises(ValueError):
                self.args.spot_hour_usd = Decimal(price)
                launch.reserve(self.args)

    def test_manifest_upload_runner_retry(self):
        selection = self.root / "selection"
        selection.write_text("external/crypto/synthetic.parquet\n")
        manifest = self.root / "manifest.json"
        key = "raw/crypto/synthetic.parquet"
        with patch.object(upload, "source_entry", return_value=(self.sample, key)):
            upload.build_manifest(selection, manifest)
            entries = upload.read_manifest(manifest)
        storage = LocalStorage(self.root / "store")
        upload.stage(storage, entries)
        upload.stage(storage, entries)
        run(storage, key, "results/smoke/receipt.json")
        run(storage, key, "results/smoke/receipt.json")
        receipt = json.loads((storage.root / "results/smoke/receipt.json").read_text())
        self.assertEqual(receipt, {"input": key, **self.info})
        self.assertEqual(len(entries), 2)

    def test_upload_dry_run_and_changed_source(self):
        manifest = self.root / "manifest.json"
        manifest.write_text("[]")
        entries = {"raw/input": (self.sample, self.info)}
        with patch.object(upload, "read_manifest", return_value=entries), \
                patch("sys.argv", ["upload", "--manifest", str(manifest), "--bucket", BUCKET]), \
                patch("sys.stdout", new=io.StringIO()), patch("common.shutil.which") as cli:
            upload.main()
            cli.assert_not_called()
        self.sample.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            upload.verify_sources(entries)
        self.assertFalse((self.root / "store").exists())

    def test_conflicting_upload(self):
        storage = LocalStorage(self.root / "store")
        publish(storage, "raw/a", self.sample, self.info)
        other = self.root / "other"
        other.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            publish(storage, "raw/a", other, fingerprint(other))
        self.assertEqual(storage.head("raw/a"), self.info)

    def test_path_guards(self):
        storage = LocalStorage(self.root / "store")
        with self.assertRaises(ValueError):
            storage.head("../outside")
        link = self.root / "link"
        link.symlink_to(self.sample)
        with self.assertRaises(RuntimeError):
            workspace(link)
        with patch.dict("os.environ", {"TRADING_DATA_DIR": ""}):
            with self.assertRaises(RuntimeError):
                workspace(self.sample)

    def test_s3_put_and_verified_head(self):
        aws = Mock()
        aws.call.side_effect = [AwsError("s3api", "head-object", "404"), {},
                                {"ContentLength": self.info["size"],
                                 "ChecksumSHA256": checksum64(self.info),
                                 "Metadata": {"sha256": self.info["sha256"]}}]
        publish(S3Storage(aws, BUCKET), "raw/a", self.sample, self.info)
        calls = [call.args for call in aws.call.call_args_list]
        self.assertEqual([call[1] for call in calls],
                         ["head-object", "put-object", "head-object"])
        self.assertIn("--if-none-match", calls[1])
        self.assertIn(checksum64(self.info), calls[1])
        self.assertIn("--expected-bucket-owner", calls[2])

    def test_s3_rejects_wrong_service_checksum(self):
        aws = Mock()
        aws.call.return_value = {"ContentLength": self.info["size"], "ChecksumSHA256": "wrong",
                                 "Metadata": {"sha256": self.info["sha256"]}}
        with self.assertRaises(ValueError):
            S3Storage(aws, BUCKET).head("raw/a")

    def test_staged_bucket_smoke_checks_pinned_bytes_before_publishing(self):
        key = "raw/synthetic"
        receipt = "results/smoke/receipt.json"
        for payload in (launch.FIXTURE, b"corrupt"):
            with self.subTest(payload=payload):
                aws = Mock()
                objects = {}

                def call(_service, action, *_options):
                    _, bucket, _, owner, _, object_name, *options = _options
                    self.assertEqual((bucket, owner), (STAGED_BUCKET, upload.OWNER))
                    if action == "head-object" and object_name == key:
                        return {"ContentLength": self.info["size"], "ChecksumCRC32": "test",
                                "Metadata": {"sha256": self.info["sha256"]}}
                    if action == "get-object":
                        self.assertEqual(object_name, key)
                        Path(options[-1]).write_bytes(payload)
                        return {}
                    self.assertEqual(object_name, receipt)
                    if action == "put-object":
                        self.assertEqual(options[2:4], ["--if-none-match", "*"])
                        objects[object_name] = fingerprint(options[1])
                        return {}
                    if object_name not in objects:
                        raise AwsError("s3api", "head-object", "404")
                    info = objects[object_name]
                    return {"ContentLength": info["size"], "ChecksumSHA256": checksum64(info),
                            "Metadata": {"sha256": info["sha256"]}}

                aws.call.side_effect = call
                storage = S3Storage(aws, STAGED_BUCKET)
                if payload == launch.FIXTURE:
                    run(storage, key, receipt, expected=self.info)
                    self.assertIn(receipt, objects)
                else:
                    with self.assertRaisesRegex(ValueError, "checksum"):
                        run(storage, key, receipt, expected=self.info)
                    self.assertFalse(objects)

    def test_only_pinned_manifest_can_exceed_regular_smoke_limit(self):
        large = self.root / "synthetic-manifest"
        large.write_bytes(b"x" * (SMOKE_LIMIT + 1))
        storage = LocalStorage(self.root / "store")
        expected = fingerprint(large)
        for key in (STAGED_MANIFEST, "raw/large"):
            storage.put(key, large, expected)
        with self.assertRaisesRegex(ValueError, "pinned"):
            run(storage, STAGED_MANIFEST, "results/smoke")
        with self.assertRaisesRegex(ValueError, "size limit"):
            run(storage, "raw/large", "results/smoke", expected=expected)
        run(storage, STAGED_MANIFEST, "results/smoke", expected=expected)
        self.assertIsNotNone(storage.head("results/smoke"))

    def test_staged_bucket_rejects_unpinned_or_mismatched_raw_head(self):
        aws = Mock()
        aws.call.return_value = {"ContentLength": self.info["size"], "ChecksumCRC32": "test",
                                 "Metadata": {"sha256": self.info["sha256"]}}
        storage = S3Storage(aws, STAGED_BUCKET)
        with self.assertRaisesRegex(ValueError, "service checksum"):
            storage.head("raw/synthetic")
        with self.assertRaisesRegex(ValueError, "pinned"):
            storage.head("raw/synthetic", expected={**self.info, "sha256": "0" * 64})

    def test_conditional_claim_distinguishes_winner_conflict_and_unknown(self):
        key = "claims/synthetic/job.json"
        aws = Mock()
        aws.call.side_effect = [{}, AwsError("s3api", "put-object", "412"),
                                AwsError("s3api", "put-object", "409")]
        storage = S3Storage(aws, STAGED_BUCKET)
        self.assertTrue(storage.put(key, self.sample, self.info))
        self.assertFalse(storage.put(key, self.sample, self.info))
        with self.assertRaisesRegex(AwsError, "409"):
            storage.put(key, self.sample, self.info)
        for attempt in aws.call.call_args_list:
            self.assertIn(key, attempt.args)
            self.assertEqual(attempt.args[attempt.args.index("--if-none-match") + 1], "*")
        local = LocalStorage(self.root / "claims-store")
        self.assertTrue(local.put(key, self.sample, self.info))
        self.assertFalse(local.put(key, self.sample, self.info))

    def test_checkpoint_bytes_are_immutable_but_runner_has_no_resume_entry_point(self):
        storage = LocalStorage(self.root / "store")
        key = "checkpoints/synthetic/job/g1/chunk-001"
        publish(storage, key, self.sample, self.info)
        publish(storage, key, self.sample, self.info)
        restored = self.root / "restored"
        storage.get(key, restored)
        self.assertEqual(fingerprint(restored), self.info)
        with patch("sys.argv", ["runner", "--local-store", str(storage.root),
                                "--input", "raw/synthetic", "--result", "results/smoke",
                                "--resume", key]), patch("sys.stderr", new=io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                runner_main()
            self.assertEqual(error.exception.code, 2)

    def test_lane_samples_are_drafts_and_runner_rejects_batch_submission(self):
        cases = (("jobs_F_COMBO_SENSITIVITY_20261205.sample.jsonl", 4, list, 0),
                 ("jobs_G_NEW_FAMILIES_20261205.sample.jsonl", 30, dict, 48))
        for name, count, slice_type, contribution in cases:
            with self.subTest(name=name):
                path = workspace(ROOT / name)
                jobs = [json.loads(line) for line in path.read_text().splitlines()]
                self.assertEqual(len(jobs), count)
                self.assertEqual(sum(job.get("denominator_contribution", 0) for job in jobs),
                                 contribution)
                seen = set()
                for job in jobs:
                    self.assertIs(job["draft"], True)
                    self.assertIsInstance(job["param_slice"], slice_type)
                    self.assertTrue(set(job["depends_on"]) <= seen)
                    self.assertNotIn(job["job_id"], seen)
                    seen.add(job["job_id"])
                with patch("sys.argv", ["runner", "--jobs", str(path), "--bucket", STAGED_BUCKET,
                                        "--input", "raw/synthetic", "--result", "results/smoke",
                                        "--yes-spend", "--max-cost-usd", "1"]), \
                        patch("sys.stderr", new=io.StringIO()), patch("runner.Aws") as aws:
                    with self.assertRaises(SystemExit) as error:
                        runner_main()
                    self.assertEqual(error.exception.code, 2)
                    aws.assert_not_called()

    def test_sprint_multipart_and_head(self):
        stamp = upload.source_stamp(self.sample)
        source = Mock()
        source.stat.return_value = self.sample.stat()
        client = Mock()
        client.head_object.side_effect = [
            upload_test_missing(),
            {"ContentLength": 9_546_553_626, "Metadata": {"sha256": self.info["sha256"]}},
        ]
        info = {**self.info, "size": 9_546_553_626}
        counts = upload.stage_sprint(client, {"raw/large": (source, info)}, {"raw/large": stamp})
        self.assertEqual(counts, {"matched": 1})
        call = client.upload_file.call_args
        self.assertEqual(call.args[1:], (upload.BUCKET, "raw/large"))
        self.assertEqual(call.kwargs["ExtraArgs"]["ExpectedBucketOwner"], upload.OWNER)
        config = call.kwargs["Config"]
        self.assertLess(config.multipart_threshold, info["size"])
        self.assertEqual(config.max_concurrency, 8)

    def test_sprint_mismatch_preserves_existing_object(self):
        client = Mock()
        client.head_object.return_value = {"ContentLength": 0, "Metadata": {}}
        status = upload.stage_object(client, "raw/small", self.sample, self.info,
                                     upload.source_stamp(self.sample), Mock())
        self.assertEqual(status, "mismatch")
        client.upload_file.assert_not_called()

    def test_sprint_csv_publication(self):
        key = "raw/tick/symbol=BTC/date=2026-11-05/sample.parquet"
        client = Mock()
        head = client.head_object
        head.side_effect = [upload_test_missing(), {"ContentLength": 0, "Metadata": {}}]

        def put(**kwargs):
            body = kwargs["Body"]
            self.assertIn(f"{key},{self.info['size']},{self.info['sha256']}".encode(), body)
            self.assertEqual(kwargs["Key"], "manifest/MANIFEST.csv")
            head.side_effect = None
            head.return_value = {"ContentLength": len(body), "Metadata": kwargs["Metadata"]}

        client.put_object.side_effect = put
        entries = {key: (self.sample, self.info)}
        self.assertEqual(upload.publish_csv(client, entries), upload.publish_csv(client, entries))
        client.put_object.assert_called_once()

    def test_forbidden_mutations(self):
        aws = Aws.__new__(Aws)
        with patch.object(Aws, "call", original_aws_call):
            for service, action in (("ec2", "create-nat-gateway"), ("ec2", "allocate-address"),
                                    ("elb", "create-load-balancer"),
                                    ("rds", "create-db-instance")):
                with self.assertRaises(ValueError):
                    aws.call(service, action)

    def test_launch_request_and_guest(self):
        spec = launch.parameters(self.args, "/dev/sda1")
        self.assertEqual((spec["MinCount"], spec["MaxCount"]), (1, 1))
        self.assertEqual(spec["InstanceInitiatedShutdownBehavior"], "terminate")
        self.assertTrue(spec["BlockDeviceMappings"][0]["Ebs"]["DeleteOnTermination"])
        self.assertFalse(spec["NetworkInterfaces"][0]["AssociatePublicIpAddress"])
        self.assertEqual(spec["TagSpecifications"][0]["Tags"][0],
                         {"Key": "project", "Value": "sprint"})
        self.assertEqual(spec["InstanceMarketOptions"]["SpotOptions"]["SpotInstanceType"],
                         "one-time")
        script = base64.b64decode(spec["UserData"]).decode()
        uptime = self.root / "uptime"
        uptime.write_text("100.0 100.0\n")
        console = self.root / "console"
        commands = self.root / "commands"
        script = script.replace("/proc/uptime", shlex.quote(str(uptime))).replace(
            "/dev/console", shlex.quote(str(console)))
        safe_functions = f'shutdown() {{ echo "$*" >> {shlex.quote(str(commands))}; }}\nsleep() {{ :; }}\n'
        subprocess.run(["bash"], input=safe_functions + script, text=True, check=True,
                       cwd=self.root, env={"PATH": "/usr/bin:/bin",
                                           "TRADING_DATA_DIR": str(upload.data_root())})
        self.assertEqual(console.read_text().strip(), f"{launch.SMOKE_MARKER} {RUN}")
        self.assertEqual(commands.read_text().splitlines(), ["-P +27", "-P now"])

    def test_launch_success_and_error_cleanup(self):
        for index, error in enumerate((None, RuntimeError("console failure"))):
            self.args.run_id = f"{RUN}-{index}-{self.root.name.lower().replace('_', 'a')}"
            state = workspace(f".runtime/{self.args.run_id}.submitted")
            self.addCleanup(state.unlink, missing_ok=True)
            aws = Mock()
            aws.call.return_value = {"Instances": [{"InstanceId": "i-synthetic"}]}
            with patch.object(launch, "inspect_placement", return_value="/dev/sda1"), \
                    patch.object(launch, "instances", return_value=[]), \
                    patch.object(launch, "requests", return_value=[]), \
                    patch.object(launch, "await_marker", side_effect=error), \
                    patch.object(launch, "cleanup") as teardown:
                if error:
                    with self.assertRaises(RuntimeError):
                        launch.launch(aws, self.args)
                else:
                    launch.launch(aws, self.args)
                teardown.assert_called_once_with(aws, self.args.run_id, ["i-synthetic"])

    def test_teardown_cancels_before_termination(self):
        aws = Mock()
        with patch("teardown.requests", side_effect=[
                    [{"SpotInstanceRequestId": "sir-test"}], [], [], []]), \
                patch("teardown.instances", side_effect=[[
                    {"InstanceId": "i-test", "State": {"Name": "running"}}], [], [], []]), \
                patch("teardown.time.sleep"):
            cleanup(aws, RUN)
        self.assertEqual([call.args[1] for call in aws.call.call_args_list],
                         ["cancel-spot-instance-requests", "terminate-instances"])

    def test_cancel_error_still_terminates_known_instance(self):
        aws = Mock()
        aws.call.side_effect = [RuntimeError("cannot cancel"), {}]
        with patch("teardown.requests", return_value=[{"SpotInstanceRequestId": "sir-test"}]):
            with self.assertRaises(RuntimeError):
                cleanup(aws, RUN, ["i-known"])
        self.assertEqual(aws.call.call_args.args,
                         ("ec2", "terminate-instances", "--instance-ids", "i-known"))

    def test_audit_keeps_shared_counts_separate(self):
        aws = Mock()
        aws.call.side_effect = [
            {"Reservations": []}, {"SpotInstanceRequests": []}, {"Buckets": [{"Name": BUCKET}]},
            {"Volumes": []}, {"Snapshots": []}, {"Addresses": [{}]},
            {"NatGateways": [{"State": "deleted"}]}, {"LoadBalancerDescriptions": []},
            {"LoadBalancers": []}, {"DBInstances": []}, {"DBClusters": []},
        ]
        report = audit.inventory(aws)
        self.assertEqual(report["sprint_buckets"], [BUCKET])
        self.assertEqual(report["Addresses"], 1)
        self.assertEqual(report["NatGateways"], 0)


def upload_test_missing():
    from botocore.exceptions import ClientError

    return ClientError({"Error": {"Code": "404"}}, "HeadObject")


original_aws_call = Aws.call

if __name__ == "__main__":
    unittest.main()
