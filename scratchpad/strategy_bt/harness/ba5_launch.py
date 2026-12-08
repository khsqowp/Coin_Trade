"""Offline plan by default. Explicit plan-bound approval enables S3 and EC2."""
import argparse
from datetime import date, datetime, timezone
import fcntl
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import tarfile
import time

from ba5_common import (REPO, SCOPE, SEALED_DATE, Store, atomic, aws_clients, data, digest,
                        encode, panel_snapshot, train_cutoff)
from ba5_authority import Authority, WATCHDOG_FIELDS
from ba5_common import verify_train_source
from ba5_cost import TYPES, estimate, limits, number
from ba5_collect import collect
from ba5_teardown import purge, resources, tagged, terminate

BASE = "scratchpad/strategy_bt/"
CODE = tuple(BASE + name for name in (
    "orderblock_loop/research_paths.py",
    *("aws_sprint/" + n + ".py" for n in (
        "ba1_batch", "ba1_panel", "i_crypto_lane_s", "i_crypto_lane_p_r2", "lane_t_us_etf")),
    *("harness/" + n + ".py" for n in (
        "ba2_registry", "ba2_loaders", "ba2_adapters", "ba2_eval", "ba2_plugins_coin",
        "ba2_plugins_us", "ba4_registry", "ba4_signals", "hx_coin", "hx_us", "h5_coin_core",
        "h10_delisted_panel", "CR2_panel", "c1_universe", "plugins_coin", "plugins_coin_r3",
        "plugins_us", "ba5_common", "ba5_authority", "ba5_cost", "ba5_evidence", "ba5_worker")),
    "harness/ba5_run_shards.sh", "harness/ba5_bootstrap.sh",
))
Z8_CODE = tuple(BASE + "harness/" + name + ".py" for name in (
    "FX3_checkpoint", "FX5_shards", "ba3_analysis", "ba3_engine", "ba3_run",
    "ba5_collect", "ba5_launch", "ba5_teardown", "ba6_ingest", "ba6_surface",
    "k1_kernel", "k1_view", "k2_atoms", "k2_common", "k2_compose", "k2_executor", "k2_indicators",
    "k3_evaluate", "k3_exec", "k3_hash", "k3_pilot", "rm0_contract", "rm1_benchmark",
    "rm1_regime", "rm1_rescore", "rm1b_nav", "rm1b_rescore", "rm3_registry", "rm4_position",
    "s1_ablation", "s1_search", "y1_route", "y2_store", "y3_batch", "y3_bench", "z2_backfill_y3",
    "z3_cli", "z3_route", "z8_transport", "z8_k3_worker", "z8_inputs", "z8_budget", "z8_collect_merge", "z8_promote",
))

PATTERNS = {
    "run_id": r"ba5-[a-z0-9-]{1,48}",
    "region": r"[a-z]{2}-[a-z]+-[0-9]", "account": r"[0-9]{12}",
    "bucket": r"[a-z0-9][a-z0-9-]{2,61}", "ami": r"ami-[0-9a-f]{8,17}",
    "subnet": r"subnet-[0-9a-f]{8,17}", "security_group": r"sg-[0-9a-f]{8,17}",
    "profile": r"[A-Za-z0-9_+=,.@-]{1,64}", "device": r"/dev/[a-z0-9]{2,12}",
}


def settings(spec):
    allowed = set(PATTERNS) | {
        "config", "instance_type", "shards", "attempts", "timeout_seconds",
        "disk_gib", "spot_usd_hour", "budget_usd", "overhead_reserve_usd",
    }
    if set(spec) != allowed:
        raise ValueError("unexpected or missing BA5 spec keys")
    for key, pattern in PATTERNS.items():
        if not re.fullmatch(pattern, spec[key]):
            raise ValueError(f"invalid {key}")
    cpus, _ = TYPES[spec["instance_type"]]
    for key, lo, hi in (("shards", 1, cpus), ("attempts", 1, 6),
                        ("timeout_seconds", 180, 86400), ("disk_gib", 64, 256)):
        if type(spec[key]) is not int or not lo <= spec[key] <= hi:
            raise ValueError(f"invalid {key}")
    if number(spec["spot_usd_hour"]) < number("0.001"):
        raise ValueError("EC2 spot bid must be at least 0.001 USD/hour")
    return limits(spec)


