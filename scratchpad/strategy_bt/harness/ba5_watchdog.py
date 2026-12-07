"""Entry point for an independently scheduled, versioned BA5 cleanup function."""
import json
import os
import time

from ba5_authority import Authority, WATCHDOG_FIELDS
from ba5_common import aws_clients
from ba5_teardown import terminate


def handler(event, _context):
    # The deployment operator installs this approval independently of the launcher.
    approval = json.loads(os.environ["BA5_WATCHDOG_APPROVAL"])
    authority = Authority(approval, phase="cleanup", watchdog_event=event)
    c = authority.claims
    # Scheduler precision can be one minute. The launcher verifies that its
    # trigger precedes the actual deadline; all destructive work waits here.
    remaining = c["deadline"] - time.time()
    if remaining > 119:
        raise ValueError("BA5 watchdog was invoked before the authorized schedule")
    if remaining > 0:
        time.sleep(remaining)
    authority.check()
    ec2, sts = aws_clients(c["region"], "ec2", "sts", authority=authority)
    if sts.get_caller_identity()["Account"] != c["account"]:
        raise ValueError("watchdog AWS account differs from signed run")
    terminate(ec2, c["run_id"], cleanup_deadline=c["cleanup_until"])
    return {key: c[key] for key in WATCHDOG_FIELDS}
