"""Run-scoped teardown. The CLI shares the launcher's explicit approval gate."""
import re
import time

from botocore.exceptions import ClientError

from ba5_common import PART, validate_run_id

INSTANCE_ID = re.compile(r"i-[0-9a-f]{8,17}")
SPOT_REQ_ID = re.compile(r"sir-[0-9a-zA-Z]{4,32}")
VOLUME_ID = re.compile(r"vol-[0-9a-f]{8,17}")
ENI_ID = re.compile(r"eni-[0-9a-f]{8,17}")


def _validate_filters(extra):
    for flt in extra:
        values = flt.get("Values", ()) if isinstance(flt, dict) else ()
        for val in values:
            if not isinstance(val, str) or "*" in val or "?" in val:
                raise ValueError(f"wildcard or non-string EC2 filter value rejected: {val!r}")


def _has_exact_tags(item, run_id):
    tags = item.get("TagSet") if "TagSet" in item else item.get("Tags")
    if not isinstance(tags, list) or not tags:
        return False
    for key, expected in (("Project", "CoinTradeBA5"), ("BA5Run", run_id)):
        if [tag.get("Value") for tag in tags if isinstance(tag, dict) and tag.get("Key") == key] != [expected]:
            return False
    return True


def _validate_id(value, pattern, label):
    if not isinstance(value, str) or "*" in value or "?" in value or not pattern.fullmatch(value):
        raise ValueError(f"invalid {label} identifier: {value!r}")
    return value


def resources(ec2, operation, collection, run_id, *extra):
    run_id = validate_run_id(run_id)
    _validate_filters(extra)
    filters = [{"Name": "tag:BA5Run", "Values": [run_id]},
               {"Name": "tag:Project", "Values": ["CoinTradeBA5"]}, *extra]
    pages = ec2.get_paginator(operation).paginate(Filters=filters)
    return [item for page in pages for item in page[collection]]


def tagged(ec2, run_id):
    run_id = validate_run_id(run_id)
    reservations = resources(ec2, "describe_instances", "Reservations", run_id, {
        "Name": "instance-state-name",
        "Values": ["pending", "running", "shutting-down", "stopping", "stopped"]})
    return [
        item for reservation in reservations for item in reservation["Instances"]
        if _has_exact_tags(item, run_id) and INSTANCE_ID.fullmatch(str(item.get("InstanceId", "")))
    ]


def terminate(ec2, run_id, known=(), *, sleep=time.sleep, cleanup_deadline=None):
    run_id = validate_run_id(run_id)
    known = {_validate_id(iid, INSTANCE_ID, "instance") for iid in known}
    for attempt in range(16):
        if cleanup_deadline is not None and time.time() >= cleanup_deadline:
            break
        known_active = []
        if known:
            try:
                response = ec2.describe_instances(InstanceIds=sorted(known))
            except ClientError as exc:
                if exc.response["Error"]["Code"] != "InvalidInstanceID.NotFound":
                    raise
                response = {}
            for group in response.get("Reservations", ()):
                for item in group["Instances"]:
                    if item["InstanceId"] not in known or not _has_exact_tags(item, run_id):
                        continue
                    if item["State"]["Name"] == "terminated":
                        known.remove(item["InstanceId"])
                    else:
                        known_active.append(item)
        raw_requests = resources(ec2, "describe_spot_instance_requests", "SpotInstanceRequests",
                                 run_id, {"Name": "state", "Values": ["open", "active"]})
        requests = [
            r for r in raw_requests
            if _has_exact_tags(r, run_id) and SPOT_REQ_ID.fullmatch(str(r.get("SpotInstanceRequestId", "")))
        ]
        if requests:
            ec2.cancel_spot_instance_requests(
                SpotInstanceRequestIds=[r["SpotInstanceRequestId"] for r in requests])
        active = tagged(ec2, run_id) + known_active
        ids = {item["InstanceId"] for item in active if item["State"]["Name"] != "shutting-down"}
        if ids:
            ec2.terminate_instances(InstanceIds=sorted(ids))
        if not known and not active and not requests and attempt >= 2:
            if drop_orphans(ec2, run_id):
                return
        delay = 5 if cleanup_deadline is None else max(0, min(5, cleanup_deadline - time.time()))
        sleep(delay)
    raise RuntimeError("termination unconfirmed; use the scoped recovery command")


def drop_orphans(ec2, run_id):
    run_id = validate_run_id(run_id)
    volumes = [
        v for v in resources(ec2, "describe_volumes", "Volumes", run_id)
        if _has_exact_tags(v, run_id) and VOLUME_ID.fullmatch(str(v.get("VolumeId", "")))
    ]
    interfaces = [
        eni for eni in resources(ec2, "describe_network_interfaces", "NetworkInterfaces", run_id)
        if _has_exact_tags(eni, run_id) and ENI_ID.fullmatch(str(eni.get("NetworkInterfaceId", "")))
    ]
    for interface in interfaces:
        if interface["Status"] == "available" and not interface.get("Attachment"):
            ec2.delete_network_interface(NetworkInterfaceId=interface["NetworkInterfaceId"])
    for volume in volumes:
        if volume["State"] == "available" and not volume["Attachments"]:
            ec2.delete_volume(VolumeId=volume["VolumeId"])
    return not volumes and not interfaces


def purge(store, *, z8_parts=(), z8_inputs=()):
    # Caller retains a verified local copy before deleting checkpoints.
    # Keep the tiny immutable claim so a run ID cannot be replayed.
    run_id = validate_run_id(getattr(store, "run_id", store.prefix.removeprefix("ba5/").removesuffix("/")))
    if store.prefix != f"ba5/{run_id}/":
        raise ValueError("store prefix does not match validated run_id")
    z8_keys = {"results/" + name for name in z8_parts
               if re.fullmatch(r"z8_(?:coin|us)_(?:[0-9]{8}|followup_[0-9]{3})\.parquet", name)}
    z8_keys.update(key for key in z8_inputs if re.fullmatch(
        r"input/z8_(?:k3_(?:coin|us)\.parquet|secondary_(?:config\.json|panel\.parquet))", key))
    for key in list(store.keys()):
        if (key in {"input/code.tar", "input/config.json", "input/panel.parquet",
                    "input/job.json", "input/worker_approval.json", "results/done.json"}
                or key in z8_keys
                or key.startswith("results/") and PART.fullmatch(key.removeprefix("results/"))):
            store.client.delete_object(**store.args(key))


if __name__ == "__main__":
    import sys
    from ba5_launch import main

    main([*sys.argv[1:], "--cleanup"])
