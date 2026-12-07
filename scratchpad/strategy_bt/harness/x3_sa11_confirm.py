"""X3 independent confirmation of SA11 closures for BA5. Offline only: sockets blocked, Stubber, fake clock."""
import json
import os
import subprocess
import sys
import tarfile
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path


def _no_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.__new__"}:
        raise RuntimeError("X3 network blocked: " + event)


sys.addaudithook(_no_network)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("TRADING_DATA_DIR", "/home/noroot/CODE/Coin_Trade/trading_data")

import boto3  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from botocore.stub import Stubber  # noqa: E402

import ba5_authority as auth  # noqa: E402
import ba5_common as common  # noqa: E402
import ba5_cost as cost  # noqa: E402
import ba5_launch as launch  # noqa: E402
import ba5_teardown as teardown  # noqa: E402

REAL_SESSION = boto3.session.Session
OPENSSL = "/usr/bin/openssl"
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(dict(name=name, ok=bool(ok), detail=detail[:200]))
    print(("PASS " if ok else "FAIL ") + name + (" | " + detail[:200] if detail else ""), flush=True)


def raises(name, fn, exc_type):
    try:
        fn()
    except exc_type as exc:
        check(name, True, f"{type(exc).__name__}: {exc}")
    except Exception as exc:  # wrong exception type or AWS touched
        check(name, False, f"wrong exception {type(exc).__name__}: {exc}")
    else:
        check(name, False, "no exception")


def keypair():
    pem = subprocess.run([OPENSSL, "genrsa", "2048"], capture_output=True, check=True).stdout
    fd = os.memfd_create("x3-priv")
    os.write(fd, pem)
    pub = subprocess.run([OPENSSL, "rsa", "-pubout", "-in", f"/proc/self/fd/{fd}"],
                         pass_fds=(fd,), capture_output=True, check=True).stdout
    return fd, pub


def sign(fd, message):
    return subprocess.run([OPENSSL, "dgst", "-sha256", "-sign", f"/proc/self/fd/{fd}"],
                          input=message, pass_fds=(fd,), capture_output=True, check=True).stdout


# ---- 1. signature primitive (in-memory keys, no disk) ----
PRIV, PUB = keypair()
OTHER_PRIV, OTHER_PUB = keypair()
probe = common.encode({"purpose": "x3-probe/v1", "n": 1})
sig = sign(PRIV, probe)
check("rsa: openssl-signed claims verify with bundled public key", auth.rsa_verify(PUB, probe, sig))
check("rsa: altered claims rejected", not auth.rsa_verify(PUB, probe.replace(b"1", b"2"), sig))
check("rsa: other key rejected", not auth.rsa_verify(OTHER_PUB, probe, sig))
check("rsa: one-bit signature flip rejected", not auth.rsa_verify(PUB, probe, bytes([sig[0] ^ 1]) + sig[1:]))

# ---- 2. approval gate ----
def _boom(*_a, **_k):
    raise AssertionError("AWS client/session constructed")


boto3.session.Session = _boom
raises("gate: --execute without approval file refused before any AWS",
       lambda: launch.main(["spec.json", "--execute"]), SystemExit)
raises("gate: approved(None) refuses", lambda: launch.approved(None, {}), ValueError)
raises("gate: approval path outside trading_data refused", lambda: launch.approved("/etc/passwd", {}), Exception)
raises("gate: unsigned envelope with extra key refused",
       lambda: auth.signed({"claims": {"purpose": "ba5-execution/v1"}, "signature": "ab" * 256, "x": 1},
                           "ba5-execution/v1"), ValueError)
raises("gate: local signature path fails closed when root trust key is not installed",
       lambda: auth.signed({"claims": {"purpose": "ba5-execution/v1"}, "signature": "ab" * 256},
                           "ba5-execution/v1"), Exception)
raises("clients: aws_clients(authority=None) refused", lambda: common.aws_clients(
    "us-east-1", "ec2", authority=None), ValueError)
raises("clients: unvalidated object refused", lambda: common.aws_clients(
    "us-east-1", "ec2", authority=object()), ValueError)
boto3.session.Session = REAL_SESSION

# ---- 3. deadline / budget / launch binding with fake clock; signature check bypassed here only ----
class Clock:
    t = 0.0

    def time(self):
        return self.t