def code_bundle(extra=()):
    """Capture the exact requested source files, including untracked frozen dependencies."""
    from research_paths import require_within_repository

    snapshots = {}
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name in (*CODE, *extra):
            path = require_within_repository(REPO / name)
            if not path.is_file() or path.stat().st_size > 1024**2:
                raise ValueError(f"invalid allowlisted source: {name}")
            blob = path.read_bytes()
            snapshots[name] = digest(blob)
            info = tarfile.TarInfo(name)
            info.size = len(blob)
            archive.addfile(info, BytesIO(blob))
            if name.endswith("/ba5_bootstrap.sh"):
                boot = blob
    if buffer.tell() > 16 * 1024**2:
        raise ValueError("code archive exceeds bootstrap limit")
    return buffer.getvalue(), boot, snapshots


def _supported_plugins(market):
    from ba2_registry import list_plugins
    import ba4_registry

    ba2_market = {"crypto": "coin", "us": "us_etf"}[market]
    plugins = {p.name: p for p in list_plugins(ba2_market)}
    plugins.update({p.name: p for p in ba4_registry.NEW_PLUGINS if p.market == ba2_market})
    if market == "crypto":
        from plugins_coin import PLUGINS
        compatible = {"C01", "C02", "C03", "C04", "C05"}
        plugins.update({p.name: p for p in PLUGINS if p.prefix in compatible})
    elif market == "us":
        from hx_us import load_plugins
        plugins.update({p.name: p for p in load_plugins()})
    return plugins


def _validate_execution_contract(config, limit):
    earlier = config.get("earlier_end")
    if earlier is not None:
        if (not isinstance(earlier, str) or date.fromisoformat(earlier).isoformat() != earlier
                or earlier > str(limit) or date.fromisoformat(earlier) >= SEALED_DATE):
            raise ValueError("earlier diagnostic must be a canonical ISO date inside TRAIN")
    market = config["market"]
    if market == "us" and config.get("min_qvol_usd", 0) != 0:
        raise ValueError("US execution has no quote-volume threshold")
    plugins = _supported_plugins(market)
    missing = set(config["families"]) - set(plugins)
    if missing:
        raise ValueError(f"unsupported strategy families: {sorted(missing)}")
    for fam, axes in config["families"].items():
        plugin = plugins[fam]
        declared = getattr(plugin, "axes", None)
        if isinstance(declared, dict) and set(axes) != set(declared):
            raise ValueError(f"parameter axes mismatch for {fam}")
    entry = config["panel"]
    if "with_delisted" in config["universe_modes"]:
        delisted = entry.get("delisted")
        if not isinstance(delisted, dict) or not delisted:
            raise ValueError("with_delisted requires non-empty delisted provenance map")
        if market == "crypto":
            if entry.get("universe") != "um":
                raise ValueError("crypto cross-sectional families require a UM panel")
            delist_root = Path("external/crypto/binance_delisted")
            for source in delisted.values():
                if not isinstance(source, str):
                    raise ValueError("delisted provenance must be a relative path string")
                src = Path(source)
                if src.is_absolute() or delist_root not in src.parents or ".." in src.parts:
                    raise ValueError("each crypto delisting must name Binance delisted provenance")


