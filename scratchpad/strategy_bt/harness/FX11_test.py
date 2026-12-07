"""FX11 regressions for SA11 B1, M1-M3 and m1-m4. Offline: no AWS, PyPI or market data."""
from contextlib import contextmanager
from datetime import date
from io import BytesIO
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

import ba5_common as common
import ba5_authority as authority_mod
import ba5_cost as cost_mod
import ba5_launch as launch
import ba5_teardown as teardown
import ba5_watchdog as watchdog_mod

HARNESS = Path(__file__).resolve().parent
PYTHON = common.REPO / ".venv/bin/python"
RUN_ID = "ba5-fx11"
GOOD_TAGS = [{"Key": "Project", "Value": "CoinTradeBA5"}, {"Key": "BA5Run", "Value": RUN_ID}]
SPEC = dict(config="fx11_config.json", run_id=RUN_ID, account="123456789012", region="us-east-1",
            bucket="fx11-ba5-bucket", ami="ami-0123456789abcdef0", subnet="subnet-01234567",
            security_group="sg-01234567", profile="BA5WorkerRole", device="/dev/sda1", shards=2,
            attempts=2, disk_gib=64, instance_type="c7i.2xlarge", spot_usd_hour="0.30",
            budget_usd="1.00", overhead_reserve_usd="0.10", timeout_seconds=1800)


def openssl(*args, payload=None, fds=()):
    return subprocess.run(["/usr/bin/openssl", *args], input=payload, pass_fds=fds,
                          capture_output=True, check=True, timeout=20).stdout


_KEYS = []


def keypair():
    if not _KEYS:
        private = openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
        _KEYS.append((private, openssl("pkey", "-pubout", payload=private)))
    return _KEYS[0]


def sign(claims, private=None):
    private = private or keypair()[0]
    fd = os.memfd_create("fx11-synthetic-key")
    try:
        os.write(fd, private)
        signature = openssl("dgst", "-sha256", "-sign", f"/proc/self/fd/{fd}",
                            payload=common.encode(claims), fds=(fd,)).hex()
    finally:
        os.close(fd)
    return dict(claims=claims, signature=signature)


def make_plan():
    runtime, ceiling = cost_mod.limits(SPEC)
    return dict(SPEC, inputs={"input/code.tar": {"bytes": 1, "sha256": "c" * 64}},
                approved_runtime_seconds=runtime, modeled_ceiling_usd=ceiling)


def exec_claims(plan, start_at=1000, deadline=2000, cleanup_until=2600):
    return dict(purpose="ba5-execution/v1", plan_sha256=common.digest(common.encode(plan)),
                code_sha256=plan["inputs"]["input/code.tar"]["sha256"],
                **{k: plan[k] for k in ("region", "bucket", "account", "run_id", "budget_usd",
                                        "spot_usd_hour", "overhead_reserve_usd", "attempts",
                                        "timeout_seconds")},
                start_at=start_at, deadline=deadline, cleanup_until=cleanup_until,
                watchdog=dict(group="ba5-grp", name="ba5-wd", target=
                              f"arn:aws:lambda:{plan['region']}:{plan['account']}:function:ba5-watchdog:1"))


@contextmanager
def trusted_key(*, lambda_key=False, read_only=True):
    """Synthetic trust anchors: root-owned local key and/or a read-only Lambda bundle key."""
    public = keypair()[1]
    with tempfile.TemporaryDirectory(dir=common.data("."), prefix="fx11_key_") as temp:
        pem = Path(temp) / "trust.pem"
        pem.write_bytes(public)
        pem.chmod(0o444)
        inode = pem.stat().st_ino
        real_fstat, real_fstatvfs = os.fstat, os.fstatvfs

        def fstat(fd):
            info = real_fstat(fd)
            if info.st_ino != inode:
                return info
            return SimpleNamespace(st_mode=info.st_mode, st_uid=0, st_size=info.st_size, st_ino=inode)

        def fstatvfs(fd):
            info = real_fstatvfs(fd)
            flag = info.f_flag | os.ST_RDONLY if read_only and real_fstat(fd).st_ino == inode else info.f_flag
            return SimpleNamespace(f_flag=flag)

        patches = [patch.object(authority_mod, "TRUST_KEY", pem), patch("os.fstat", fstat),
                   patch("os.fstatvfs", fstatvfs)]
        if lambda_key:
            patches.append(patch.object(authority_mod, "LAMBDA_TRUST_KEY", pem, create=True))
        for item in patches:
            item.start()
        try:
            yield pem
        finally:
            for item in reversed(patches):
                item.stop()