clock = Clock()
auth.time = clock
T0 = 1_900_000_000
BOOT = b"#!/usr/bin/env bash\necho x3-probe\n"
SPEC = dict(run_id="ba5-x3-probe", region="us-east-1", account="123456789012", bucket="x3-probe-bucket",
            ami="ami-12345678", subnet="subnet-12345678", security_group="sg-12345678",
            profile="BA5Worker", device="/dev/sda1", instance_type="c7i.4xlarge", disk_gib=80,
            shards=16, attempts=3, timeout_seconds=7200, spot_usd_hour="0.50", budget_usd="2.00",
            overhead_reserve_usd="0.50")
runtime, ceiling = cost.limits(SPEC)
code_sha = sha256(b"code").hexdigest()
plan = dict(SPEC, schema="ba5/v1", approved_runtime_seconds=runtime, modeled_ceiling_usd=ceiling,
            inputs={"input/code.tar": {"sha256": code_sha, "bytes": 4}},
            sources={"scratchpad/strategy_bt/harness/ba5_bootstrap.sh": sha256(BOOT).hexdigest()})
claims = dict(purpose="ba5-execution/v1", plan_sha256=sha256(common.encode(plan)).hexdigest(),
              run_id=SPEC["run_id"], region=SPEC["region"], bucket=SPEC["bucket"], account=SPEC["account"],
              code_sha256=code_sha, budget_usd=SPEC["budget_usd"], spot_usd_hour=SPEC["spot_usd_hour"],
              overhead_reserve_usd=SPEC["overhead_reserve_usd"], attempts=SPEC["attempts"],
              timeout_seconds=SPEC["timeout_seconds"], start_at=T0, deadline=T0 + runtime,
              cleanup_until=T0 + runtime + 600,
              watchdog=dict(group="ba5", name="ba5-watchdog-x3",
                            target="arn:aws:lambda:us-east-1:123456789012:function:ba5-watchdog-x3:1"))
token = {"claims": claims, "signature": "ab" * 256}
auth.signed = lambda tok, purpose, runtime="local": json.loads(common.encode(tok["claims"]))
os.environ.update(AWS_ACCESS_KEY_ID="X3TESTKEY", AWS_SECRET_ACCESS_KEY="x3secret",
                  AWS_SESSION_TOKEN="x3session")
DEADLINE = claims["deadline"]

clock.t = T0 + 10
authority = auth.Authority(token, plan)
ec2, = common.aws_clients("us-east-1", "ec2", authority=authority)
stub = Stubber(ec2)
stub.activate()


def reset_stub():
    global stub
    stub.deactivate()
    stub = Stubber(ec2)
    stub.activate()


def pending():
    try:
        stub.assert_no_pending_responses()
        return False
    except AssertionError:
        return True


stub.add_response("describe_instances", {"Reservations": []})
ec2.describe_instances()
check("deadline: call inside window reaches the client", not pending())
stub.add_response("describe_instances", {"Reservations": []})
clock.t = DEADLINE + 1
try:
    ec2.describe_instances()
    check("deadline: call after deadline blocked before send", False, "call went through")
except TimeoutError as exc:
    check("deadline: call after deadline blocked before send", pending(), f"TimeoutError: {exc}")
reset_stub()
stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-0123456789abcdef2"}]})
clock.t = DEADLINE - 60
try:
    ec2.run_instances(**launch.request(plan, BOOT, DEADLINE, 0, token))
    check("deadline: RunInstances within 120s of deadline blocked", False, "went through")
except TimeoutError as exc:
    check("deadline: RunInstances within 120s of deadline blocked", pending(), f"TimeoutError: {exc}")
clock.t = T0 + 10
raises("budget: budget below reserve + minimum runtime refused",
       lambda: cost.limits(dict(SPEC, budget_usd="0.40")), ValueError)
clock.t = claims["cleanup_until"] + 1
raises("cleanup: cleanup phase refused after cleanup window",
       lambda: auth.Authority(token, plan, phase="cleanup"), TimeoutError)
clock.t = T0 + 10

reset_stub()
authority.bind_launch(plan, BOOT, token)
approved = launch.request(plan, BOOT, DEADLINE, 0, token)
stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-0123456789abcdef0"}]})
ec2.run_instances(**approved)
check("launch: approved RunInstances request accepted", not pending())
reset_stub()
tampered = dict(approved, InstanceType="c7i.8xlarge")
stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-0123456789abcdef1"}]})
try:
    ec2.run_instances(**tampered)
    check("launch: altered instance type rejected by SDK hook", False, "accepted")
except PermissionError as exc:
    check("launch: altered instance type rejected by SDK hook", pending(), f"PermissionError: {exc}")
reset_stub()
tampered_disk = dict(approved, BlockDeviceMappings=[dict(approved["BlockDeviceMappings"][0], Ebs=dict(
    approved["BlockDeviceMappings"][0]["Ebs"], VolumeSize=256))])
stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-0123456789abcdef3"}]})
try:
    ec2.run_instances(**tampered_disk)
    check("launch: altered root volume size rejected", False, "accepted")
except PermissionError as exc:
    check("launch: altered root volume size rejected", pending(), f"PermissionError: {exc}")

# ---- 4. teardown scope with fake EC2 ----
RUN = "ba5-x3-probe"


def tags(run, project="CoinTradeBA5"):
    return [{"Key": "Project", "Value": project}, {"Key": "BA5Run", "Value": run}]


class _Pager:
    def __init__(self, ec2_, op):
        self.ec2, self.op = ec2_, op

    def paginate(self, Filters=()):
        return [self.ec2.filtered(self.op, Filters)]


class FakeEC2:
    def __init__(self, instances, hide=False):
        self.instances = {i["InstanceId"]: i for i in instances}
        self.hide = hide
        self.describes = {}
        self.terminate_calls = []

    def get_paginator(self, op):
        return _Pager(self, op)

    def _match(self, inst, filters):
        for flt in filters:
            name, values = flt["Name"], flt["Values"]
            if name == "instance-state-name" and inst["State"]["Name"] not in values:
                return False
            if name.startswith("tag:"):
                key = name[4:]
                if not any(t["Key"] == key and t["Value"] in values for t in inst["Tags"]):
                    return False
        return True

    def filtered(self, op, filters):
        if op == "describe_instances":
            if self.hide:
                return {"Reservations": []}
            hits = [dict(i) for i in self.instances.values() if self._match(i, filters)]
            return {"Reservations": [{"Instances": hits}]} if hits else {"Reservations": []}
        if op == "describe_spot_instance_requests":
            return {"SpotInstanceRequests": []}
        if op == "describe_volumes":
            return {"Volumes": []}
        return {"NetworkInterfaces": []}

    def describe_instances(self, InstanceIds=None, **_):
        out = []
        for iid in InstanceIds or ():
            if iid in self.instances:
                self.describes[iid] = self.describes.get(iid, 0) + 1
                out.append(dict(self.instances[iid]))
                if self.instances[iid]["State"]["Name"] == "shutting-down":
                    self.instances[iid]["State"] = {"Name": "terminated"}
        return {"Reservations": [{"Instances": out}]} if out else {"Reservations": []}

    def terminate_instances(self, InstanceIds):
        self.terminate_calls.append(list(InstanceIds))
        for iid in InstanceIds:
            self.instances[iid]["State"] = {"Name": "shutting-down"}

    def cancel_spot_instance_requests(self, **_):
        return {}


own = dict(InstanceId="i-0000000000000099", State={"Name": "running"}, Tags=tags(RUN))
fake = FakeEC2([own], hide=True)
teardown.terminate(fake, RUN, known=[own["InstanceId"]], sleep=lambda _s: None)
check("teardown: known own instance hidden from tag index is confirmed terminated",
      fake.instances[own["InstanceId"]]["State"]["Name"] == "terminated" and fake.describes.get(own["InstanceId"], 0) >= 2,
      f"describes={fake.describes.get(own['InstanceId'])} calls={fake.terminate_calls}")
foreign = dict(InstanceId="i-0000000000000077", State={"Name": "running"}, Tags=tags("ba5-other-run"))
dup = dict(InstanceId="i-0000000000000078", State={"Name": "running"},
           Tags=[{"Key": "Project", "Value": "CoinTradeBA5"}, {"Key": "Project", "Value": "CoinTradeBA5"},
                 {"Key": "BA5Run", "Value": RUN}])
fake_b = FakeEC2([foreign, dup])
raises("teardown: foreign-run known instance never terminated (fails closed)",
       lambda: teardown.terminate(fake_b, RUN, known=[foreign["InstanceId"], dup["InstanceId"]],
                                  sleep=lambda _s: None), RuntimeError)
check("teardown: no terminate call touched foreign or duplicate-tag instances",
      all(foreign["InstanceId"] not in c and dup["InstanceId"] not in c for c in fake_b.terminate_calls))
raises("teardown: wildcard run id refused", lambda: teardown.tagged(fake_b, "ba5-*"), ValueError)

# ---- 5. sealed/holdout data cannot enter the sync list ----
check("sync: CODE allowlist has only harness/aws_sprint/orderblock code",
      all(n.startswith("scratchpad/strategy_bt/") and n.endswith((".py", ".sh")) and
          not any(bad in n for bad in ("trading_data", "cache", "external", "holdout", "sealed"))
          for n in launch.CODE))
