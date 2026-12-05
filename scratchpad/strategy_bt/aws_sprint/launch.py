"""Launch one isolated, time-limited Spot smoke instance and terminate it."""
import argparse
import base64
from decimal import Decimal
import hashlib
import json
import signal
import time

from common import Aws, AwsError, RUN_PATTERN, add_spend, spend, validated, workspace
from runner import SMOKE_MARKER
from teardown import cleanup, instances, requests

MAX_COST_USD = Decimal("5")
MAX_SPOT_HOUR_USD = Decimal("0.50")
MAX_MINUTES = 30
CLEANUP_BUFFER_SECONDS = 300
ROOT_GIB = 12
INSTANCE_TYPE = "c6i.large"
CANONICAL_OWNER = "099720109477"
FIXTURE = b"coin-trade-sprint-smoke\n"


def user_data(run_id):
    marker = f"{SMOKE_MARKER} {validated(RUN_PATTERN, run_id)}"
    return f"""#!/bin/bash
set -eu
trap 'shutdown -P now' EXIT
read -r uptime _ </proc/uptime
remaining=$(({MAX_MINUTES} - 2 - ${{uptime%.*}} / 60))
test "$remaining" -gt 0
shutdown -P "+$remaining"
printf '%s' {FIXTURE.hex()} | timeout 10 python3 -c '
import hashlib, sys
assert hashlib.sha256(bytes.fromhex(sys.stdin.read())).hexdigest() == "{hashlib.sha256(FIXTURE).hexdigest()}"
'
echo '{marker}' > /dev/console
sleep 60
"""


def parameters(args, device):
    tags = [{"Key": "project", "Value": "sprint"},
            {"Key": "sprint-run", "Value": args.run_id}]
    return {
        "ImageId": args.ami, "InstanceType": INSTANCE_TYPE,
        "MinCount": 1, "MaxCount": 1, "ClientToken": args.run_id,
        "InstanceInitiatedShutdownBehavior": "terminate",
        "InstanceMarketOptions": {"MarketType": "spot", "SpotOptions": {
            "MaxPrice": format(args.spot_hour_usd, "f"), "SpotInstanceType": "one-time",
            "InstanceInterruptionBehavior": "terminate"}},
        "MetadataOptions": {"HttpTokens": "required", "HttpEndpoint": "enabled"},
        "NetworkInterfaces": [{"DeviceIndex": 0, "SubnetId": args.subnet,
                               "Groups": [args.security_group],
                               "AssociatePublicIpAddress": False,
                               "DeleteOnTermination": True}],
        "BlockDeviceMappings": [{"DeviceName": device, "Ebs": {
            "VolumeSize": ROOT_GIB, "VolumeType": "gp3", "Encrypted": True,
            "DeleteOnTermination": True}}],
        "TagSpecifications": [{"ResourceType": kind, "Tags": tags}
                              for kind in ("instance", "volume", "spot-instances-request")],
        "UserData": base64.b64encode(user_data(args.run_id).encode()).decode(),
    }


def inspect_placement(aws, args):
    images = aws.call("ec2", "describe-images", "--image-ids", args.ami,
                      "--owners", CANONICAL_OWNER)["Images"]
    if len(images) != 1:
        raise ValueError("expected one Canonical AMI")
    image = images[0]
    device = image.get("RootDeviceName")
    mappings = image.get("BlockDeviceMappings", [])
    if (not image.get("Name", "").startswith("ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-")
            or image.get("Architecture") != "x86_64" or image.get("State") != "available"
            or image.get("RootDeviceType") != "ebs" or image.get("ProductCodes")
            or len(mappings) != 1 or mappings[0].get("DeviceName") != device
            or not 1 <= mappings[0].get("Ebs", {}).get("VolumeSize", 0) <= ROOT_GIB):
        raise ValueError("AMI must be stock Ubuntu 24.04 with one small EBS root")
    groups = aws.call("ec2", "describe-security-groups", "--group-ids",
                      args.security_group)["SecurityGroups"]
    subnets = aws.call("ec2", "describe-subnets", "--subnet-ids", args.subnet)["Subnets"]
    if (len(groups) != 1 or len(subnets) != 1
            or groups[0]["VpcId"] != subnets[0]["VpcId"]
            or groups[0]["IpPermissions"] or groups[0]["IpPermissionsEgress"]
            or subnets[0].get("AssignIpv6AddressOnCreation")
            or subnets[0].get("Ipv6Native")):
        raise ValueError("expected an IPv4 subnet and isolated security group in the same VPC")
    return device