def stubbed_session(responses):
    """Real botocore clients behind Stubber, returned by a patched boto3 Session."""
    import boto3
    from botocore.stub import Stubber

    real = boto3.session.Session
    made = []

    class Session:
        def __init__(self, region_name=None, **credentials):
            if not all(credentials.values()):
                raise AssertionError("missing explicit Lambda session credentials")
            self.inner = real(region_name=region_name, **credentials)

        def client(self, service, config=None):
            client = self.inner.client(service, config=config)
            stub = Stubber(client)
            for operation, response in responses.get(service, ()):
                stub.add_response(operation, response)
            stub.activate()
            made.append((service, client, stub))
            return client

    return Session, made


class B1WatchdogTests(unittest.TestCase):
    def test_lambda_handler_without_local_trading_data(self):
        plan = make_plan()
        claims = exec_claims(plan)
        token = sign(claims)
        event = {k: claims[k] for k in authority_mod.WATCHDOG_FIELDS}
        session, made = stubbed_session({"sts": [("get_caller_identity", {"Account": plan["account"]})]})
        env = {"BA5_WATCHDOG_APPROVAL": common.encode(token).decode(), "TRADING_DATA_DIR": "",
               "AWS_ACCESS_KEY_ID": "lambda", "AWS_SECRET_ACCESS_KEY": "lambda",
               "AWS_SESSION_TOKEN": "lambda"}
        context = Mock()
        context.get_remaining_time_in_millis.return_value = 900_000
        with trusted_key(lambda_key=True):
            with patch.dict(os.environ, env), patch("time.time", return_value=2000), \
                 patch("time.sleep"), patch("boto3.session.Session", session), \
                 patch.object(watchdog_mod, "terminate") as terminate:
                out = watchdog_mod.handler(event, context)
        self.assertEqual(out, event)
        terminate.assert_called_once()
        self.assertEqual(terminate.call_args.args[1], RUN_ID)
        self.assertLessEqual(terminate.call_args.kwargs["cleanup_deadline"], claims["cleanup_until"])
        self.assertEqual([service for service, _, _ in made], ["ec2", "sts"])

    def test_lambda_time_budget_fixed(self):
        self.assertLessEqual(cost_mod.WATCHDOG_MAX_WAIT_SECONDS + cost_mod.WATCHDOG_CLEANUP_SECONDS
                             + cost_mod.WATCHDOG_SAFETY_SECONDS, cost_mod.LAMBDA_TIMEOUT_SECONDS)
        self.assertLessEqual(cost_mod.WATCHDOG_CLEANUP_SECONDS, cost_mod.CLEANUP_RESERVE_SECONDS)
        plan = make_plan()
        with trusted_key(lambda_key=True), patch("time.time", return_value=1500):
            with self.assertRaises(ValueError):
                authority_mod.Authority(sign(exec_claims(plan, cleanup_until=2900)), plan)
            authority_mod.Authority(sign(exec_claims(plan, cleanup_until=2000 + cost_mod.WATCHDOG_CLEANUP_SECONDS)), plan)
        claims = exec_claims(plan, cleanup_until=2000 + cost_mod.WATCHDOG_CLEANUP_SECONDS)
        event = {k: claims[k] for k in authority_mod.WATCHDOG_FIELDS}
        session, _ = stubbed_session({"sts": [("get_caller_identity", {"Account": plan["account"]})]})
        context = Mock()
        context.get_remaining_time_in_millis.return_value = 300_000  # Lambda already part-way through
        env = {"BA5_WATCHDOG_APPROVAL": common.encode(sign(claims)).decode(),
               "AWS_ACCESS_KEY_ID": "l", "AWS_SECRET_ACCESS_KEY": "l", "AWS_SESSION_TOKEN": "l"}
        with trusted_key(lambda_key=True), patch.dict(os.environ, env), \
             patch("time.time", return_value=1990), patch("time.sleep"), \
             patch("boto3.session.Session", session), patch.object(watchdog_mod, "terminate") as terminate:
            watchdog_mod.handler(event, context)
        self.assertLessEqual(terminate.call_args.kwargs["cleanup_deadline"],
                             1990 + 300 - cost_mod.WATCHDOG_SAFETY_SECONDS)
        context.get_remaining_time_in_millis.return_value = 30_000
        with trusted_key(lambda_key=True), patch.dict(os.environ, env), \
             patch("time.time", return_value=1990), patch("boto3.session.Session") as client:
            auth = authority_mod.Authority(sign(claims), phase="cleanup", watchdog_event=event, runtime="lambda")
            with self.assertRaises(TimeoutError):
                auth.check("TerminateInstances", now=1999)
            with self.assertRaises(TimeoutError):
                watchdog_mod.handler(event, context)
            client.assert_not_called()

    def test_lambda_trust_anchor_and_scope(self):
        plan = make_plan()
        claims = exec_claims(plan)
        event = {k: claims[k] for k in authority_mod.WATCHDOG_FIELDS}
        token = sign(claims)
        with patch("time.time", return_value=2000):
            with trusted_key(lambda_key=True, read_only=False):
                with self.assertRaises(PermissionError):
                    authority_mod.Authority(token, phase="cleanup", watchdog_event=event, runtime="lambda")
            with trusted_key(lambda_key=True):
                authority_mod.Authority(token, phase="cleanup", watchdog_event=event, runtime="lambda")
                other_private = openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
                with self.assertRaises(PermissionError):
                    authority_mod.Authority(sign(claims, other_private), phase="cleanup",
                                            watchdog_event=event, runtime="lambda")
                with self.assertRaises(PermissionError):
                    authority_mod.Authority(dict(token, claims=dict(claims, run_id="ba5-other")),
                                            phase="cleanup", watchdog_event=dict(event, run_id="ba5-other"),
                                            runtime="lambda")
                with self.assertRaises(ValueError):
                    authority_mod.Authority(token, plan, phase="work", runtime="lambda")
                auth = authority_mod.Authority(token, phase="cleanup", watchdog_event=event, runtime="lambda")
                with patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": "l", "AWS_SECRET_ACCESS_KEY": "l",
                                             "AWS_SESSION_TOKEN": "l"}):
                    with self.assertRaises(PermissionError):
                        common.aws_clients(plan["region"], "ec2", "s3", authority=auth)

    def test_pure_python_verifier_matches_openssl(self):
        private, public = keypair()
        message = common.encode({"purpose": "ba5-execution/v1", "x": 1})
        signature = bytes.fromhex(sign({"purpose": "ba5-execution/v1", "x": 1})["signature"])
        self.assertTrue(authority_mod.rsa_verify(public, message, signature))
        self.assertFalse(authority_mod.rsa_verify(public, message + b" ", signature))
        self.assertFalse(authority_mod.rsa_verify(public, message, signature[:-1] + bytes([signature[-1] ^ 1])))
        self.assertFalse(authority_mod.rsa_verify(public, message, signature[1:]))
        with self.assertRaises(ValueError):
            authority_mod.rsa_public_key(private)

    def test_lambda_bundle_imports_and_cleans_without_repo(self):
        plan = make_plan()
        import time as clock
        now = int(clock.time())
        claims = exec_claims(plan, start_at=now - 100, deadline=now + 1, cleanup_until=now + 600)
        token = sign(claims)
        blob = watchdog_mod.bundle(keypair()[1])
        with tempfile.TemporaryDirectory(dir=common.data("."), prefix="fx11_lambda_") as temp:
            with zipfile.ZipFile(BytesIO(blob)) as archive:
                names = archive.namelist()
                archive.extractall(temp)
            self.assertIn(watchdog_mod.HANDLER.rsplit(".", 1)[0] + ".py", names)
            for name in names:
                os.chmod(Path(temp) / name, 0o444)
            env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "HOME")}
            env.update(BA5_WATCHDOG_APPROVAL=common.encode(token).decode(), AWS_ACCESS_KEY_ID="l",
                       AWS_SECRET_ACCESS_KEY="l", AWS_SESSION_TOKEN="l", PYTHONDONTWRITEBYTECODE="1",
                       FX11_EVENT=json.dumps({k: claims[k] for k in authority_mod.WATCHDOG_FIELDS}),
                       FX11_HANDLER=watchdog_mod.HANDLER, FX11_ACCOUNT=plan["account"])
            result = subprocess.run([str(PYTHON), "-I", "-B", "-c", LAMBDA_EMULATOR, temp], env=env,
                                    cwd=temp, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["handler_output"]["run_id"], RUN_ID)
        self.assertTrue(report["modules_from_bundle"])
        self.assertEqual(report["pending_stub_responses"], 0)
        self.assertNotIn("TRADING_DATA_DIR", report["env_keys"])

    def test_iam_watchdog_policies(self):
        iam = json.loads((HARNESS / "ba5_iam_policy.json").read_text())
        for key in ("watchdog_identity_policy", "watchdog_trust_policy",
                    "scheduler_invoke_policy", "scheduler_trust_policy"):
            self.assertIn(key, iam)
        actions = []
        for stmt in iam["watchdog_identity_policy"]["Statement"]:
            self.assertEqual(stmt["Effect"], "Allow")
            acts = stmt["Action"] if isinstance(stmt["Action"], list) else [stmt["Action"]]
            actions += acts
            if any(a.split(":")[1].startswith(("Terminate", "Cancel", "Delete")) for a in acts if a.startswith("ec2:")):
                self.assertEqual(stmt["Condition"]["StringEquals"],
                                 {"ec2:ResourceTag/Project": "CoinTradeBA5", "ec2:ResourceTag/BA5Run": "RUN_ID"})
        self.assertFalse([a for a in actions if a.startswith(("s3:", "iam:", "lambda:", "scheduler:"))
                          or a in ("ec2:RunInstances", "ec2:CreateTags", "ec2:*", "*")])
        self.assertIn("ec2:TerminateInstances", actions)
        trust = iam["watchdog_trust_policy"]["Statement"][0]
        self.assertEqual(trust["Principal"], {"Service": "lambda.amazonaws.com"})
        invoke = iam["scheduler_invoke_policy"]["Statement"]
        self.assertEqual([s["Action"] for s in invoke], ["lambda:InvokeFunction"])
        self.assertTrue(invoke[0]["Resource"].endswith(":function:WATCHDOG_FUNCTION:WATCHDOG_VERSION"))
        self.assertEqual(iam["scheduler_trust_policy"]["Statement"][0]["Principal"],
                         {"Service": "scheduler.amazonaws.com"})