code_blob, _boot, _sources = launch.code_bundle()
check("sync: code.tar members equal the allowlist exactly",
      set(tarfile.open(fileobj=BytesIO(code_blob)).getnames()) == set(launch.CODE))


def pbytes(dates, extra=None):
    cols = {"date": pa.array(dates, pa.date32()), "symbol": pa.array(["BTCUSDT"] * len(dates)),
            "close": pa.array([1.0] * len(dates))}
    if extra:
        cols[extra] = pa.array([1] * len(dates))
    buf = BytesIO()
    pq.write_table(pa.table(cols), buf)
    return buf.getvalue()


CUT = date(2023, 11, 6)
check("panel: in-TRAIN panel accepted",
      common.verify_panel_dates(pbytes([date(2020, 1, 1), CUT]), CUT)["max_close"] == "2023-11-06")
raises("panel: 2023-11-07 (post coin cutoff) rejected",
       lambda: common.verify_panel_dates(pbytes([date(2023, 11, 7)]), CUT), ValueError)
raises("panel: sealed 2026-06-02 rejected", lambda: common.verify_panel_dates(pbytes([date(2026, 6, 2)]), CUT), ValueError)
raises("panel: sealed-era row hidden in footer statistics rejected by footer()",
       lambda: common.footer(BytesIO(pbytes([date(2020, 1, 1), date(2026, 6, 2)])), CUT), ValueError)
raises("panel: holdout-flag column rejected",
       lambda: common.verify_panel_dates(pbytes([date(2020, 1, 1)], extra="holdout_flag"), CUT), ValueError)

# ---- 6. result manifest binding (real RSA check through the same claim path) ----
def rsa_signed(tok, purpose, *, runtime="local"):
    claims_ = tok["claims"]
    if claims_.get("purpose") != purpose or not auth.rsa_verify(PUB, common.encode(claims_),
                                                                bytes.fromhex(tok["signature"])):
        raise PermissionError("signature")
    return json.loads(common.encode(claims_))


auth.signed = rsa_signed
manifest = dict(interface_version="ba_interface/v1", scope="TRAIN", ba1_batch="x")
mhash = sha256(common.encode(manifest)).hexdigest()
good = dict(purpose="ba6-train-results/v1", manifest_sha256=mhash, point_in_time=True)
att = {"claims": good, "signature": sign(PRIV, common.encode(good)).hex()}
auth.verify_result_manifest(dict(manifest, result_attestation=att))
check("results: signed manifest binding verifies", True)
raises("results: altered manifest rejected", lambda: auth.verify_result_manifest(
    dict(manifest, ba1_batch="y", result_attestation=att)), Exception)
nopit = dict(purpose="ba6-train-results/v1", manifest_sha256=mhash, point_in_time=False)
raises("results: attestation without point_in_time rejected", lambda: auth.verify_result_manifest(
    dict(manifest, result_attestation={"claims": nopit, "signature": sign(PRIV, common.encode(nopit)).hex()})),
    Exception)
reuse = {"claims": dict(good, purpose="ba5-execution/v1"), "signature": sign(PRIV, common.encode(dict(good, purpose="ba5-execution/v1"))).hex()}
raises("results: execution approval reused as result attestation rejected", lambda: auth.verify_result_manifest(
    dict(manifest, result_attestation=reuse)), Exception)

# ---- 7. Lambda import depth (static path arithmetic, as executed by ba5_common/research_paths) ----
raises("watchdog: ba5_common REPO arithmetic fails at Lambda /var/task depth",
       lambda: Path("/var/task/ba5_common.py").resolve().parent.parents[2], IndexError)
raises("watchdog: research_paths REPO_ROOT arithmetic fails at /var/task depth",
       lambda: Path("/var/task/research_paths.py").resolve().parents[3], IndexError)

# ---- 8. cost proposal numbers (pure arithmetic from the shipped limits()) ----
for bid, budget, hours in (("0.40", "6.00", 8), ("0.40", "6.00", 4)):
    spec = dict(SPEC, spot_usd_hour=bid, budget_usd=budget, overhead_reserve_usd="1.00", attempts=3,
                timeout_seconds=hours * 3600)
    secs, mx = cost.limits(spec)
    print(f"limits bid={bid} budget={budget} timeout_h={hours}: runtime_s={secs} modeled_ceiling_usd={mx}")

failed = [r for r in RESULTS if not r["ok"]]
print(json.dumps(dict(total=len(RESULTS), passed=len(RESULTS) - len(failed), failed=[r["name"] for r in failed])))
