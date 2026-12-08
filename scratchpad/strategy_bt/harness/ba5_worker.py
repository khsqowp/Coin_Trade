"""Fresh Spot worker: restore committed chunks, run shards, publish closed files."""
from io import BytesIO
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import time

from ba5_common import (HERE, MAX_PART, Store, atomic, aws_clients, data, digest,
                        fetch_worker_approval, footer, repo_root, train_cutoff, validate_run_id,
                        verify_panel_dates)
from ba5_authority import Authority, verify_train_source
from ba1_batch import chunks, read_chunk
from ba1_panel import batch_identity


def install_inputs(store, plan, work):
    config_blob = store.get("input/config.json", 1024**2)
    if digest(config_blob) != plan["inputs"]["input/config.json"]["sha256"]:
        raise ValueError("config differs from approved plan")
    config = json.loads(config_blob)
    cutoff = train_cutoff(config)
    verify_train_source(plan.get("train_source"), config, plan["inputs"]["input/panel.parquet"])
    panel = store.get("input/panel.parquet")
    if digest(panel) != config["panel"]["sha256"]:
        raise ValueError("panel differs from approved config")
    footer(BytesIO(panel), cutoff, require_all=True)
    metadata = verify_panel_dates(panel, cutoff, require_all=True)
    verify_train_source(plan["train_source"], config, metadata)
    path = data(config["panel"]["path"])
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic(path, panel)
    path = data(work / "ba5_config.json")
    atomic(path, config_blob)
    if batch_identity(config) != plan["batch"]:
        raise ValueError("BA1 batch identity differs from controller")
    return config, path


def restore(store, output, expected, batch):
    published = set()
    for key in sorted(store.keys("results/")):
        name = key.removeprefix("results/")
        if name not in expected:
            continue
        target = data(output / name)
        atomic(target, store.get(key, MAX_PART))
        read_chunk(target, expected[name], batch)
        published.add(name)
    return published


def publish(store, output, expected, published, batch):
    for path in sorted(output.glob("ba1_part_*.parquet")):
        name = path.name
        if name in expected and name not in published:
            path = data(path)
            if path.stat().st_size > MAX_PART:
                raise ValueError("checkpoint exceeds per-object limit")
            read_chunk(path, expected[name], batch)
            store.put("results/" + name, path.read_bytes(), exclusive=True)
            published.add(name)


def work_shards(store, output, expected, plan, config_path, deadline):
    batch, count = plan["batch"], plan["shards"]
    published = restore(store, output, expected, batch)
    if len(published) == len(expected):
        store.put("results/done.json", b'{"complete":true}', exclusive=True)
        return
    processes = []
    try:
        for index in range(count):
            if time.time() >= deadline:
                raise TimeoutError("deadline reached before shard start")
            processes.append(subprocess.Popen(
                ["bash", str(HERE / "ba5_run_shards.sh"), str(config_path), str(output),
                 f"{index}/{count}"]))
        while time.time() < deadline:
            publish(store, output, expected, published, batch)
            codes = [p.poll() for p in processes]
            if all(code is not None for code in codes):
                publish(store, output, expected, published, batch)
                if any(codes) or len(published) != len(expected):
                    raise RuntimeError("shards did not finish")
                store.put("results/done.json", b'{"complete":true}', exclusive=True)
                return
            time.sleep(min(5, max(0, deadline - time.time())))
        raise TimeoutError("BA5 worker deadline reached")
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.kill()
        for proc in processes:
            proc.wait()


def main(argv):
    if len(argv) != 7:
        raise ValueError("missing signed BA5 worker envelope")
    region, bucket, owner, run, raw_deadline, checksum, pin = argv
    run = validate_run_id(run)
    deadline = int(raw_deadline)
    token = fetch_worker_approval(region, bucket, owner, run, pin)
    authority = Authority(token, phase="worker",
                          envelope=(region, bucket, owner, run, deadline, checksum))
    work = data(f"cache/ba5_worker/{run}")
    if shutil.disk_usage(work).free < 40 * 1024**3:
        raise RuntimeError("requires at least 40 GiB free")
    s3, = aws_clients(region, "s3", authority=authority)
    store = Store(s3, dict(bucket=bucket, account=owner, run_id=run))
    job = json.loads(store.get("input/job.json", 1024**2))
    plan = job["plan"]
    if (job["deadline"] != deadline or plan["run_id"] != run
            or plan["inputs"]["input/code.tar"]["sha256"] != checksum):
        raise ValueError("worker job differs from launch envelope")
    authority.match_plan(plan)
    from research_paths import require_within_repository
    for name, sha in plan["sources"].items():
        source = require_within_repository(repo_root() / name)
        if digest(source.read_bytes()) != sha:
            raise ValueError("AMI code differs from approved plan")
    if "z8" in plan:
        from z8_budget import RunBudget
        RunBudget.from_plan(plan, deadline, cleanup_until=authority.claims["cleanup_until"]).check()
    config, config_path = install_inputs(store, plan, work)
    if "z8" in plan:
        from z8_transport import work as work_z8
        return work_z8(store, config, data(work / "z8_checkpoints"), plan, deadline,
                       cleanup_until=authority.claims["cleanup_until"])
    # BA1's chunk writer uses a fixed ba1_ output namespace inside this BA5 run.
    output = data(work / "ba1_checkpoints")
    output.mkdir(exist_ok=True)
    expected = {f"ba1_part_{number:08d}.parquet": cells for number, cells in chunks(config)}
    work_shards(store, output, expected, plan, config_path, deadline)


if __name__ == "__main__":
    main(sys.argv[1:])