LAMBDA_EMULATOR = r'''
import importlib, json, os, sys
from types import SimpleNamespace
root = sys.argv[1]
def fence(event, args):
    if event.startswith("socket.") and event not in ("socket.__new__", "socket.gethostname"):
        raise PermissionError("FX11 network fence: " + event)
sys.addaudithook(fence)
sys.path.insert(0, root)
real_fstatvfs = os.fstatvfs
os.fstatvfs = lambda fd: SimpleNamespace(f_flag=real_fstatvfs(fd).f_flag | os.ST_RDONLY)
import boto3
from botocore.stub import Stubber
Real = boto3.session.Session
stubs = []
def page(key):
    return {key: []}
RESP = {"sts": [("get_caller_identity", {"Account": os.environ["FX11_ACCOUNT"]})],
        "ec2": [*[(op, page(k)) for _ in range(3) for op, k in (
                    ("describe_spot_instance_requests", "SpotInstanceRequests"),
                    ("describe_instances", "Reservations"))],
                ("describe_volumes", page("Volumes")),
                ("describe_network_interfaces", page("NetworkInterfaces"))]}
class Session:
    def __init__(self, region_name=None, **kw):
        assert all(kw.values())
        self.inner = Real(region_name=region_name, **kw)
    def client(self, service, config=None):
        c = self.inner.client(service, config=config)
        s = Stubber(c)
        for op, r in RESP[service]:
            s.add_response(op, r)
        s.activate()
        stubs.append(s)
        return c
boto3.session.Session = Session
modname = os.environ["FX11_HANDLER"].rsplit(".", 1)[0].replace("/", ".")
module = importlib.import_module(modname)
class Context:
    def get_remaining_time_in_millis(self):
        return 900000
out = module.handler(json.loads(os.environ["FX11_EVENT"]), Context())
names = ("ba5_authority", "ba5_common", "ba5_cost", "ba5_teardown", "research_paths", modname)
print(json.dumps(dict(handler_output=out, env_keys=sorted(os.environ),
                      modules_from_bundle=all(sys.modules[n].__file__.startswith(root) for n in names),
                      pending_stub_responses=sum(len(s._queue) for s in stubs))))
'''


