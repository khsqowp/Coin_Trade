"""BA5 signed deployment authority. The issuer's private key stays off-host."""
from base64 import b64decode
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

from ba5_common import REPO, digest, encode, validate_run_id
from ba5_cost import WATCHDOG_CLEANUP_SECONDS, limits, number

WATCHDOG_FIELDS = ("run_id", "account", "region", "bucket", "deadline", "cleanup_until")
BUDGET_FIELDS = ("budget_usd", "spot_usd_hour", "overhead_reserve_usd", "attempts", "timeout_seconds")

TRUST_KEY = None if REPO is None else REPO / ".git/ba5_approval_public.pem"  # None in Lambda
LAMBDA_TRUST_KEY = Path(__file__).resolve().with_name("ba5_watchdog_public.pem")
WATCHDOG_CALLS = frozenset({"GetCallerIdentity", "DescribeInstances", "DescribeSpotInstanceRequests",
                           "CancelSpotInstanceRequests", "TerminateInstances", "DescribeVolumes",
                           "DescribeNetworkInterfaces", "DeleteVolume", "DeleteNetworkInterface"})
CLEANUP_CALLS = WATCHDOG_CALLS | {"ListObjectsV2", "GetObject", "DeleteObject"}
WATCHDOG_MUTATIONS = {"CancelSpotInstanceRequests", "TerminateInstances",
                      "DeleteVolume", "DeleteNetworkInterface"}
WORKER_CALLS = frozenset({"ListObjectsV2", "GetObject", "PutObject"})
# Controller work phase: explicit list instead of any operation the SDK can reach.
WORK_CALLS = frozenset({
    "RunInstances", "DescribeImages", "DescribeInstances", "DescribeSpotInstanceRequests",
    "DescribeVolumes", "DescribeNetworkInterfaces", "TerminateInstances",
    "CancelSpotInstanceRequests", "DeleteVolume", "DeleteNetworkInterface",
    "GetCallerIdentity", "GetBucketLocation", "GetBucketVersioning",
    "GetBucketLifecycleConfiguration", "GetSchedule",
    "ListObjectsV2", "GetObject", "PutObject", "DeleteObject"})


def _der(data, tag):
    if len(data) < 2 or data[0] != tag:
        raise ValueError("invalid RSA public key DER tag")
    size, offset = data[1], 2
    if size >= 128:
        width = size & 127
        if not 1 <= width <= 2 or len(data) < offset + width:
            raise ValueError("invalid RSA public key DER length")
        size = int.from_bytes(data[offset:offset + width], "big")
        offset += width
    end = offset + size
    if end > len(data):
        raise ValueError("truncated RSA public key")
    return data[offset:end], data[end:]


def rsa_public_key(pem):
    match = re.fullmatch(rb"-----BEGIN PUBLIC KEY-----\s+([A-Za-z0-9+/=\s]+)-----END PUBLIC KEY-----\s*", pem)
    if not match:
        raise ValueError("expected RSA SubjectPublicKeyInfo PEM")
    spki, tail = _der(b64decode(b"".join(match[1].split()), validate=True), 0x30)
    algorithm, fields = _der(spki, 0x30)
    bits, extra = _der(fields, 0x03)
    if tail or extra or algorithm != bytes.fromhex("06092a864886f70d0101010500") or bits[:1] != b"\0":
        raise ValueError("expected RSA public key")
    integers, tail = _der(bits[1:], 0x30)
    modulus, fields = _der(integers, 0x02)
    exponent, extra = _der(fields, 0x02)
    n, e = int.from_bytes(modulus, "big"), int.from_bytes(exponent, "big")
    if tail or extra or not 2048 <= n.bit_length() <= 4096 or n % 2 == 0 or e != 65537:
        raise ValueError("unsupported RSA public key")
    return n, e


def rsa_verify(public, message, signature):
    """Verify a SHA-256 PKCS#1 v1.5 signature with the bundled public key."""
    modulus, exponent = rsa_public_key(public)
    width = (modulus.bit_length() + 7) // 8
    value = int.from_bytes(signature, "big")
    if len(signature) != width or value >= modulus:
        return False
    digest_info = bytes.fromhex("3031300d060960864801650304020105000420") + sha256(message).digest()
    expected = b"\x00\x01" + b"\xff" * (width - len(digest_info) - 3) + b"\x00" + digest_info
    return hmac.compare_digest(pow(value, exponent, modulus).to_bytes(width, "big"), expected)