def prepare(spec, source=None, *, z8=None):
    from ba1_batch import grid_size
    from ba1_panel import batch_identity

    runtime, ceiling = settings(spec)
    with data(spec["config"]).open("rb") as handle:
        raw_config = handle.read(1024**2 + 1)
    if len(raw_config) > 1024**2:
        raise ValueError("BA1 config exceeds 1 MiB")
    config = json.loads(raw_config)
    allowed = {"market", "train_end", "earlier_end", "universe_modes", "survivorship_gap",
               "null_draws", "checkpoint_groups", "families", "scenarios", "panel",
               "min_qvol_usd", "delist_haircut", "prior_trials"}
    if set(config) - allowed or set(config["panel"]) - {"path", "sha256", "universe", "delisted"}:
        raise ValueError("unknown BA1 configuration field")
    limit = train_cutoff(config)
    if config["market"] == "kr":
        raise ValueError("BA1 has no Korean execution adapter")
    actual = {(s["cost"], s["delay"]) for s in config["scenarios"]}
    if not {(1, 0), (2, 0), (1, 1)} <= actual or config["survivorship_gap"] != .05:
        raise ValueError("baseline, 2x cost, delayed fill and BA survivorship threshold required")
    if not 0 < config.get("checkpoint_groups", 0) <= 128:
        raise ValueError("set checkpoint_groups to 1..128 for interruption recovery")
    _validate_execution_contract(config, limit)
    cells = grid_size(config)
    if z8 is not None and cells > 400:
        raise ValueError("Z8 primary BA1 mapping grid exceeds 400 declared cells")
    if source is not None:
        verify_train_source(source, config)
    panel, metadata = panel_snapshot(config, require_all=True)
    extra = ()
    z8_payloads = {}
    if z8 is not None:
        from z8_transport import capture_inputs, grids, promotion_configs
        from z8_budget import RunBudget
        list(grids(z8))
        promotion_configs(config, z8, verify_panel=True, payloads=z8_payloads)
        budget = RunBudget.from_plan(spec, time.time() + runtime - 1)
        z8_payloads.update(capture_inputs(z8, budget))
        extra = Z8_CODE
    code, boot, sources = code_bundle(extra) if extra else code_bundle()
    batch = batch_identity(config)
    if any(digest((REPO / name).read_bytes()) != value for name, value in sources.items()):
        raise ValueError("code changed during plan creation")
    payloads = {"input/code.tar": code, "input/panel.parquet": panel,
                "input/config.json": encode(config)}
    payloads.update(z8_payloads)
    inputs = {key: dict(bytes=len(blob), sha256=digest(blob)) for key, blob in payloads.items()}
    inputs["input/panel.parquet"].update(metadata, destination=config["panel"]["path"])
    plan = dict(spec, schema="ba5/v1", scope_label=SCOPE, g_eligible=False, inputs=inputs,
                approved_runtime_seconds=runtime, modeled_ceiling_usd=ceiling,
                planned_cells=cells, cells_counted_in_denominator=0,
                input_bytes=sum(len(blob) for blob in payloads.values()),
                batch=batch, sources=sources, cost_table=estimate(cells, spec["shards"]))
    if z8 is not None:
        plan["z8"] = z8
        plan["planned_cells"] = sum(item["count"] for item in z8["grids"])
        plan["stage_one_cells"] = plan["planned_cells"]
        plan["stage_two_candidate_limit_per_market"] = z8["promotion"]["limit"]
        plan.pop("cost_table")
    if source is not None:
        verify_train_source(source, config, metadata)
        plan["train_source"] = source
    return plan, config, payloads, boot


