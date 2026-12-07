"""Offline BA5 approval signer. The private key stays outside the repo and trading_data.

keygen : print (default) or create (--execute) an RSA-3072 key pair in a new 0700 directory
         outside the checkout. The public PEM is then installed root-owned by the operator.
approve: read a --plan-out receipt, build the ba5-execution/v1 claims exactly as
         ba5_authority.Authority expects them, sign them, verify the signature with the
         public key, and write the {claims, signature} envelope 0600 under trading_data.

Residual risk: if this signer runs on the same host as the launcher, anything running as the
same user can read the key and self-approve. Off-host signing is the stronger arrangement.
"""
import argparse
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "aws_sprint"), str(HERE.parent / "orderblock_loop")]

import ba5_common as common  # noqa: E402
from ba5_authority import BUDGET_FIELDS, rsa_verify  # noqa: E402
from ba5_cost import WATCHDOG_CLEANUP_SECONDS, limits, number  # noqa: E402

OPENSSL = "/usr/bin/openssl"
KEY_BITS = 3072
PRIVATE_NAME = "approval_private.pem"
PUBLIC_NAME = "approval_public.pem"
TARGET = re.compile(r"[1-9][0-9]*")


def outside_checkout(path):
    """Refuse key material inside the repository or the trading data root."""
    target = Path(path).resolve()
    for root in (common.REPO, Path(os.environ.get("TRADING_DATA_DIR", "/nonexistent")).resolve()):
        if root is not None and (target == root.resolve() or root.resolve() in target.parents):
            raise ValueError("signing key material must stay outside the repository and trading_data")
    return target


def keygen_commands(directory):
    private = Path(directory) / PRIVATE_NAME
    public = Path(directory) / PUBLIC_NAME
    return [
        [OPENSSL, "genpkey", "-algorithm", "RSA", "-pkeyopt", f"rsa_keygen_bits:{KEY_BITS}",
         "-out", str(private)],
        [OPENSSL, "pkey", "-in", str(private), "-pubout", "-out", str(public)],
    ]


def keygen(directory, *, execute):
    target = outside_checkout(directory)
    commands = keygen_commands(target)
    if not execute:
        return {"mode": "dry-run", "directory": str(target), "commands": commands,
                "note": "re-run with --execute to create the key pair"}
    if target.exists():
        raise FileExistsError("key directory already exists; refusing to overwrite keys")
    os.mkdir(target, 0o700)
    old = os.umask(0o077)
    try:
        for argv in commands:
            subprocess.run(argv, check=True, capture_output=True, timeout=120)
    finally:
        os.umask(old)
    for name in (PRIVATE_NAME, PUBLIC_NAME):
        (target / name).chmod(0o600)
    return {"mode": "execute", "directory": str(target), "private_key": str(target / PRIVATE_NAME),
            "public_key": str(target / PUBLIC_NAME),
            "install_step": "as root: install -o root -g root -m 0644 <public_key> "
                            "/home/noroot/CODE/Coin_Trade/.git/ba5_approval_public.pem"}


def build_claims(report, *, start_at, deadline, cleanup_until, group, name, target):
    plan = report["plan"]
    if common.digest(common.encode(plan)) != report["plan_sha256"]:
        raise ValueError("plan receipt hash does not match its plan")
    if "train_source" not in plan:
        raise ValueError("plan lacks the signed TRAIN source inventory; plan with --train-source")
    runtime, ceiling = limits(plan)
    if runtime != plan["approved_runtime_seconds"] or ceiling != plan["modeled_ceiling_usd"]:
        raise ValueError("plan budget fields disagree with limits()")
    if not start_at < deadline < cleanup_until <= deadline + WATCHDOG_CLEANUP_SECONDS:
        raise ValueError("approval window must satisfy start < deadline < cleanup <= deadline+751")
    if deadline - start_at > runtime or number(ceiling) > number(plan["budget_usd"]):
        raise ValueError("approval window or ceiling exceeds the approved budget")
    prefix = f'arn:aws:lambda:{plan["region"]}:{plan["account"]}:function:'
    if not (target.startswith(prefix) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}:[1-9][0-9]*",
                                                      target[len(prefix):])):
        raise ValueError("watchdog target must be a versioned cleanup function in the plan account")
    if not all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) for value in (group, name)):
        raise ValueError("invalid watchdog schedule group or name")
    claims = dict(purpose="ba5-execution/v1", run_id=plan["run_id"], region=plan["region"],
                  bucket=plan["bucket"], account=plan["account"],
                  code_sha256=plan["inputs"]["input/code.tar"]["sha256"],
                  plan_sha256=report["plan_sha256"], start_at=start_at, deadline=deadline,
                  cleanup_until=cleanup_until,
                  watchdog=dict(group=group, name=name, target=target))
    claims.update({key: plan[key] for key in BUDGET_FIELDS})
    return claims


def sign(private, message):
    result = subprocess.run([OPENSSL, "dgst", "-sha256", "-sign", str(private)], input=message,
                            capture_output=True, timeout=60, check=False)
    if result.returncode:
        raise RuntimeError("openssl signing failed")
    return result.stdout.hex()


def approve(args):
    private = Path(args.private_key)
    public = Path(args.public_key)
    outside_checkout(private)
    mode = private.stat().st_mode
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise PermissionError("private key must not be group or world accessible")
    report = json.loads(common.data(args.plan_out).read_bytes())
    claims = build_claims(report, start_at=args.start_at, deadline=args.deadline,
                          cleanup_until=args.cleanup_until, group=args.watchdog_group,
                          name=args.watchdog_name, target=args.watchdog_target)
    message = common.encode(claims)
    envelope = {"claims": claims, "signature": sign(private, message)}
    if not rsa_verify(public.read_bytes(), message, bytes.fromhex(envelope["signature"])):
        raise RuntimeError("self-verification failed; nothing written")
    out = common.data(args.out)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(common.encode(envelope))
    return dict(written=str(out), run_id=claims["run_id"], deadline=claims["deadline"],
                cleanup_until=claims["cleanup_until"])


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    kg = sub.add_parser("keygen", help="create or print the signing key pair plan")
    kg.add_argument("--dir", required=True, help="new directory outside the repository")
    kg.add_argument("--execute", action="store_true")
    ap = sub.add_parser("approve", help="sign one approval for one plan receipt")
    ap.add_argument("--plan-out", required=True, help="receipt under trading_data from ba5_launch --plan-out")
    ap.add_argument("--private-key", required=True)
    ap.add_argument("--public-key", required=True)
    ap.add_argument("--start-at", type=int, required=True)
    ap.add_argument("--deadline", type=int, required=True)
    ap.add_argument("--cleanup-until", type=int, required=True)
    ap.add_argument("--watchdog-group", required=True)
    ap.add_argument("--watchdog-name", required=True)
    ap.add_argument("--watchdog-target", required=True, help="arn:aws:lambda:R:A:function:NAME:VERSION")
    ap.add_argument("--out", required=True, help="envelope path under trading_data (written 0600)")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "keygen":
        result = keygen(args.dir, execute=args.execute)
    else:
        result = approve(args)
    print(json.dumps(result, indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
