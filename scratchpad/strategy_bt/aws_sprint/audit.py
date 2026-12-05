"""Read-only Seoul sprint inventory with regional shared-resource counts."""
import argparse
import json
import re

from common import Aws, BUCKET_PATTERN, workspace
from teardown import instances, requests, scope


def inventory(aws):
    report = {
        "sprint_instances": [row["InstanceId"] for row in instances(aws)],
        "sprint_spot_requests": [row["SpotInstanceRequestId"] for row in requests(aws)],
        "sprint_buckets": [row["Name"] for row in aws.call("s3api", "list-buckets")["Buckets"]
                           if re.fullmatch(BUCKET_PATTERN, row["Name"])],
    }
    for kind, action, field, options in (
        ("sprint_volumes", "describe-volumes", "Volumes", ()),
        ("sprint_snapshots", "describe-snapshots", "Snapshots", ("--owner-ids", "self")),
    ):
        report[kind] = len(aws.call("ec2", action, *options, "--filters", *scope())[field])
    for service, action, field in (
        ("ec2", "describe-addresses", "Addresses"),
        ("ec2", "describe-nat-gateways", "NatGateways"),
        ("elb", "describe-load-balancers", "LoadBalancerDescriptions"),
        ("elbv2", "describe-load-balancers", "LoadBalancers"),
        ("rds", "describe-db-instances", "DBInstances"),
        ("rds", "describe-db-clusters", "DBClusters"),
    ):
        rows = aws.call(service, action)[field]
        report[field] = sum(row.get("State") != "deleted" for row in rows)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", action="store_true")
    args = parser.parse_args()
    workspace(".runtime")
    if not args.query:
        print("Dry-run: list tagged sprint assets and shared regional inventory")
        return
    report = inventory(Aws())
    print(json.dumps(report, indent=2))
    if any(report[key] for key in report if key.startswith("sprint_") and key != "sprint_buckets"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