def approved(path, plan, *, cleanup=False):
    if path is None:
        raise ValueError("--execute requires an approval file")
    path = data(path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
        metadata = os.fstat(handle.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.geteuid() or metadata.st_mode & 0o077:
            raise ValueError("approval file must be a regular private file")
        raw = handle.read(8193)
    if len(raw) > 8192:
        raise ValueError("approval file exceeds 8 KiB")
    token = json.loads(raw)
    Authority(token, plan, phase="cleanup" if cleanup else "work")
    return token


def request(plan, boot, deadline, attempt, token=None):
    argv = [plan[k] for k in ("region", "bucket", "account", "run_id")]
    argv += [str(deadline), plan["inputs"]["input/code.tar"]["sha256"]]
    shebang, body = boot.decode().split("\n", 1)
    # The signed envelope lives in the run's S3 input prefix; user data carries only its pin.
    pin = digest(encode(token)) if token is not None else ""
    user_data = (shebang + "\nBA5_WORKER_APPROVAL_SHA256=" + shlex.quote(pin)
                 + "\nset -- " + shlex.join(argv) + "\n" + body)
    if len(user_data.encode()) > 16384:
        raise ValueError("bootstrap exceeds EC2 user-data limit")
    tags = [{"Key": "Project", "Value": "CoinTradeBA5"},
            {"Key": "BA5Run", "Value": plan["run_id"]},
            {"Key": "BA5Deadline", "Value": str(deadline)}]
    return dict(ImageId=plan["ami"], InstanceType=plan["instance_type"], MinCount=1, MaxCount=1,
                ClientToken=digest(encode([plan["run_id"], deadline, attempt])),
                IamInstanceProfile={"Name": plan["profile"]}, UserData=user_data,
                InstanceInitiatedShutdownBehavior="terminate",
                MetadataOptions={"HttpTokens": "required", "HttpPutResponseHopLimit": 1},
                NetworkInterfaces=[dict(DeviceIndex=0, SubnetId=plan["subnet"],
                                        Groups=[plan["security_group"]],
                                        AssociatePublicIpAddress=False, DeleteOnTermination=True)],
                BlockDeviceMappings=[dict(DeviceName=plan["device"], Ebs=dict(
                    VolumeSize=plan["disk_gib"], VolumeType="gp3", Encrypted=True,
                    DeleteOnTermination=True))],
                InstanceMarketOptions=dict(MarketType="spot", SpotOptions=dict(
                    SpotInstanceType="one-time", MaxPrice=format(number(plan["spot_usd_hour"]), "f"))),
                TagSpecifications=[dict(ResourceType=kind, Tags=tags)
                                   for kind in ("instance", "volume", "network-interface", "spot-instances-request")])


def check_watchdog(scheduler, authority):
    c = authority.claims
    watchdog = c["watchdog"]
    schedule = scheduler.get_schedule(GroupName=watchdog["group"], Name=watchdog["name"])
    target = schedule["Target"]
    expression = schedule["ScheduleExpression"]
    match = re.fullmatch(r"at\(([^)]+)\)", expression)
    scheduled = (datetime.strptime(match[1], "%Y-%m-%dT%H:%M:%S")
                 .replace(tzinfo=timezone.utc).timestamp() if match else -1)
    cutoff = c["deadline"]
    expected = {key: c[key] for key in WATCHDOG_FIELDS}
    if (schedule["State"] != "ENABLED" or schedule["FlexibleTimeWindow"]["Mode"] != "OFF"
            or schedule.get("ScheduleExpressionTimezone", "UTC") != "UTC"
            or not cutoff - 119 <= scheduled <= cutoff - 60
            or target["Arn"] != watchdog["target"] or json.loads(target["Input"]) != expected):
        raise ValueError("independent BA5 watchdog does not match signed run and deadline")


def check_infrastructure(ec2, s3, plan):
    own = dict(Bucket=plan["bucket"], ExpectedBucketOwner=plan["account"])
    if s3.get_bucket_versioning(**own).get("Status"):
        raise ValueError("requires a never-versioned dedicated S3 bucket")
    location = s3.get_bucket_location(**own).get("LocationConstraint") or "us-east-1"
    if location != plan["region"]:
        raise ValueError("S3 and EC2 must share the approved region")
    rules = s3.get_bucket_lifecycle_configuration(**own)["Rules"]
    expiring = [rule.get("Filter") for rule in rules
                if rule.get("Status") == "Enabled" and rule.get("Expiration") == {"Days": 1}]
    prefix = f'ba5/{plan["run_id"]}/'
    if any({"Prefix": prefix + suffix} not in expiring for suffix in ("input/", "results/")):
        raise ValueError("BA5 requires external lifecycle expiry for abandoned run objects")
    images = ec2.describe_images(ImageIds=[plan["ami"]], Owners=[plan["account"]])["Images"]
    if len(images) != 1:
        raise ValueError("AMI must be owned by the approved account")
    ami = images[0]
    mappings = ami["BlockDeviceMappings"]
    if (ami["RootDeviceType"] != "ebs" or ami["Architecture"] != "x86_64"
            or ami["RootDeviceName"] != plan["device"] or len(mappings) != 1
            or mappings[0]["DeviceName"] != plan["device"] or "Ebs" not in mappings[0]):
        raise ValueError("requires an x86_64 EBS AMI with exactly one root mapping")


def supervise(ec2, store, plan, boot, deadline, known, *, token=None,
              clock=time.time, sleep=time.sleep):
    for attempt in range(plan["attempts"]):
        if deadline - clock() < 120:
            return
        if attempt:
            if "results/done.json" in set(store.keys("results/done.json")):
                return
            if tagged(ec2, plan["run_id"]):
                raise RuntimeError("previous instance still active")
            if deadline - clock() < 120:
                return
            if resources(ec2, "describe_spot_instance_requests", "SpotInstanceRequests",
                         plan["run_id"], {"Name": "state", "Values": ["open", "active"]}):
                raise RuntimeError("previous Spot request still pending or active")
        params = request(plan, boot, deadline, attempt, token)
        if deadline - clock() < 120:
            return
        try:
            response = ec2.run_instances(**params)
        except ec2.exceptions.ClientError as exc:
            if exc.response["Error"]["Code"] not in {
                "InsufficientInstanceCapacity", "SpotMaxPriceTooLow", "InsufficientCapacity"
            }:
                raise
            sleep(min(15, max(0, deadline - clock())))
            continue
        instance_id = response["Instances"][0]["InstanceId"]
        known.add(instance_id)
        while clock() < deadline:
            if "results/done.json" in set(store.keys("results/done.json")):
                return
            instance = ec2.describe_instances(InstanceIds=[instance_id])["Reservations"][0]["Instances"][0]
            if instance["State"]["Name"] == "terminated":
                known.discard(instance_id)
                return
            if instance["State"]["Name"] == "stopped":
                return
            sleep(min(15, max(0, deadline - clock())))
        return


def recover(ec2, store, plan, config, output, known=(), *, cleanup_deadline):
    terminate(ec2, plan["run_id"], known, cleanup_deadline=cleanup_deadline)
    claim = json.loads(store.get("claim.json"))
    if claim["plan_sha256"] != digest(encode(plan)):
        raise ValueError("stored run claim differs from approved plan")
    if "z8" in plan:
        from ba5_collect import collect_z8
        deadline = claim["deadline"]
        report = collect_z8(store, config, output, plan, deadline, cleanup_until=cleanup_deadline)
    else:
        report = collect(store, config, output, plan["batch"], plan["shards"],
                         source=plan["train_source"])
    if "z8" in plan:
        verified = {name for inventory in report["batches"].values() for name in inventory}
        purge(store, z8_parts=verified | report["followup_parts"].keys(), z8_inputs=plan["inputs"])
    else:
        purge(store)
    return report


def execute(plan, config, payloads, boot, token, *, cleanup=False):
    authority = Authority(token, plan, phase="cleanup" if cleanup else "work")
    verify_train_source(plan.get("train_source"), config, plan["inputs"]["input/panel.parquet"])
    if (digest(encode(config)) != plan["inputs"]["input/config.json"]["sha256"]
            or not cleanup and (set(payloads) != set(plan["inputs"]) or any(
                digest(blob) != plan["inputs"][key]["sha256"] for key, blob in payloads.items())
                or digest(boot) != plan["sources"][BASE + "harness/ba5_bootstrap.sh"])):
        raise ValueError("BA5 execution inputs differ from approved plan")
    deadline = authority.claims["deadline"]
    if not cleanup:
        authority.bind_launch(plan, boot, token)
    if not cleanup and deadline - time.time() < 180:
        raise ValueError("approval expires too soon")
    ec2, s3, sts = aws_clients(plan["region"], "ec2", "s3", "sts", authority=authority)
    if sts.get_caller_identity()["Account"] != plan["account"]:
        raise ValueError("AWS account differs from approved plan")
    store = Store(s3, plan)
    output = data(f'cache/ba5_runs/{plan["run_id"]}')
    if cleanup:
        return recover(ec2, store, plan, config, output, cleanup_deadline=authority.claims["cleanup_until"])

    scheduler, = aws_clients(plan["region"], "scheduler", authority=authority)
    check_watchdog(scheduler, authority)
    check_infrastructure(ec2, s3, plan)
    if next(store.keys(), None) is not None:
        raise ValueError("run prefix already contains objects")
    store.put("claim.json", encode(dict(plan_sha256=digest(encode(plan)), deadline=deadline)),
              exclusive=True)
    known = set()
    try:
        for key, blob in payloads.items():
            store.put(key, blob, exclusive=True)
        store.put("input/job.json", encode(dict(plan=plan, deadline=deadline)), exclusive=True)
        store.put("input/worker_approval.json", encode(token), exclusive=True)
        supervise(ec2, store, plan, boot, deadline, known, token=token)
    finally:
        cleanup_auth = Authority(token, plan, phase="cleanup")
        ec2, s3 = aws_clients(plan["region"], "ec2", "s3", authority=cleanup_auth)
        report = recover(ec2, Store(s3, plan), plan, config, output, known,
                         cleanup_deadline=cleanup_auth.claims["cleanup_until"])
    return report


def locked_execute(plan, config, payloads, boot, token, *, cleanup):
    def interrupted(_signum, _frame):
        raise SystemExit("termination requested")

    signal.signal(signal.SIGTERM, interrupted)
    locks = data("cache/ba5_locks")
    locks.mkdir(parents=True, exist_ok=True)
    with data(locks / (plan["run_id"] + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = execute(plan, config, payloads, boot, token, cleanup=cleanup)
    if not result["complete"]:
        raise SystemExit("partial result saved; missing cells counted")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", help="BA5 JSON spec inside trading_data")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--approval-file")
    parser.add_argument("--train-source")
    parser.add_argument("--plan-out")
    parser.add_argument("--cleanup", action="store_true")
    parser.add_argument("--recovery-plan", help="saved --plan-out receipt for cleanup without reading panel")
    parser.add_argument("--z8-spec", help="plan-pinned Z8 grid and promotion declaration")
    return parser


def check_args(parser, args):
    """Cross-field gates shared by main() and the offline runbook tests."""
    if (args.cleanup or args.approval_file) and not args.execute:
        parser.error("--cleanup and --approval-file require --execute")
    if args.execute and not args.approval_file:
        parser.error("--execute requires --approval-file")
    if args.recovery_plan and not args.cleanup:
        parser.error("--recovery-plan requires --cleanup")
    if args.execute and not args.train_source and not args.recovery_plan:
        parser.error("--execute requires a signed --train-source inventory")


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    check_args(parser, args)
    if args.recovery_plan:
        plan = json.loads(data(args.recovery_plan).read_bytes())["plan"]
        token = approved(args.approval_file, plan, cleanup=True)
        spec = json.loads(data(args.spec).read_bytes())
        if any(plan.get(key) != value for key, value in spec.items()) or "config" not in spec:
            raise ValueError("recovery spec differs from signed plan")
        config = json.loads(data(plan["config"]).read_bytes())
        locked_execute(plan, config, {}, b"", token, cleanup=True)
        return
    source = None
    if args.train_source:
        with data(args.train_source).open("rb") as handle:
            raw_source = handle.read(1024**2 + 1)
        if len(raw_source) > 1024**2:
            raise ValueError("TRAIN source inventory exceeds 1 MiB")
        source = json.loads(raw_source)
    spec = json.loads(data(args.spec).read_bytes())
    if args.z8_spec:
        with data(args.z8_spec).open("rb") as handle:
            raw_z8 = handle.read(1024**2 + 1)
        if len(raw_z8) > 1024**2:
            raise ValueError("Z8 declaration exceeds 1 MiB")
        plan, config, payloads, boot = prepare(spec, source, z8=json.loads(raw_z8))
    else:
        plan, config, payloads, boot = prepare(spec, source)
    report = dict(plan=plan, plan_sha256=digest(encode(plan)),
                  mode="dry-run" if not args.execute else "execute")
    if args.plan_out:
        atomic(data(args.plan_out), encode(report))
    print(json.dumps(report, indent=2), flush=True)
    if args.execute:
        token = approved(args.approval_file, plan, cleanup=args.cleanup)
        locked_execute(plan, config, payloads, boot, token, cleanup=args.cleanup)


if __name__ == "__main__":
    main()
