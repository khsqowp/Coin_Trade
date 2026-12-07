"""Y4 offline tests: Lambda-layout import, runbook commands, signer, AMI manifest, setup dry run.

No AWS client is created, no network is opened (audit hook), and no market data is read.
"""
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import zipfile

import ba5_authority as auth
import ba5_common as common
import ba5_cost
import ba5_launch as launch
import ba5_watchdog
import y4_ami_manifest as manifest
import y4_setup_aws as setup
import y4_signer as signer

HARNESS = Path(__file__).resolve().parent
RUNBOOK = HARNESS / "AWS_RUNBOOK_20261207.md"
OPENSSL = "/usr/bin/openssl"

SHALLOW_CHECK = r'''
import sys

def _no_network(event, _args):
    if event in {"socket.__new__", "socket.connect", "socket.getaddrinfo", "socket.gethostbyname"}:
        raise RuntimeError("network blocked: " + event)

sys.addaudithook(_no_network)
sys.path.insert(0, sys.argv[1])
import ba5_authority, ba5_common, ba5_watchdog, research_paths
assert ba5_common.REPO is None and ba5_authority.TRUST_KEY is None and research_paths.REPO_ROOT is None
assert ba5_watchdog.HANDLER == "ba5_watchdog.handler"
try:
    research_paths.require_within_repository("/var/task/x")
except RuntimeError:
    pass
else:
    raise SystemExit("repository guard did not refuse")
try:
    ba5_authority.signed({"claims": {"purpose": "ba5-execution/v1"}, "signature": "ab" * 256},
                         "ba5-execution/v1")
except PermissionError:
    pass
else:
    raise SystemExit("missing trust key did not refuse")
print("IMPORT_OK")
'''


def openssl(*args, payload=None):
    return subprocess.run([OPENSSL, *args], input=payload, capture_output=True, check=True,
                          timeout=120).stdout


def fake_root_stat(original, trusted):
    """Report root ownership only for the trust key descriptor; other files stay real."""
    trusted = str(Path(trusted).resolve())

    def fstat(handle):
        info = original(handle)
        if Path(f"/proc/self/fd/{handle}").resolve() != Path(trusted):
            return info
        return type("Stat", (), {"st_mode": info.st_mode, "st_uid": 0, "st_size": info.st_size})()
    return fstat


class ShallowLayoutTests(unittest.TestCase):
    def setUp(self):
        # A directory directly under /tmp gives the same shallow depth as Lambda's /var/task.
        self.temp = tempfile.TemporaryDirectory(prefix="y4_var_task_", dir="/tmp")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        private = openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
        self.public = openssl("pkey", "-pubout", payload=private)

    def test_watchdog_bundle_imports_from_lambda_layout(self):
        """The shipped Lambda ZIP must import with no repository above /var/task and no network."""
        with zipfile.ZipFile(BytesIO(ba5_watchdog.bundle(self.public))) as archive:
            archive.extractall(self.root)
        result = subprocess.run([sys.executable, "-B", "-c", SHALLOW_CHECK, str(self.root)],
                                capture_output=True, text=True, timeout=120, cwd=self.root)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertIn("IMPORT_OK", result.stdout)

    def test_flat_import_without_bundle_uses_same_guards(self):
        flat = self.root
        for name in ("ba5_watchdog.py", "ba5_authority.py", "ba5_common.py", "ba5_cost.py",
                     "ba5_teardown.py"):
            (flat / name).write_bytes((HARNESS / name).read_bytes())
        (flat / "research_paths.py").write_bytes(
            (HARNESS.parent / "orderblock_loop" / "research_paths.py").read_bytes())
        (flat / "ba5_watchdog_public.pem").write_bytes(self.public)
        result = subprocess.run([sys.executable, "-B", "-c", SHALLOW_CHECK, str(flat)],
                                capture_output=True, text=True, timeout=120, cwd=self.root)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])


