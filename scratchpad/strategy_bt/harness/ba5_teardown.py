"""Run-scoped teardown. The CLI shares the launcher's explicit approval gate."""
import time

from ba5_common import PART


def resources(ec2, operation, collection, run_id, *extra):
    filters = [{"Name": "tag:BA5Run", "Values": [run_id]},
               {"Name": "tag:Project", "Values": ["CoinTradeBA5"]}, *extra]
    pages = ec2.get_paginator(operation).paginate(Filters=filters)
    return [item for page in pages for item in page[collection]]


def tagged(ec2, run_id):
    reservations = resources(ec2, "describe_instances", "Reservations", run_id, {
        "Name": "instance-state-name",
        "Values": ["pending", "running", "shutting-down", "stopping", "stopped"]})
    return [item for reservation in reservations for item in reservation["Instances"]]


def terminate(ec2, run_id, known=(), *, sleep=time.sleep):
    known = set(known)
    for attempt in range(16):
        requests = resources(ec2, "describe_spot_instance_requests", "SpotInstanceRequests",
                             run_id, {"Name": "state", "Values": ["open", "active"]})
        if requests:
            ec2.cancel_spot_instance_requests(
                SpotInstanceRequestIds=[r["SpotInstanceRequestId"] for r in requests])
        active = tagged(ec2, run_id)
        ids = known | {item["InstanceId"] for item in active
                       if item["State"]["Name"] != "shutting-down"}
        if ids:
            ec2.terminate_instances(InstanceIds=sorted(ids))
        known.clear()
        if not ids and not active and not requests and attempt >= 2:
            if drop_orphans(ec2, run_id):
                return
        sleep(5)
    raise RuntimeError("termination unconfirmed; use the scoped recovery command")


def drop_orphans(ec2, run_id):
    volumes = resources(ec2, "describe_volumes", "Volumes", run_id)
    interfaces = resources(ec2, "describe_network_interfaces", "NetworkInterfaces", run_id)
    for interface in interfaces:
        if interface["Status"] == "available" and not interface.get("Attachment"):
            ec2.delete_network_interface(NetworkInterfaceId=interface["NetworkInterfaceId"])
    for volume in volumes:
        if volume["State"] == "available" and not volume["Attachments"]:
            ec2.delete_volume(VolumeId=volume["VolumeId"])
    return not volumes and not interfaces


def purge(store):
    # Caller retains a verified local copy before deleting checkpoints.
    # Keep the tiny immutable claim so a run ID cannot be replayed.
    for key in list(store.keys()):
        if (key in {"input/code.tar", "input/config.json", "input/panel.parquet",
                    "input/job.json", "results/done.json"}
                or key.startswith("results/") and PART.fullmatch(key.removeprefix("results/"))):
            store.client.delete_object(**store.args(key))


if __name__ == "__main__":
    import sys
    from ba5_launch import main

    main([*sys.argv[1:], "--cleanup"])
