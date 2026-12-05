"""Shared spend, path and AWS CLI boundaries."""
import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).absolute().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT.parent / "orderblock_loop"))
from research_paths import (require_trading_data_dir, require_within_repository,
                            require_within_trading_data)

REGION = "ap-northeast-2"
STAGED_BUCKET = "coin-sprint-302263081555-apne2"
BUCKET_PATTERN = r"coin-trade-sprint-[0-9]{12}-[a-z0-9]{8}"
RUN_PATTERN = r"[a-z0-9][a-z0-9-]{7,39}"
ACTIONS = {
    "sts": {"get-caller-identity"},
    "s3api": {"create-bucket", "put-public-access-block", "put-bucket-tagging",
              "put-object", "head-object", "get-object", "list-buckets",
              "get-bucket-tagging"},
    "ec2": {"run-instances", "describe-instances", "terminate-instances",
            "describe-volumes", "describe-snapshots", "describe-addresses",
            "describe-nat-gateways", "get-console-output", "describe-images",
            "describe-security-groups", "describe-subnets",
            "describe-spot-instance-requests", "cancel-spot-instance-requests"},
    "elbv2": {"describe-load-balancers"},
    "elb": {"describe-load-balancers"},
    "rds": {"describe-db-instances", "describe-db-clusters"},
}


def validated(pattern, value):
    if not re.fullmatch(pattern, value):
        raise ValueError("invalid AWS identifier")
    return value


def data_root():
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def workspace(value):
    data_root()
    path = require_within_repository(ROOT / value)
    if ROOT not in path.parents:
        raise ValueError("workspace path must be inside aws_sprint")
    return path


def add_spend(parser: argparse.ArgumentParser):
    parser.add_argument("--yes-spend", action="store_true")
    parser.add_argument("--max-cost-usd", type=Decimal)


def spend(args, estimate, ceiling):
    cap = args.max_cost_usd
    if cap is not None and (not cap.is_finite() or not 0 < cap <= ceiling):
        raise ValueError(f"cost cap must be positive and at most USD {ceiling}")
    if args.yes_spend and (cap is None or estimate > cap):
        raise ValueError(f"estimated USD {estimate} requires an explicit sufficient cap")
    return args.yes_spend


class Aws:
    """AWS CLI with no profile, plugin, pager, metadata or default home cache."""

    def __init__(self):
        data_root()
        self.executable = shutil.which("aws")
        if self.executable is None:
            raise RuntimeError("AWS CLI missing")
        self.home = workspace(".runtime")
        self.home.mkdir(mode=0o700, exist_ok=True)

    def call(self, service, action, *args):
        if action not in ACTIONS.get(service, ()):
            raise ValueError("AWS action forbidden")
        allowed = {"PATH", "TRADING_DATA_DIR", "AWS_ACCESS_KEY_ID",
                   "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"}
        env = {key: value for key, value in os.environ.items() if key in allowed}
        if not env.get("AWS_ACCESS_KEY_ID") or not env.get("AWS_SECRET_ACCESS_KEY"):
            raise RuntimeError("explicit IAM credentials required in environment")
        env.update(HOME=str(self.home), TMPDIR=str(self.home),
                   XDG_CACHE_HOME=str(self.home), AWS_CONFIG_FILE="/dev/null",
                   AWS_SHARED_CREDENTIALS_FILE="/dev/null",
                   AWS_EC2_METADATA_DISABLED="true", AWS_MAX_ATTEMPTS="1",
                   AWS_CLI_AUTO_PROMPT="off", AWS_PAGER="")
        command = [self.executable, "--region", REGION, "--output", "json",
                   "--cli-connect-timeout", "5", "--cli-read-timeout", "15",
                   service, action, *map(str, args)]
        try:
            result = subprocess.run(command, env=env, capture_output=True,
                                    check=False, timeout=1800 if action == "put-object" else 30)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"{service} {action} timed out") from None
        if result.returncode:
            # Preserve only a validated service error code, never raw stderr.
            code = re.search(rb"An error occurred \(([A-Za-z0-9_.-]+)\)", result.stderr)
            raise AwsError(service, action, code[1].decode() if code else "unknown")
        return json.loads(result.stdout) if result.stdout.strip() else {}


class AwsError(RuntimeError):
    def __init__(self, service, action, code):
        self.code = code
        super().__init__(f"{service} {action} failed ({code})")