class M1TeardownTests(unittest.TestCase):
    def test_running_known_instance_not_dropped_under_tag_lag(self):
        ec2 = Mock()
        ec2.describe_instances.return_value = {"Reservations": [{"Instances": [
            {"InstanceId": "i-0000000000000099", "State": {"Name": "running"}, "Tags": GOOD_TAGS}]}]}
        with patch.object(teardown, "resources", return_value=[]), \
             patch.object(teardown, "tagged", return_value=[]), \
             patch.object(teardown, "drop_orphans", return_value=True):
            with self.assertRaises(RuntimeError):
                teardown.terminate(ec2, RUN_ID, ["i-0000000000000099"], sleep=Mock())
        self.assertEqual(ec2.describe_instances.call_count, 16)

    def test_known_instance_confirmed_terminated_then_returns(self):
        states = iter(["running", "shutting-down", "terminated"])
        ec2 = Mock()
        ec2.describe_instances.side_effect = lambda **_: {"Reservations": [{"Instances": [
            {"InstanceId": "i-0000000000000099", "State": {"Name": next(states)}, "Tags": GOOD_TAGS}]}]}
        with patch.object(teardown, "resources", return_value=[]), \
             patch.object(teardown, "tagged", return_value=[]), \
             patch.object(teardown, "drop_orphans", return_value=True):
            teardown.terminate(ec2, RUN_ID, ["i-0000000000000099"], sleep=Mock())
        self.assertEqual(ec2.describe_instances.call_count, 3)
        ec2.terminate_instances.assert_called_once_with(InstanceIds=["i-0000000000000099"])


