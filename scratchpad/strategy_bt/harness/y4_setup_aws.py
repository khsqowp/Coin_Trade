"""BA5 AWS setup: renders IAM/S3/Lambda/schedule inputs and prints the exact CLI steps.

Default is a dry run: files are rendered into --out-dir (outside the repo) and the steps are
printed; nothing is executed and no AWS client is created. --apply runs the automatic AWS and
local steps only after the operator types the confirmation phrase. The AMI bake, the root
trust-key install and the Lambda version publish are manual: printed, never run.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "aws_sprint"), str(HERE.parent / "orderblock_loop")]

from ba5_authority import WATCHDOG_FIELDS  # noqa: E402
from ba5_cost import TYPES, WATCHDOG_CLEANUP_SECONDS  # noqa: E402
from ba5_launch import PATTERNS  # noqa: E402
from y4_signer import outside_checkout  # noqa: E402

POLICY_FILE = HERE / "ba5_iam_policy.json"
WORKER_ROLE = "BA5Worker"
LAUNCHER_ROLE = "BA5Launcher"
WATCHDOG_ROLE = "BA5Watchdog"
SCHEDULER_ROLE = "BA5SchedulerInvoke"
PHRASE = "I APPROVE BA5 AWS SETUP"
NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
PLACEHOLDERS = ("WATCHDOG_FUNCTION", "WATCHDOG_VERSION", "WATCHDOG_GROUP", "WATCHDOG_NAME",
                "WORKER_ROLE_NAME", "INSTANCE_TYPE", "SUBNET_ID", "SG_ID", "AMI_ID", "RUN_ID",
                "BUCKET", "REGION", "ACCOUNT")


def render_policies(values):
    """Substitute every placeholder in the policy blocks; fail if any token remains."""
    blocks = json.loads(POLICY_FILE.read_bytes())
    mapping = {name: values[name.lower()] for name in PLACEHOLDERS}

    def fill(node):
        if isinstance(node, dict):
            return {key: fill(val) for key, val in node.items()}
        if isinstance(node, list):
            return [fill(item) for item in node]
        if isinstance(node, str):
            for name in sorted(PLACEHOLDERS, key=len, reverse=True):
                node = node.replace(name, mapping[name])
            return node
        return node

    rendered = {name: fill(block) for name, block in blocks.items()}
    text = json.dumps(rendered, sort_keys=True)
    leftover = [name for name in PLACEHOLDERS if re.search(rf"(?<![A-Za-z]){name}(?![A-Za-z])", text)]
    if leftover:
        raise ValueError(f"unrendered placeholders: {leftover}")
    return rendered


def validate(args):
    for key in ("account", "region", "bucket", "run_id", "ami", "subnet", "security_group"):
        value = getattr(args, key)
        if not re.fullmatch(PATTERNS[key], value):
            raise ValueError(f"invalid {key}")
    if args.instance_type not in TYPES:
        raise ValueError("instance type must be one of the priced BA5 types")
    for value in (args.watchdog_group, args.watchdog_name, args.watchdog_function):
        if not NAME.fullmatch(value):
            raise ValueError("invalid watchdog group, schedule name or function name")
    if not re.fullmatch(r"[1-9][0-9]*", args.watchdog_version):
        raise ValueError("watchdog version must be a published version number")
    if not args.deadline < args.cleanup_until <= args.deadline + WATCHDOG_CLEANUP_SECONDS:
        raise ValueError("cleanup_until must be after deadline and within the watchdog window")


def schedule_expression(deadline):
    """Inside the [deadline-119, deadline-60] window that check_watchdog accepts."""
    at = datetime.fromtimestamp(deadline - 90, tz=timezone.utc)
    return f"at({at.strftime('%Y-%m-%dT%H:%M:%S')})"


def write_files(args, out):
    account, region, bucket, run = args.account, args.region, args.bucket, args.run_id
    lifecycle = {"Rules": [
        {"ID": f"ba5-input-{run}", "Status": "Enabled",
         "Filter": {"Prefix": f"ba5/{run}/input/"}, "Expiration": {"Days": 1}},
        {"ID": f"ba5-results-{run}", "Status": "Enabled",
         "Filter": {"Prefix": f"ba5/{run}/results/"}, "Expiration": {"Days": 1}}]}
    launcher_trust = {"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Principal": {"AWS": args.launcher_principal}, "Action": "sts:AssumeRole"}]}
    target = {"Arn": f"arn:aws:lambda:{region}:{account}:function:{args.watchdog_function}:{args.watchdog_version}",
              "RoleArn": f"arn:aws:iam::{account}:role/{SCHEDULER_ROLE}",
              "Input": json.dumps({"run_id": run, "account": account, "region": region, "bucket": bucket,
                                   "deadline": args.deadline, "cleanup_until": args.cleanup_until},
                                  sort_keys=True)}
    if set(json.loads(target["Input"])) != set(WATCHDOG_FIELDS):
        raise AssertionError("scheduler input differs from the signed watchdog fields")
    rendered = render_policies(dict(region=region, account=account, run_id=run, bucket=bucket,
                                    ami_id=args.ami, subnet_id=args.subnet, sg_id=args.security_group,
                                    instance_type=args.instance_type, worker_role_name=WORKER_ROLE,
                                    watchdog_group=args.watchdog_group, watchdog_name=args.watchdog_name,
                                    watchdog_function=args.watchdog_function,
                                    watchdog_version=args.watchdog_version))
    policies = out / "policies"
    policies.mkdir(exist_ok=True)
    for name, doc in rendered.items():
        (policies / f"{name}.json").write_text(json.dumps(doc, indent=2))
    (out / "launcher_trust_policy.json").write_text(json.dumps(launcher_trust, indent=2))
    (out / "s3_lifecycle.json").write_text(json.dumps(lifecycle, indent=2))
    (out / "scheduler_target.json").write_text(json.dumps(target, indent=2))
    envelope = Path(args.approval_file).read_text()
    json.loads(envelope)
    env_path = out / "lambda_env.json"
    if env_path.exists():
        env_path.unlink()
    fd = os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(json.dumps({"Variables": {"BA5_WATCHDOG_APPROVAL": envelope}}))
    return policies


def steps(args, out, policies):
    """Ordered steps: (id, kind, payload). kind: aws | bundle | manual."""
    region, account, fn = args.region, args.account, args.watchdog_function
    pol = lambda name: f"file://{policies / name}.json"  # noqa: E731
    arn = lambda name: f"arn:aws:iam::{account}:role/{name}"  # noqa: E731
    region_arg = ["--region", region]
    return [
        ("s3-create", "aws", ["aws", "s3api", "create-bucket", "--bucket", args.bucket, *region_arg,
                              *([] if region == "us-east-1" else
                                ["--create-bucket-configuration", f"LocationConstraint={region}"])]),
        ("s3-block-public", "aws", ["aws", "s3api", "put-public-access-block", "--bucket", args.bucket,
            "--public-access-block-configuration",
            "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"]),
        ("s3-sse", "aws", ["aws", "s3api", "put-bucket-encryption", "--bucket", args.bucket,
            "--server-side-encryption-configuration",
            json.dumps({"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})]),
        ("s3-lifecycle", "aws", ["aws", "s3api", "put-bucket-lifecycle-configuration", "--bucket", args.bucket,
            "--lifecycle-configuration", f"file://{out / 's3_lifecycle.json'}"]),
        ("iam-worker-role", "aws", ["aws", "iam", "create-role", "--role-name", WORKER_ROLE,
            "--assume-role-policy-document", pol("worker_trust_policy")]),
        ("iam-worker-policy", "aws", ["aws", "iam", "put-role-policy", "--role-name", WORKER_ROLE,
            "--policy-name", "ba5-worker-s3", "--policy-document", pol("worker_identity_policy")]),
        ("iam-worker-profile", "aws", ["aws", "iam", "create-instance-profile", "--instance-profile-name", WORKER_ROLE]),
        ("iam-worker-profile-attach", "aws", ["aws", "iam", "add-role-to-instance-profile",
            "--instance-profile-name", WORKER_ROLE, "--role-name", WORKER_ROLE]),
        ("iam-launcher-role", "aws", ["aws", "iam", "create-role", "--role-name", LAUNCHER_ROLE,
            "--assume-role-policy-document", f"file://{out / 'launcher_trust_policy.json'}"]),
        ("iam-launcher-policy", "aws", ["aws", "iam", "put-role-policy", "--role-name", LAUNCHER_ROLE,
            "--policy-name", "ba5-launcher", "--policy-document", pol("launcher_identity_policy")]),
        ("iam-watchdog-role", "aws", ["aws", "iam", "create-role", "--role-name", WATCHDOG_ROLE,
            "--assume-role-policy-document", pol("watchdog_trust_policy")]),
        ("iam-watchdog-policy", "aws", ["aws", "iam", "put-role-policy", "--role-name", WATCHDOG_ROLE,
            "--policy-name", "ba5-watchdog", "--policy-document", pol("watchdog_identity_policy")]),
        ("iam-scheduler-role", "aws", ["aws", "iam", "create-role", "--role-name", SCHEDULER_ROLE,
            "--assume-role-policy-document", pol("scheduler_trust_policy")]),
        ("iam-scheduler-policy", "aws", ["aws", "iam", "put-role-policy", "--role-name", SCHEDULER_ROLE,
            "--policy-name", "ba5-scheduler", "--policy-document", pol("scheduler_invoke_policy")]),
        ("schedule-group", "aws", ["aws", "scheduler", "create-schedule-group", "--name",
                                   args.watchdog_group, *region_arg]),
        ("ami-bake", "manual", "Bake on a non-spot builder: install exactly the approved source tree "
            "(y4_ami_manifest.py --plan <receipt> --root <builder rootfs> must pass) and the frozen .venv and "
            "the root-owned trust key, then aws ec2 create-image --instance-id <builder> --no-reboot. "
            "Confirm with describe-images: x86_64, EBS root, exactly one block mapping."),
        ("lambda-bundle", "bundle", f"zip = ba5_watchdog.bundle(<{args.approval_public_key}>) -> {out / 'ba5_watchdog_bundle.zip'}"),
        ("lambda-log-group", "aws", ["aws", "logs", "create-log-group", "--log-group-name", f"/aws/lambda/{fn}",
                                     *region_arg]),
        ("lambda-create", "aws", ["aws", "lambda", "create-function", "--function-name", fn,
            "--runtime", args.lambda_runtime, "--architectures", "x86_64", "--handler", "ba5_watchdog.handler",
            "--role", arn(WATCHDOG_ROLE), "--zip-file", f"fileb://{out / 'ba5_watchdog_bundle.zip'}",
            "--timeout", "900", "--memory-size", "256", "--environment", f"file://{out / 'lambda_env.json'}",
            *region_arg]),
        ("lambda-publish", "manual", f"aws lambda publish-version --function-name {fn} {' '.join(region_arg)}"
            "  # the returned version is the --watchdog-version (the schedule target is versioned)"),
        ("schedule-create", "aws", ["aws", "scheduler", "create-schedule", "--group-name", args.watchdog_group,
            "--name", args.watchdog_name, "--schedule-expression", schedule_expression(args.deadline),
            "--schedule-expression-timezone", "UTC", "--flexible-time-window", "Mode=OFF", "--state", "ENABLED",
            "--target", f"file://{out / 'scheduler_target.json'}", *region_arg]),
        ("trust-key-install", "manual", "sudo install -o root -g root -m 0644 "
            f"{args.approval_public_key} /home/noroot/CODE/Coin_Trade/.git/ba5_approval_public.pem"),
    ]


def build_bundle(args, out):
    from ba5_watchdog import bundle
    public = Path(args.approval_public_key).read_bytes()
    target = out / "ba5_watchdog_bundle.zip"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(bundle(public))


def run(args):
    validate(args)
    out = outside_checkout(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    policies = write_files(args, out)
    rows = steps(args, out, policies)
    for step_id, kind, payload in rows:
        if kind == "aws":
            print(f"[AWS   ] {step_id}: {shlex.join(payload)}")
        else:
            print(f"[{kind.upper():<6}] {step_id}: {payload if isinstance(payload, str) else shlex.join(payload)}")
    if not args.apply:
        print("dry run: nothing executed. Re-run with --apply and the typed phrase to run the AWS and bundle steps.")
        return
    expected = f"{PHRASE} {args.account}"
    if input(f'Type exactly "{expected}" to continue: ').strip() != expected:
        raise SystemExit("confirmation phrase mismatch; nothing executed")
    for step_id, kind, payload in rows:
        if kind == "aws":
            print("running", step_id, flush=True)
            subprocess.run(payload, check=True)
        elif kind == "bundle":
            print("running", step_id, flush=True)
            build_bundle(args, out)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    text_flags = ("account", "region", "bucket", "run_id", "ami", "subnet", "security_group",
                  "instance_type", "launcher_principal", "watchdog_function", "watchdog_version",
                  "watchdog_group", "watchdog_name", "approval_file", "approval_public_key", "out_dir")
    for name in text_flags:
        p.add_argument("--" + name.replace("_", "-"), required=True)
    p.add_argument("--lambda-runtime", default="python3.12")
    p.add_argument("--deadline", type=int, required=True)
    p.add_argument("--cleanup-until", type=int, required=True)
    p.add_argument("--apply", action="store_true")
    return p


def main(argv=None):
    run(build_parser().parse_args(argv))


if __name__ == "__main__":
    main()
