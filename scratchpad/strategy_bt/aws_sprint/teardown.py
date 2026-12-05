"""Cancel requests and terminate only instances tagged for this sprint run."""
import argparse
import json
import time

from common import Aws, RUN_PATTERN, validated, workspace


def scope(run_id=None):
    filters = ["Name=tag:project,Values=sprint"]
    if run_id is not None:
        filters.append(f"Name=tag:sprint-run,Values={validated(RUN_PATTERN, run_id)}")
    return filters


def instances(aws, run_id=None):
    data = aws.call("ec2", "describe-instances", "--filters", *scope(run_id))
    return [instance for reservation in data["Reservations"]
            for instance in reservation["Instances"]
            if instance["State"]["Name"] != "terminated"]


def requests(aws, run_id=None):
    data = aws.call("ec2", "describe-spot-instance-requests", "--filters", *scope(run_id))
    return [request for request in data["SpotInstanceRequests"]
            if request["State"] in {"open", "active", "disabled"}]


def cleanup(aws, run_id, known_ids=(), *, deadline_seconds=100):
    deadline = time.monotonic() + deadline_seconds
    pending = set(known_ids)
    quiet = 0
    while time.monotonic() < deadline:
        try:
            spot = requests(aws, run_id)
            if spot:
                aws.call("ec2", "cancel-spot-instance-requests", "--spot-instance-request-ids",
                         *(request["SpotInstanceRequestId"] for request in spot))
            live = instances(aws, run_id)
        except RuntimeError:
            # A failed inventory or cancellation must not block termination of known IDs.
            if pending:
                aws.call("ec2", "terminate-instances", "--instance-ids", *sorted(pending))
            raise
        ids = sorted(pending | {row["InstanceId"] for row in live
                                 if row["State"]["Name"] != "shutting-down"})
        if ids:
            aws.call("ec2", "terminate-instances", "--instance-ids", *ids)
            pending.clear()
        quiet = quiet + 1 if not (ids or spot or live) else 0
        if quiet == 3:
            return
        time.sleep(5)
    raise RuntimeError(f"cleanup unconfirmed for run {run_id}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    workspace(".runtime")
    validated(RUN_PATTERN, args.run_id)
    if args.apply:
        cleanup(Aws(), args.run_id)
    print(json.dumps({"run": args.run_id, "termination_verified": args.apply}))


if __name__ == "__main__":
    main()