def ba1_fixture(root, families=None, train_start="2023-01-01"):
    """Planned BA1 cells and checkpoints; signed TRAIN source claims over the config."""
    import ba1_batch

    config = dict(market="crypto", train_end="2023-11-06", universe_modes=["survivor_only", "with_delisted"],
                  survivorship_gap=.05, null_draws=1000, checkpoint_groups=6,
                  families=families or {"ba2_coin_funding_carry": {"lb": [7, 14], "k": [5], "rebal_step": [2],
                                                                   "weighting": ["inv_vol"]}},
                  scenarios=[dict(cost=c, delay=d) for c, d in ((1, 0), (2, 0), (1, 1))],
                  panel=dict(path="cache/ba1_inputs/fx11.parquet", sha256="d" * 64, universe="um",
                             delisted={"DEL": "external/crypto/binance_delisted/del.parquet"}))
    source = sign(dict(purpose="ba5-train-source/v1", config_sha256=common.digest(common.encode(config)),
                       panel_sha256="d" * 64, market="crypto", train_end="2023-11-06", point_in_time=True,
                       min_close=train_start, max_close="2023-11-06", rows=100,
                       sources=[dict(source="external/crypto/binance_delisted/del.parquet",
                                     sha256="e" * 64, last_close="2023-11-06")]))
    return ba1_batch, config, source


def write_ba1(root, ba1_batch, config, source, batch, row_fn):
    ids, parts = [], []
    for number, expected in ba1_batch.chunks(config):
        name = f"ba1_part_{number:08d}.parquet"
        ba1_batch.write_chunk(root / name, [row_fn(cid) for cid, _ in expected], batch)
        ids += [cid for cid, _ in expected]
        parts.append(dict(file=name, rows=len(expected), sha256=common.digest((root / name).read_bytes())))
    return dict(interface_version="ba_interface/v1", scope="TRAIN", market="coin", train_start="2023-01-01",
                train_end="2023-11-06", ba1_batch=batch, ba1_grid=config, train_source=source,
                prior_trials=0, axes=config["families"], expected_ids=ids, shards=parts)


def attest(manifest):
    return dict(manifest, result_attestation=sign(dict(
        purpose="ba6-train-results/v1", point_in_time=True,
        manifest_sha256=common.digest(common.encode(manifest)))))