def reserve(args):
    price = args.spot_hour_usd
    if not price.is_finite() or not 0 < price <= MAX_SPOT_HOUR_USD:
        raise ValueError("Spot bid must be positive and at most USD 0.50/hour")
    if price.as_tuple().exponent < -5:
        raise ValueError("use at most five decimals for the Spot bid")
    # Compute for 30 minutes and reserve a full day for the root volume.
    return price * Decimal("0.5") + ROOT_GIB * Decimal("0.12") / 30 + Decimal("0.05")


def await_marker(aws, instance_id, run_id, deadline):
    marker = f"{SMOKE_MARKER} {run_id}"
    while time.monotonic() < deadline:
        try:
            result = aws.call("ec2", "get-console-output", "--instance-id",
                              instance_id, "--latest")
        except AwsError as exc:
            if exc.code not in {"InvalidInstanceID.NotFound", "IncorrectInstanceState"}:
                raise
        else:
            output = result.get("Output") or ""
            # CLI/API versions may return console contents as base64 or plain text.
            try:
                decoded = base64.b64decode(output, validate=True).decode(errors="replace")
            except ValueError:
                decoded = output
            if marker in {line.strip() for line in decoded.splitlines()}:
                return
        time.sleep(5)
    raise RuntimeError("guest smoke marker missing before cleanup deadline")


def launch(aws, args):
    device = inspect_placement(aws, args)
    if instances(aws) or requests(aws):
        raise RuntimeError("existing sprint instance or request must be cleaned up first")
    state = workspace(f".runtime/{args.run_id}.submitted")
    with state.open("x") as record:
        record.write("Submission started. Use teardown and audit before another attempt.\n")
    deadline = time.monotonic() + MAX_MINUTES * 60 - CLEANUP_BUFFER_SECONDS
    ids = []
    try:
        result = aws.call("ec2", "run-instances", "--cli-input-json",
                          json.dumps(parameters(args, device)))
        ids = [row["InstanceId"] for row in result["Instances"]]
        if len(ids) != 1:
            raise RuntimeError("unexpected instance count")
        await_marker(aws, ids[0], args.run_id, deadline)
    finally:
        cleanup(aws, args.run_id, ids)


def terminate_signal(_signum, _frame):
    raise SystemExit("interrupted, running cleanup")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("run-id", "ami", "subnet", "security-group"):
        parser.add_argument(f"--{flag}", required=True)
    parser.add_argument("--spot-hour-usd", required=True, type=Decimal)
    add_spend(parser)
    args = parser.parse_args()
    workspace(".runtime")
    for pattern, value in ((RUN_PATTERN, args.run_id), (r"ami-[a-f0-9]{17}", args.ami),
                           (r"subnet-[a-f0-9]{17}", args.subnet),
                           (r"sg-[a-f0-9]{17}", args.security_group)):
        validated(pattern, value)
    estimate = reserve(args)
    apply = spend(args, estimate, MAX_COST_USD)
    if apply:
        signal.signal(signal.SIGTERM, terminate_signal)
        aws = Aws()
        # Serialize new smoke submissions across sessions on this server.
        import fcntl
        with workspace(".runtime/launch.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            launch(aws, args)
    print(json.dumps({"run": args.run_id, "reserve_usd": str(estimate),
                      "guest_smoke_and_termination_verified": apply}))


if __name__ == "__main__":
    main()
