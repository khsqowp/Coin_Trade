"""BA5 signed deployment authority. The issuer's private key stays off-host."""
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

from ba5_common import REPO, digest, encode, validate_run_id
from ba5_cost import CLEANUP_RESERVE_SECONDS, limits, number

WATCHDOG_FIELDS = ("run_id", "account", "region", "bucket", "deadline", "cleanup_until")
BUDGET_FIELDS = ("budget_usd", "spot_usd_hour", "overhead_reserve_usd", "attempts", "timeout_seconds")

TRUST_KEY = REPO / ".git/ba5_approval_public.pem"
CLEANUP_CALLS = frozenset({
    "GetCallerIdentity", "DescribeInstances", "DescribeSpotInstanceRequests",
    "CancelSpotInstanceRequests", "TerminateInstances", "DescribeVolumes",
    "DescribeNetworkInterfaces", "DeleteVolume", "DeleteNetworkInterface",
    "ListObjectsV2", "GetObject", "DeleteObject",
})
WORKER_CALLS = frozenset({"ListObjectsV2", "GetObject", "PutObject"})


def signed(token, purpose):
    if not isinstance(token, dict) or set(token) != {"claims", "signature"}:
        raise ValueError("missing signed BA5 approval")
    claims = token["claims"]
    signature = token["signature"]
    if (not isinstance(claims, dict) or claims.get("purpose") != purpose
            or not isinstance(signature, str) or not re.fullmatch(r"[0-9a-f]{512,1024}", signature)
            or len(signature) % 2):
        raise ValueError("invalid signed BA5 approval envelope")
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


class Authority:
    def __init__(self, token, plan=None, *, phase="work", envelope=None, watchdog_event=None):
        self.claims = signed(token, "ba5-execution/v1")
        self._signed_envelope = encode(token)
        self.phase = phase
        if phase not in ("work", "worker", "cleanup"):
            raise ValueError("invalid BA5 authorization phase")
        c = self.claims
        validate_run_id(c["run_id"])
        if (any(type(c[k]) is not int for k in ("start_at", "deadline", "cleanup_until"))
                or not c["start_at"] < c["deadline"] < c["cleanup_until"] <= c["deadline"] + CLEANUP_RESERVE_SECONDS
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
        if signed(json.loads(self._signed_envelope), "ba5-execution/v1") != self.claims:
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

    def check_budget(self, plan):
        computed, ceiling = limits(plan)
        c = self.claims
        if (computed != plan["approved_runtime_seconds"] or ceiling != plan["modeled_ceiling_usd"]
                or c["deadline"] - c["start_at"] > computed
                or number(ceiling) > number(c["budget_usd"])):
            raise ValueError("BA5 approved budget exceeded")

    def check(self, operation=None, *, now=None):
        now = time.time() if now is None else now
        c = self.claims
        if not c["start_at"] <= now < c["cleanup_until" if self.phase == "cleanup" else "deadline"]:
            raise TimeoutError("BA5 approval window expired or not yet open")
        allowed = CLEANUP_CALLS if self.phase == "cleanup" else WORKER_CALLS if self.phase == "worker" else None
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
        if model.name == "RunInstances":
            options = params["InstanceMarketOptions"]
            spot = options["SpotOptions"]
            if (params["MinCount"] != 1 or params["MaxCount"] != 1
                    or options["MarketType"] != "spot" or spot["SpotInstanceType"] != "one-time"
                    or number(spot["MaxPrice"]) != number(c["spot_usd_hour"])):
                raise PermissionError("EC2 request exceeds signed BA5 compute limits")
        if service == "s3":
            prefix = f'ba5/{c["run_id"]}/'
            key = params.get("Key", params.get("Prefix"))
            if (params.get("Bucket") != c["bucket"] or params.get("ExpectedBucketOwner") != c["account"]
                    or key is not None and not key.startswith(prefix)
                    or key is None and model.name in WORKER_CALLS):
                raise PermissionError("S3 request outside signed BA5 run")

    def before_send(self, event_name, **_):
        self.check(event_name.rsplit(".", 1)[-1])
