"""Versioned Lambda handler and offline deployment bundle for BA5 cleanup."""
from io import BytesIO
import json
import os
import time
from zipfile import ZIP_DEFLATED, ZipFile

from ba5_authority import Authority, LAMBDA_TRUST_KEY, WATCHDOG_FIELDS, rsa_public_key
from ba5_common import HERE, aws_clients
from ba5_cost import WATCHDOG_MAX_WAIT_SECONDS, WATCHDOG_SAFETY_SECONDS
from ba5_teardown import terminate

HANDLER = "ba5_watchdog.handler"


def bundle(public_key):
    """Return a deployment ZIP with a pinned public key and no market code or data."""
    rsa_public_key(public_key)
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as archive:
        for name in ("ba5_watchdog.py", "ba5_authority.py", "ba5_common.py",
                     "ba5_cost.py", "ba5_teardown.py"):
            archive.writestr(name, (HERE / name).read_bytes())
        archive.writestr("research_paths.py",
                         (HERE.parent / "orderblock_loop/research_paths.py").read_bytes())
        archive.writestr(LAMBDA_TRUST_KEY.name, public_key)
    return out.getvalue()


def handler(event, context):
    approval = json.loads(os.environ["BA5_WATCHDOG_APPROVAL"])
    authority = Authority(approval, phase="cleanup", watchdog_event=event, runtime="lambda")
    c = authority.claims
    now = time.time()
    remaining = c["deadline"] - now
    cleanup_deadline = min(c["cleanup_until"],
                           now + context.get_remaining_time_in_millis() / 1000 - WATCHDOG_SAFETY_SECONDS)
    if remaining > WATCHDOG_MAX_WAIT_SECONDS:
        raise ValueError("BA5 watchdog was invoked before the authorized schedule")
    if max(c["deadline"], now) >= cleanup_deadline:
        raise TimeoutError("BA5 watchdog has no remaining cleanup window")
    authority.limit_watchdog(cleanup_deadline)
    if remaining > 0:
        time.sleep(remaining)
    authority.check()
    ec2, sts = aws_clients(c["region"], "ec2", "sts", authority=authority)
    if sts.get_caller_identity()["Account"] != c["account"]:
        raise ValueError("watchdog AWS account differs from signed run")
    terminate(ec2, c["run_id"], cleanup_deadline=cleanup_deadline)
    return {key: c[key] for key in WATCHDOG_FIELDS}



if __name__ == "__main__":
    import argparse

    from ba5_common import atomic, data

    parser = argparse.ArgumentParser(description="Build a BA5 cleanup Lambda ZIP offline.")
    parser.add_argument("public_key", help="issuer public PEM under trading_data")
    parser.add_argument("output", help="output ZIP under trading_data")
    args = parser.parse_args()
    with data(args.public_key).open("rb") as handle:
        public = handle.read(4097)
    if len(public) > 4096:
        raise ValueError("watchdog public PEM exceeds 4 KiB")
    atomic(data(args.output), bundle(public))