class M2BA6ManifestTests(unittest.TestCase):
    def failed(self, cid):
        return dict(id=cid, status="failed", error="synthetic")

    def run_manifest(self, root, manifest, name):
        from ba6_ingest import Batch
        from ba6_report import Analysis

        path = root / name
        path.write_bytes(common.encode(manifest))
        return Analysis(Batch(path)).run()

    def test_ba1_manifest_requires_code_batch_and_signed_results(self):
        from ba1_panel import batch_identity

        with trusted_key(), tempfile.TemporaryDirectory(dir=common.data("."), prefix="fx11_ba6_") as temp:
            root = Path(temp)
            ba1_batch, config, source = ba1_fixture(root)
            real = batch_identity(config)
            good = write_ba1(root, ba1_batch, config, source, real, self.failed)
            self.assertEqual(self.run_manifest(root, attest(good), "good.json")["cells_counted_in_denominator"], 12)
            (root / "forged").mkdir()
            forged = write_ba1(root / "forged", ba1_batch, config, source, "FORGED_BATCH", self.failed)
            for label, manifest in (
                    ("forged_batch_signed", attest(forged)),
                    ("forged_batch_unsigned", forged),
                    ("real_batch_unsigned", good),
                    ("attestation_other_manifest", dict(good, result_attestation=attest(forged)["result_attestation"])),
                    ("train_source_replayed_as_result", dict(good, result_attestation=source)),
                    ("tampered_after_attestation", dict(attest(good), prior_trials=1)),
                    ("synthetic_flag_in_file", dict(forged, synthetic=True))):
                with self.subTest(label=label), self.assertRaises((ValueError, PermissionError)):
                    self.run_manifest(root / ("forged" if "forged" in label or "synthetic" in label else ""),
                                      manifest, label + ".json")

    def test_collector_manifest_attestation_roundtrip(self):
        from ba5_collect import attest_ba6_manifest
        from ba6_ingest import Batch
        from ba1_panel import batch_identity

        with trusted_key(), tempfile.TemporaryDirectory(dir=common.data("."), prefix="fx11_att_") as temp:
            root = Path(temp)
            ba1_batch, config, source = ba1_fixture(root)
            manifest = write_ba1(root, ba1_batch, config, source, batch_identity(config), self.failed)
            (root / "ba5_ba6_manifest.json").write_bytes(common.encode(manifest))
            token = attest(manifest)["result_attestation"]
            with self.assertRaises((ValueError, PermissionError)):
                attest_ba6_manifest(root, attest(dict(manifest, prior_trials=3))["result_attestation"])
            name = attest_ba6_manifest(root, token)
            batch = Batch(root / name)
            self.assertEqual(batch.count, 12)
            path, _, _ = batch.parts[0]
            with path.open("ab") as handle:
                handle.write(b"synthetic mutation")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                list(batch.rows())