def _lambda_verify(claims, signature):
    fd = os.open(LAMBDA_TRUST_KEY, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as key:
        mode = os.fstat(fd).st_mode
        if not stat.S_ISREG(mode) or mode & 0o022 or not os.fstatvfs(fd).f_flag & os.ST_RDONLY:
            raise PermissionError("BA5 watchdog requires an immutable bundled trust key")
        public = key.read(4097)
    if len(public) > 4096 or not rsa_verify(public, encode(claims), signature):
        raise PermissionError("BA5 approval signature verification failed")


def signed(token, purpose, *, runtime="local"):
    if not isinstance(token, dict) or set(token) != {"claims", "signature"}:
        raise ValueError("missing signed BA5 approval")
    claims = token["claims"]
    signature = token["signature"]
    if (not isinstance(claims, dict) or claims.get("purpose") != purpose
            or not isinstance(signature, str) or not re.fullmatch(r"[0-9a-f]{512,1024}", signature)
            or len(signature) % 2):
        raise ValueError("invalid signed BA5 approval envelope")
    if runtime == "lambda":
        _lambda_verify(claims, bytes.fromhex(signature))
        return json.loads(encode(claims))
    if TRUST_KEY is None:
        raise PermissionError("BA5 approval trust key is unavailable in this runtime")
    key = os.open(TRUST_KEY, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(key)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            raise PermissionError("BA5 trust key must be root-owned and protected")
        sig = os.memfd_create("ba5-signature")
        try:
            os.write(sig, bytes.fromhex(signature))
            result = subprocess.run(
                ["/usr/bin/openssl", "dgst", "-sha256", "-verify", f"/proc/self/fd/{key}",
                 "-signature", f"/proc/self/fd/{sig}"],
                pass_fds=(key, sig), input=encode(claims), capture_output=True, timeout=5)
        finally:
            os.close(sig)
    finally:
        os.close(key)
    if result.returncode:
        raise PermissionError("BA5 approval signature verification failed")
    return json.loads(encode(claims))


def verify_train_source(token, config, metadata=None):
    from datetime import date
    from ba5_common import train_cutoff

    claims = signed(token, "ba5-train-source/v1")
    cutoff = train_cutoff(config)
    start, end = (claims.get(key) for key in ("min_close", "max_close"))
    if (any(not isinstance(value, str) or date.fromisoformat(value).isoformat() != value
            for value in (start, end)) or not start <= end <= str(cutoff)
            or type(claims.get("rows")) is not int or claims["rows"] <= 0):
        raise ValueError("invalid signed TRAIN panel bounds")
    panel = config["panel"]
    inventory = claims.get("sources")
    if (claims.get("config_sha256") != digest(encode(config))
            or claims.get("panel_sha256") != panel["sha256"]
            or claims.get("market") != config["market"] or claims.get("train_end") != config["train_end"]
            or claims.get("point_in_time") is not True or not isinstance(inventory, list)
            or not inventory):
        raise ValueError("TRAIN provenance does not bind approved configuration and source inventory")
    for item in inventory:
        train_cutoff(dict(market=config["market"], train_end=item["last_close"]))
        if (item["last_close"] > config["train_end"]
                or not isinstance(item.get("source"), str) or not item["source"]
                or not re.fullmatch(r"[0-9a-f]{64}", item.get("sha256", ""))):
            raise ValueError("invalid TRAIN source inventory entry")
    if not set(panel.get("delisted", {}).values()) <= {item["source"] for item in inventory}:
        raise ValueError("TRAIN source inventory omits delisting provenance")
    for key in ("min_close", "max_close", "rows"):
        if metadata is not None and claims.get(key) != metadata[key]:
            raise ValueError("TRAIN source attestation disagrees with panel metadata")
    return claims


def verify_result_manifest(manifest):
    claims = signed(manifest.get("result_attestation"), "ba6-train-results/v1")
    unsigned = {key: value for key, value in manifest.items() if key != "result_attestation"}
    if claims.get("manifest_sha256") != digest(encode(unsigned)) or claims.get("point_in_time") is not True:
        raise ValueError("BA6 result provenance does not bind manifest")


class Authority:
    def __init__(self, token, plan=None, *, phase="work", envelope=None, watchdog_event=None, runtime="local"):
        if runtime not in ("local", "lambda") or runtime == "lambda" and (phase != "cleanup" or plan is not None):
            raise ValueError("invalid BA5 authority runtime or scope")
        self.runtime = runtime
        self._launch_requests = frozenset()
        self._cleanup_deadline = None
        self.claims = signed(token, "ba5-execution/v1", runtime=runtime)
        self._signed_envelope = encode(token)
        self.phase = phase
        if phase not in ("work", "worker", "cleanup"):
            raise ValueError("invalid BA5 authorization phase")
        c = self.claims
        validate_run_id(c["run_id"])
        if (any(type(c[k]) is not int for k in ("start_at", "deadline", "cleanup_until"))
                or not c["start_at"] < c["deadline"] < c["cleanup_until"] <= c["deadline"] + WATCHDOG_CLEANUP_SECONDS
                or not isinstance(c.get("watchdog"), dict)):
            raise ValueError("BA5 requires an independent, armed run watchdog and finite windows")
        watchdog = c["watchdog"]
        prefix = f'arn:aws:lambda:{c["region"]}:{c["account"]}:function:'
        if (set(watchdog) != {"group", "name", "target"}
                or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", watchdog[k]) for k in ("group", "name"))
                or not re.fullmatch(re.escape(prefix) + r"[A-Za-z0-9_-]{1,64}:[1-9][0-9]*", watchdog["target"])):
            raise ValueError("BA5 watchdog must name a scoped schedule and versioned cleanup function")
        if plan is not None:
            self.match_plan(plan)
        elif phase == "cleanup" and watchdog_event == {key: c[key] for key in WATCHDOG_FIELDS}:
            pass
        elif phase != "worker" or envelope != tuple(c[k] for k in (
                "region", "bucket", "account", "run_id", "deadline", "code_sha256")):
            raise ValueError("BA5 approval does not match worker envelope")
        self.check()

    def revalidate(self):
        if signed(json.loads(self._signed_envelope), "ba5-execution/v1", runtime=self.runtime) != self.claims:
            raise PermissionError("BA5 authority claims changed after verification")
        self.check()

    def match_plan(self, plan):
        c = self.claims
        if (c["plan_sha256"] != digest(encode(plan))
                or any(c[k] != plan[k] for k in ("region", "bucket", "account", "run_id"))
                or c["code_sha256"] != plan["inputs"]["input/code.tar"]["sha256"]
                or any(c[k] != plan[k] for k in BUDGET_FIELDS)):
            raise ValueError("BA5 approval does not match plan")
        self.check_budget(plan)

    def bind_launch(self, plan, boot, token):
        from ba5_launch import request

        if self.phase != "work" or encode(token) != self._signed_envelope:
            raise PermissionError("launch binding requires the original work approval")
        self.match_plan(plan)
        if digest(boot) != plan["sources"]["scratchpad/strategy_bt/harness/ba5_bootstrap.sh"]:
            raise PermissionError("bootstrap differs from the approved BA5 source")
        self._launch_requests = frozenset(
            encode(request(plan, boot, self.claims["deadline"], attempt, token))
            for attempt in range(plan["attempts"])
        )

    def check_budget(self, plan):
        computed, ceiling = limits(plan)
        c = self.claims
        if (computed != plan["approved_runtime_seconds"] or ceiling != plan["modeled_ceiling_usd"]
                or c["deadline"] - c["start_at"] > computed
                or number(ceiling) > number(c["budget_usd"])):
            raise ValueError("BA5 approved budget exceeded")

    def limit_watchdog(self, deadline):
        if self.runtime != "lambda" or not self.claims["deadline"] < deadline <= self.claims["cleanup_until"]:
            raise ValueError("invalid watchdog invocation deadline")
        self._cleanup_deadline = deadline

    def check(self, operation=None, *, now=None):
        now = time.time() if now is None else now
        c = self.claims
        end = c["cleanup_until"] if self.phase == "cleanup" else c["deadline"]
        if self._cleanup_deadline is not None:
            end = min(end, self._cleanup_deadline)
        if not c["start_at"] <= now < end:
            raise TimeoutError("BA5 approval window expired or not yet open")
        allowed = CLEANUP_CALLS if self.phase == "cleanup" else WORKER_CALLS if self.phase == "worker" else WORK_CALLS
        if self.runtime == "lambda":
            allowed = WATCHDOG_CALLS
            if operation in WATCHDOG_MUTATIONS and now < c["deadline"]:
                raise TimeoutError("BA5 watchdog cannot terminate before the signed deadline")
        if operation and allowed is not None and operation not in allowed:
            raise PermissionError(f"BA5 phase prohibits {operation}")
        if operation == "RunInstances" and c["deadline"] - now < 120:
            raise TimeoutError("insufficient time for BA5 instance launch")
        runtime, ceiling = limits(c)
        if c["deadline"] - c["start_at"] > runtime or number(ceiling) > number(c["budget_usd"]):
            raise ValueError("BA5 approved budget exceeded")

    def before_parameters(self, params, model, **_):
        self.check(model.name)
        c = self.claims
        service = model.service_model.service_name
        if service == "scheduler" and (model.name != "GetSchedule" or params != {
                "GroupName": c["watchdog"]["group"], "Name": c["watchdog"]["name"]}):
            raise PermissionError("scheduler request outside signed BA5 watchdog")
        if model.name == "RunInstances" and encode(params) not in self._launch_requests:
            raise PermissionError("EC2 request differs from the approved BA5 launch")
        if service == "s3":
            prefix = f'ba5/{c["run_id"]}/'
            key = params.get("Key", params.get("Prefix"))
            if (params.get("Bucket") != c["bucket"] or params.get("ExpectedBucketOwner") != c["account"]
                    or key is not None and not key.startswith(prefix)
                    or key is None and model.name in WORKER_CALLS):
                raise PermissionError("S3 request outside signed BA5 run")

    def before_send(self, event_name, **_):
        self.check(event_name.rsplit(".", 1)[-1])