class RunbookTests(unittest.TestCase):
    def runbook_commands(self):
        text = RUNBOOK.read_text()
        blocks = re.findall(r"```bash\n(.*?)```", text, re.S)
        return [line.strip() for block in blocks for line in block.splitlines()
                if "scratchpad/strategy_bt/harness/" in line]

    def parse(self, command):
        tokens = shlex.split(command)
        index = next(i for i, token in enumerate(tokens) if token.endswith(".py"))
        name, args = Path(tokens[index]).name, tokens[index + 1:]
        if name == "ba5_launch.py":
            parser = launch.build_parser()
            namespace = parser.parse_args(args)
            launch.check_args(parser, namespace)
            return name, namespace
        builders = {"y4_signer.py": signer.build_parser, "y4_ami_manifest.py": manifest.build_parser,
                    "y4_setup_aws.py": setup.build_parser}
        return name, builders[name]().parse_args(args)

    def test_every_documented_command_parses_against_code(self):
        commands = self.runbook_commands()
        self.assertTrue(commands)
        parsed = [self.parse(command) for command in commands]
        names = [name for name, _ in parsed]
        self.assertIn("ba5_launch.py", names)
        self.assertIn("y4_signer.py", names)
        self.assertIn("y4_ami_manifest.py", names)
        self.assertNotIn("ba5_teardown.py", names)

    def test_execute_and_recovery_commands_carry_required_flags(self):
        parsed = [args for name, args in (self.parse(c) for c in self.runbook_commands())
                  if name == "ba5_launch.py"]
        execute = [a for a in parsed if a.execute and not a.cleanup]
        recovery = [a for a in parsed if a.cleanup]
        plan = [a for a in parsed if not a.execute and a.plan_out]
        self.assertTrue(execute and recovery and plan)
        for args in execute:
            self.assertTrue(args.train_source and args.approval_file)
        for args in recovery:
            self.assertTrue(args.recovery_plan and args.execute and args.approval_file)
        for args in plan:
            self.assertTrue(args.train_source)

    def test_example_spec_passes_the_launcher_gate(self):
        blocks = re.findall(r"```json\n(.*?)```", RUNBOOK.read_text(), re.S)
        spec = next(json.loads(b) for b in blocks if '"run_id"' in b)
        self.assertEqual(set(spec), set(launch.PATTERNS) | {
            "config", "instance_type", "shards", "attempts", "timeout_seconds", "disk_gib",
            "spot_usd_hour", "budget_usd", "overhead_reserve_usd"})
        launch.settings(spec)