class MinorTests(unittest.TestCase):
    def test_m1_before_parameters_checks_launch_fields(self):
        import boto3
        from botocore.stub import Stubber

        with trusted_key(), patch("time.time", return_value=1200):
            plan = make_plan()
            boot = b"#!/bin/bash\necho fx11\n"
            plan["sources"] = {launch.BASE + "harness/ba5_bootstrap.sh": common.digest(boot)}
            token = sign(exec_claims(plan))
            auth = authority_mod.Authority(token, plan)
            if hasattr(auth, "bind_launch"):
                with self.assertRaises(PermissionError):
                    auth.bind_launch(plan, boot + b"echo changed\n", token)
                auth.bind_launch(plan, boot, token)
            good = launch.request(plan, boot, auth.claims["deadline"], 0, token)
            disk = good["BlockDeviceMappings"][0]
            mutants = {
                "instance_type": dict(good, InstanceType="p5.48xlarge"),
                "image": dict(good, ImageId="ami-0fffffffffffffff0"),
                "volume_size": dict(good, BlockDeviceMappings=[dict(disk, Ebs=dict(disk["Ebs"], VolumeSize=256))]),
                "unencrypted": dict(good, BlockDeviceMappings=[dict(disk, Ebs=dict(disk["Ebs"], Encrypted=False))]),
                "tags": dict(good, TagSpecifications=[dict(ResourceType="instance", Tags=GOOD_TAGS)]),
                "profile": dict(good, IamInstanceProfile={"Name": "Admin"}),
                "public_ip": dict(good, NetworkInterfaces=[dict(good["NetworkInterfaces"][0],
                                                                AssociatePublicIpAddress=True)]),
                "extra_key": dict(good, KeyName="operator"),
            }
            client = boto3.session.Session(region_name="us-east-1", aws_access_key_id="x",
                                           aws_secret_access_key="x").client("ec2")
            client.meta.events.register("before-parameter-build.*.*", auth.before_parameters)
            with Stubber(client) as stub:
                stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-00000001"}]}, good)
                client.run_instances(**good)
            for label, params in mutants.items():
                with self.subTest(label=label), Stubber(client) as mutant_stub:
                    mutant_stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-00000001"}]})
                    with self.assertRaises(PermissionError):
                        client.run_instances(**params)
                    self.assertEqual(len(mutant_stub._queue), 1)
            cleanup = authority_mod.Authority(sign(exec_claims(plan)), phase="cleanup",
                                              watchdog_event={k: exec_claims(plan)[k] for k in authority_mod.WATCHDOG_FIELDS})
            with self.assertRaises(PermissionError):
                cleanup.before_parameters(good, SimpleNamespace(
                    name="RunInstances", service_model=SimpleNamespace(service_name="ec2")))

    def test_m2_lifecycle_filter_must_be_exact(self):
        plan = make_plan()
        prefix = f"ba5/{plan['run_id']}/"
        s3, ec2 = Mock(), Mock()
        s3.get_bucket_versioning.return_value = {}
        s3.get_bucket_location.return_value = {"LocationConstraint": None}
        ec2.describe_images.return_value = {"Images": [{
            "RootDeviceType": "ebs", "Architecture": "x86_64", "RootDeviceName": plan["device"],
            "BlockDeviceMappings": [{"DeviceName": plan["device"], "Ebs": {}}]}]}

        def rules(extra):
            return {"Rules": [{"Status": "Enabled", "Expiration": {"Days": 1},
                               "Filter": dict({"Prefix": prefix + sub}, **extra)} for sub in ("input/", "results/")]}

        s3.get_bucket_lifecycle_configuration.return_value = rules({})
        launch.check_infrastructure(ec2, s3, plan)
        for extra in ({"Tag": {"Key": "never", "Value": "set"}}, {"ObjectSizeGreaterThan": 10 ** 9}):
            s3.get_bucket_lifecycle_configuration.return_value = rules(extra)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                launch.check_infrastructure(ec2, s3, plan)

    def test_m3_mixed_int_float_params_preserve_identity(self):
        from ba6_ingest import Batch
        from ba1_panel import batch_identity

        def ok(cid):
            return dict(id=cid, status="ok", metrics=dict(
                net=.1, sharpe=1., mdd=.1, forced_delist_exits=0, concentration=[.4], benchmark=.05,
                ba6=dict(version="ba5-ba6/v1", start="2023-01-01", end="2023-11-06",
                         benchmarks=dict(static_ew_net=.05, static_ew_sharpe=.3), oos_checks={},
                         daily_returns=[.001] * 40, return_calendar_id="c"),
                null_net_exceed=0, null_sharpe_exceed=0, null_unique_shifts=1000,
                null_resolution_warning=False, null_min_p=1 / 1001))

        with trusted_key(), tempfile.TemporaryDirectory(dir=common.data("."), prefix="fx11_mix_") as temp:
            root = Path(temp)
            ba1_batch, config, source = ba1_fixture(root, {"fam_int": {"thr": [1]}, "fam_flt": {"thr": [1.5]}})
            config["scenarios"] = [dict(cost=1, delay=0)]
            source = resign(config)
            manifest = attest(write_ba1(root, ba1_batch, config, source, batch_identity(config), ok))
            (root / "m.json").write_bytes(common.encode(manifest))
            rows = list(Batch(root / "m.json").rows())
        self.assertEqual(len(rows), 4)
        self.assertEqual({type(r["params"]["thr"]) for r in rows}, {int, float})

    def test_m4_estimate_rejects_invalid_workers(self):
        for workers in (0, -1, True, 1.5, None):
            with self.subTest(workers=workers), self.assertRaises(ValueError):
                cost_mod.estimate(3200, workers)
        self.assertEqual(len(cost_mod.estimate(3200, 4)), 3)


def resign(config):
    return sign(dict(purpose="ba5-train-source/v1", config_sha256=common.digest(common.encode(config)),
                     panel_sha256="d" * 64, market="crypto", train_end="2023-11-06", point_in_time=True,
                     min_close="2023-01-01", max_close="2023-11-06", rows=100,
                     sources=[dict(source="external/crypto/binance_delisted/del.parquet",
                                   sha256="e" * 64, last_close="2023-11-06")]))


def us_panel(days, symbols, seed=202):
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq

    rng = np.random.default_rng(seed)
    cols = {k: [] for k in ("date", "symbol", "open", "close", "high", "low", "volume", "qvol",
                            "funding", "settle0", "settle8", "settle16", "active", "exit")}
    for j, sym in enumerate(symbols):
        prices = (50 + 10 * j) * np.exp(np.cumsum(.0004 + .0001 * (j % 3) + rng.normal(0, .012, len(days))))
        for i, day in enumerate(days):
            op = float(prices[i])
            cl = float(op * (1 + rng.normal(0, .003)))
            for key, value in (("date", day), ("symbol", sym), ("open", op), ("close", cl),
                               ("high", max(op, cl) * 1.005), ("low", min(op, cl) * .995),
                               ("volume", 1e4), ("qvol", 2e6), ("funding", 0.), ("settle0", 0.),
                               ("settle8", 0.), ("settle16", 0.), ("active", 1), ("exit", 0)):
                cols[key].append(value)
    table = pa.table({k: pa.array(v, type=pa.date32() if k == "date" else pa.string() if k == "symbol"
                                  else pa.int64() if k in ("active", "exit") else pa.float64())
                      for k, v in cols.items()})
    buffer = BytesIO()
    pq.write_table(table, buffer, compression="zstd")
    return buffer.getvalue()


class M3SymbolEvidenceTests(unittest.TestCase):
    def test_us_symbol_checks_match_ba1_symbol_excess(self):
        import pandas as pd
        import ba1_batch
        from ba1_panel import build_evaluator
        from ba5_evidence import symbol_checks
        from hx_us import SYMBOLS

        days = [d.date() for d in pd.bdate_range("2014-01-02", "2018-10-26")]
        blob = us_panel(days, list(SYMBOLS))
        with tempfile.TemporaryDirectory(dir=common.data("cache/ba1_inputs"), prefix="fx11_us_") as temp:
            path = Path(temp) / "us.parquet"
            path.write_bytes(blob)
            config = dict(market="us", train_end="2018-10-26", universe_modes=["survivor_only"],
                          survivorship_gap=.05, null_draws=1000, checkpoint_groups=1,
                          families={"ba2_us_trend_regime": {"fast_ma": [20], "slow_ma": [100],
                                                            "risk_off": ["IEF"], "rebal_step": [21]},
                                    "ba4_us_etf_dual_momentum": {"lb": [63], "k": [2], "rebal_step": [5]}},
                          scenarios=[dict(cost=1, delay=0)],
                          panel=dict(path=str(path.relative_to(common.data("."))), sha256=common.digest(blob),
                                     universe="etf", delisted={}))
            evaluator = build_evaluator(config).__self__
            compared = 0
            for _, cell in ba1_batch.iter_cells(config):
                panel = evaluator.mode_panel(cell["mode"])
                plugin = evaluator.plugins[cell["family"]]
                reference = evaluator.symbol_excess(panel, cell, plugin)
                excess = reference[0] if isinstance(reference, tuple) else reference
                checks = symbol_checks(panel, cell, plugin, 252)
                with self.subTest(family=cell["family"]):
                    self.assertIn("symbol_half_a_excess", checks)
                    self.assertTrue(math.isclose(checks["symbol_half_a_excess"], excess[0], abs_tol=1e-12))
                    self.assertTrue(math.isclose(checks["symbol_half_b_excess"], excess[1], abs_tol=1e-12))
                compared += 1
        self.assertEqual(compared, 2)


if __name__ == "__main__":
    with patch.object(socket.socket, "connect", side_effect=AssertionError("network disabled")), \
         patch.object(socket.socket, "connect_ex", side_effect=AssertionError("network disabled")):
        unittest.main()