class SignerTests(unittest.TestCase):
    def setUp(self):
        self.keys = tempfile.TemporaryDirectory(prefix="y4_keys_")
        self.addCleanup(self.keys.cleanup)
        keys = Path(self.keys.name)
        self.private = keys / "approval_private.pem"
        self.public = keys / "approval_public.pem"
        self.private.write_bytes(openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072"))
        self.private.chmod(0o600)
        self.public.write_bytes(openssl("pkey", "-pubout", "-in", str(self.private)))
        self.public.chmod(0o644)
        self.work = tempfile.TemporaryDirectory(prefix="y4_test_", dir=common.data("."))
        self.addCleanup(self.work.cleanup)
        self.rel = Path(self.work.name).relative_to(common.data("."))
        self.spec = dict(region="us-east-1", bucket="ba5-example-training", account="123456789012",
                         run_id="ba5-smoke", ami="ami-12345678", subnet="subnet-12345678",
                         security_group="sg-12345678", profile="BA5Worker", device="/dev/sda1",
                         shards=2, attempts=2, disk_gib=64, instance_type="c7i.2xlarge",
                         spot_usd_hour="0.30", budget_usd="1.00", overhead_reserve_usd="0.10",
                         timeout_seconds=1800, config="cache/ba1_inputs/none.json")
        self.start = 1_900_000_000
        self.deadline = self.start + 600
        self.cleanup_until = self.deadline + 300
        self.target = "arn:aws:lambda:us-east-1:123456789012:function:ba5-watchdog:1"

    def receipt(self, *, train_source=True, plan_hash=None, name="ba5_plan"):
        plan = dict(self.spec, schema="ba5/v1", inputs={"input/code.tar": {"sha256": "a" * 64}})
        if train_source:
            plan["train_source"] = {"synthetic": True}
        runtime, ceiling = ba5_cost.limits(plan)
        plan.update(approved_runtime_seconds=runtime, modeled_ceiling_usd=ceiling)
        digest = common.digest(common.encode(plan))
        report = dict(plan=plan, plan_sha256=plan_hash or digest, mode="dry-run")
        path = self.rel / f"{name}.json"
        common.atomic(common.data(path), common.encode(report))
        return plan, str(path)

    def approve_args(self, plan_out, **overrides):
        values = dict(plan_out=plan_out, private_key=str(self.private), public_key=str(self.public),
                      start_at=str(self.start), deadline=str(self.deadline),
                      cleanup_until=str(self.cleanup_until), watchdog_group="ba5",
                      watchdog_name="ba5-smoke-watchdog", watchdog_target=self.target,
                      out=str(self.rel / "ba5_approval.json"))
        values.update(overrides)
        argv = ["approve"]
        for key, value in values.items():
            argv += ["--" + key.replace("_", "-"), value]
        return signer.build_parser().parse_args(argv)

    def test_signed_approval_is_accepted_by_authority_and_launch_gate(self):
        plan, plan_out = self.receipt()
        result = signer.approve(self.approve_args(plan_out))
        self.assertEqual(result["run_id"], "ba5-smoke")
        out = common.data(self.rel / "ba5_approval.json")
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
        original = auth.os.fstat
        with patch.object(auth, "TRUST_KEY", self.public), \
             patch("ba5_authority.os.fstat", fake_root_stat(original, self.public)), \
             patch("ba5_authority.time.time", return_value=self.start + 5):
            token = launch.approved(out, plan)
            self.assertEqual(set(token), {"claims", "signature"})
            authority = auth.Authority(token, plan, phase="work")
            self.assertRaises(PermissionError, authority.check, "CreateTags")
            self.assertRaises(PermissionError, authority.check, "AuthorizeSecurityGroupEgress")
            authority.check("RunInstances")
            tampered = dict(token, claims=dict(token["claims"], deadline=self.deadline + 1))
            with self.assertRaises(PermissionError):
                auth.Authority(tampered, plan, phase="work")

    def test_signer_refuses_unsafe_or_inconsistent_approvals(self):
        plan, plan_out = self.receipt()
        with self.assertRaisesRegex(ValueError, "window"):
            signer.approve(self.approve_args(plan_out, cleanup_until=str(self.deadline + 800)))
        _, bad_hash = self.receipt(plan_hash="0" * 64, name="ba5_bad_hash")
        with self.assertRaisesRegex(ValueError, "hash"):
            signer.approve(self.approve_args(bad_hash))
        _, no_source = self.receipt(train_source=False, name="ba5_no_source")
        with self.assertRaisesRegex(ValueError, "TRAIN source"):
            signer.approve(self.approve_args(no_source))
        with self.assertRaisesRegex(ValueError, "outside"):
            signer.outside_checkout(common.REPO / "secret.pem")
        with self.assertRaisesRegex(ValueError, "watchdog"):
            signer.approve(self.approve_args(plan_out, watchdog_target="arn:aws:lambda:us-east-1:999999999999:function:x:1"))

    def test_keygen_is_a_dry_run_unless_executed(self):
        target = Path(self.keys.name) / "new_signer"
        result = signer.keygen(target, execute=False)
        self.assertEqual(result["mode"], "dry-run")
        self.assertFalse(target.exists())
        with self.assertRaisesRegex(ValueError, "outside"):
            signer.keygen(common.REPO / "signer_keys", execute=False)


class AmiManifestTests(unittest.TestCase):
    def build(self, extra=None, *, tamper=False):
        temp = tempfile.TemporaryDirectory(prefix="y4_ami_")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        repo = root / manifest.REPO_REL
        sources = {}
        for name, body in {"scratchpad/strategy_bt/harness/ba5_common.py": b"print(1)\n",
                           "scratchpad/strategy_bt/orderblock_loop/research_paths.py": b"X = 1\n"}.items():
            target = repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
            sources[name] = sha256(body).hexdigest()
        if tamper:
            (repo / "scratchpad/strategy_bt/harness/ba5_common.py").write_bytes(b"changed\n")
        trust = repo / manifest.TRUST_REL
        trust.parent.mkdir(parents=True, exist_ok=True)
        trust.write_bytes(b"-----BEGIN PUBLIC KEY-----\n")
        trust.chmod(0o644)
        (repo / ".venv/lib").mkdir(parents=True)
        (repo / ".venv/lib/x.py").write_text("")
        (root / "mnt/hdd2tb/trading_data").mkdir(parents=True)
        (repo / "trading_data").symlink_to(manifest.DATA_TARGET)
        for rel, body in (extra or {}).items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(body)
        return root, dict(sources=sources)

    def test_clean_tree_passes(self):
        root, plan = self.build()
        report = manifest.verify(plan, root, trust_owner=None)
        self.assertTrue(report["ok"], report["violations"])
        self.assertEqual(report["approved_sources"], 2)

    def test_market_data_and_unplanned_files_fail_closed(self):
        cases = {
            "parquet in repo": {f"{manifest.REPO_REL}/cache/panel.parquet": b"x"},
            "unplanned code": {f"{manifest.REPO_REL}/docs/extra.py": b"x"},
            "data under /mnt": {"mnt/hdd2tb/trading_data/panel.csv": b"x"},
            "data in home": {"home/noroot/notes/ticks.csv": b"x"},
        }
        for label, extra in cases.items():
            with self.subTest(label):
                root, plan = self.build(extra)
                self.assertFalse(manifest.verify(plan, root, trust_owner=None)["ok"])

    def test_source_hash_mismatch_fails(self):
        root, plan = self.build(tamper=True)
        report = manifest.verify(plan, root, trust_owner=None)
        self.assertFalse(report["ok"])
        self.assertTrue(any("hash differs" in v for v in report["violations"]))


class SetupDryRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="y4_setup_")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.approval = root / "approval.json"
        self.approval.write_text(json.dumps({"claims": {"purpose": "ba5-execution/v1"}, "signature": "ab" * 256}))
        self.deadline = 1_900_000_600
        self.argv = ["--account", "123456789012", "--region", "us-east-1", "--bucket", "ba5-example-training",
                     "--run-id", "ba5-smoke", "--ami", "ami-12345678", "--subnet", "subnet-12345678",
                     "--security-group", "sg-12345678", "--instance-type", "c7i.2xlarge",
                     "--launcher-principal", "arn:aws:iam::123456789012:user/operator",
                     "--watchdog-function", "ba5-watchdog-smoke", "--watchdog-version", "1",
                     "--watchdog-group", "ba5", "--watchdog-name", "ba5-smoke-watchdog",
                     "--approval-file", str(self.approval),
                     "--approval-public-key", str(root / "public.pem"),
                     "--out-dir", str(root / "out"), "--deadline", str(self.deadline),
                     "--cleanup-until", str(self.deadline + 300)]

    def test_dry_run_renders_files_and_calls_nothing(self):
        args = setup.build_parser().parse_args(self.argv)
        out = StringIO()
        with patch.object(subprocess, "run", side_effect=AssertionError("command executed")), \
             patch("builtins.input", side_effect=AssertionError("prompted")), redirect_stdout(out):
            setup.run(args)
        text = out.getvalue()
        self.assertIn("dry run: nothing executed", text)
        self.assertIn("[AWS   ] schedule-create:", text)
        root = Path(args.out_dir)
        for name in ("worker_identity_policy", "launcher_identity_policy", "watchdog_identity_policy",
                     "scheduler_invoke_policy"):
            json.loads((root / "policies" / f"{name}.json").read_text())
        watchdog = json.loads((root / "policies" / "watchdog_identity_policy.json").read_text())
        sids = [s.get("Sid") for s in watchdog["Statement"]]
        self.assertIn("WatchdogLogStreams", sids)
        target = json.loads((root / "scheduler_target.json").read_text())
        self.assertEqual(set(json.loads(target["Input"])), set(auth.WATCHDOG_FIELDS))
        self.assertEqual(stat.S_IMODE((root / "lambda_env.json").stat().st_mode), 0o600)

    def test_schedule_expression_sits_in_the_accepted_window(self):
        expression = setup.schedule_expression(self.deadline)
        match = re.fullmatch(r"at\(([^)]+)\)", expression)
        self.assertIsNotNone(match)
        from datetime import datetime, timezone
        when = datetime.strptime(match[1], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        self.assertTrue(self.deadline - 119 <= when <= self.deadline - 60)

    def test_apply_needs_the_typed_phrase_and_refuses_otherwise(self):
        args = setup.build_parser().parse_args(self.argv + ["--apply"])
        with patch("builtins.input", return_value="yes"), \
             patch.object(subprocess, "run", side_effect=AssertionError("command executed")), \
             redirect_stdout(StringIO()):
            with self.assertRaises(SystemExit):
                setup.run(args)

    def test_invalid_account_is_rejected_before_rendering(self):
        argv = list(self.argv)
        argv[argv.index("--account") + 1] = "1234"
        with self.assertRaisesRegex(ValueError, "account"):
            setup.run(setup.build_parser().parse_args(argv))


class UserDataAndFetchTests(unittest.TestCase):
    def test_user_data_carries_pin_and_never_the_signed_envelope(self):
        plan = dict(region="us-east-1", bucket="ba5-example-training", account="123456789012",
                    run_id="ba5-smoke", inputs={"input/code.tar": {"sha256": "b" * 64}},
                    ami="ami-12345678", instance_type="c7i.2xlarge", profile="BA5Worker",
                    subnet="subnet-12345678", security_group="sg-12345678", device="/dev/sda1",
                    disk_gib=64, spot_usd_hour="0.30")
        token = {"claims": {"purpose": "ba5-execution/v1", "run_id": "ba5-smoke"}, "signature": "cd" * 256}
        boot = b"#!/usr/bin/env bash\necho body\n"
        user_data = launch.request(plan, boot, 9999, 0, token)["UserData"]
        pin = common.digest(common.encode(token))
        self.assertIn(f"BA5_WORKER_APPROVAL_SHA256={pin}", user_data)
        self.assertNotIn(token["signature"], user_data)
        self.assertNotIn('"signature"', user_data)

    def test_worker_fetch_is_pinned_and_single_key(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            common.fetch_worker_approval("us-east-1", "b", "123456789012", "ba5-smoke", "xyz")
        envelope = b'{"claims":{"purpose":"ba5-execution/v1"},"signature":"aa"}'
        client = Mock()
        client.get_object.return_value = {"Body": BytesIO(envelope)}
        session = Mock()
        session.client.return_value = client
        with patch("boto3.session.Session", return_value=session):
            with self.assertRaisesRegex(ValueError, "pin"):
                common.fetch_worker_approval("us-east-1", "b", "123456789012", "ba5-smoke", "0" * 64)
            good = common.digest(envelope)
            client.get_object.return_value = {"Body": BytesIO(envelope)}
            self.assertEqual(common.fetch_worker_approval("us-east-1", "b", "123456789012", "ba5-smoke", good),
                             json.loads(envelope))
        client.get_object.assert_called_with(Bucket="b", Key="ba5/ba5-smoke/input/worker_approval.json",
                                             ExpectedBucketOwner="123456789012")


class MeasuredCostTests(unittest.TestCase):
    def test_cost_constants_come_from_the_timing_receipts(self):
        receipts = Path(common.data("cache/y4_timing"))
        one = json.loads((receipts / "y4_time_ba1_cells1_20261208.json").read_bytes())
        twenty = json.loads((receipts / "y4_time_ba1_cells20_20261208.json").read_bytes())
        self.assertEqual(one["real_market_cells"], 0)
        self.assertEqual(twenty["aws_calls"], 0)
        self.assertEqual(ba5_cost.CELL_CPU_SECONDS, (twenty["mean_cpu_seconds"],
                                                     max(one["mean_cpu_seconds"], twenty["max_cpu_seconds"])))
        low, high = ba5_cost.CELL_CPU_SECONDS
        self.assertLessEqual(low, high)
        rows = ba5_cost.estimate(10000, 16)
        self.assertTrue(all(row["hours"][0] < row["hours"][1] for row in rows))


if __name__ == "__main__":
    unittest.main()
