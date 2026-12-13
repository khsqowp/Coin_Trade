"""Run the frozen RM2 path streams and publish atomic JSON checkpoints."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import fcntl
import json
import time

import numpy as np

from ba5_common import SCOPE, atomic, data, digest, encode
from rm2_null import _path_sums, auto_block_length
from z25_common import CHUNK, DRAW, METHODS, RECEIPT_CAP, load_job, read, receipt_name, seed


class Stream:
    def __init__(self, row, method):
        values = np.asarray(row["tape"], dtype=float)
        self.n = len(values)
        mean = values.mean()
        self.threshold = self.n * mean
        self.prefix = np.r_[0.0, np.cumsum(np.tile(values - mean, 2))]
        self.length = auto_block_length(values)
        self.constant = np.ptp(values) == 0
        self.method = method
        self.rng = np.random.default_rng(seed(row["id"], method))

    def draw(self):
        if self.constant:
            return DRAW
        sums = _path_sums(self.prefix, self.n, DRAW, self.length, self.method, self.rng)
        return int(np.count_nonzero(sums >= self.threshold))


def checkpoint(folder, binding, cid, method, offset, paths, previous):
    path = folder / receipt_name(cid, method, offset)
    if not data(path).is_file():
        return None
    wrapper = json.loads(read(path, RECEIPT_CAP))
    rec = wrapper["receipt"]
    pin = digest(encode(rec))
    expected = (binding, cid, method, offset, paths, previous)
    actual = tuple(rec[k] for k in ("binding", "id", "method", "offset", "paths", "previous"))
    if (set(wrapper) != {"receipt", "sha256"} or pin != wrapper["sha256"] or actual != expected
            or type(rec["exceedances"]) is not int or not 0 <= rec["exceedances"] <= paths
            or (offset == 0 and (type(rec["first_draw"]) is not int
                                 or not 0 <= rec["first_draw"] <= min(DRAW, rec["exceedances"])))
            or (offset != 0 and rec["first_draw"] is not None)):
        raise ValueError(f"invalid receipt: {path.name}")
    rng = np.random.default_rng(0)
    rng.bit_generator.state = rec["rng_state"]
    return rec, pin


def run_stream(task):
    row, method, total, binding, folder, deadline = task
    cid, stream, previous = row["id"], Stream(row, method), None
    first_expected = row["prefix_exceedances"][METHODS.index(method)]
    for offset in range(0, total, CHUNK):
        count = min(CHUNK, total - offset)
        saved = checkpoint(folder, binding, cid, method, offset, count, previous)
        if saved:
            rec, previous = saved
            if offset == 0 and rec["first_draw"] != first_expected:
                raise ValueError("resumed historical prefix differs")
            stream.rng.bit_generator.state = rec["rng_state"]
            continue
        if time.monotonic() >= deadline:
            return
        exceedances = 0
        first = None
        for index in range(0, count, DRAW):
            if time.monotonic() >= deadline:
                return
            value = stream.draw()
            if offset == index == 0:
                first = value
                if value != first_expected:
                    raise ValueError(f"historical prefix differs for {cid} {method}")
            exceedances += value
        rec = dict(binding=binding, id=cid, method=method, offset=offset, paths=count,
                   previous=previous, exceedances=exceedances, first_draw=first,
                   rng_state=stream.rng.bit_generator.state)
        previous = digest(encode(rec))
        atomic(folder / receipt_name(cid, method, offset),
               encode(dict(receipt=rec, sha256=previous)))


def inventory(folder, bundle, binding, total, *, allow_gaps=False):
    streams, parts = {}, {}
    for row in bundle["representatives"]:
        cid = row["id"]
        streams[cid] = {}
        for method in METHODS:
            previous, count, hits = None, 0, 0
            for offset in range(0, total, CHUNK):
                paths = min(CHUNK, total - offset)
                saved = checkpoint(folder, binding, cid, method, offset, paths, previous)
                if saved is None:
                    break
                rec, previous = saved
                if offset == 0 and rec["first_draw"] != row["prefix_exceedances"][METHODS.index(method)]:
                    raise ValueError("manifest historical prefix differs")
                count += paths
                hits += rec["exceedances"]
                name = receipt_name(cid, method, offset)
                parts[name] = digest(read(folder / name, RECEIPT_CAP))
            streams[cid][method] = dict(paths=count, exceedances=hits)
    filenames = {p.name for p in folder.glob("*.receipt.json")}
    if not allow_gaps and filenames != parts.keys():
        raise ValueError("unexpected, displaced or non-contiguous checkpoint")
    return streams, parts


def execute_locked(folder, batch, bundle, binding, workers, deadline):
    total = batch["paths_per_method"]
    # S3 may have copied a later immutable receipt before an earlier one.
    inventory(folder, bundle, binding, total, allow_gaps=True)
    rates = batch["cpu_seconds_per_draw"]
    tasks = [(row, method, total, binding, folder, deadline)
             for row in bundle["representatives"] for method in METHODS]
    tasks.sort(key=lambda task: -rates[task[0]["id"]][task[1]])
    atomic(folder / "status.json", encode(dict(state="running", binding=binding, g_pass=0)))
    if workers == 1:
        for task in tasks:
            run_stream(task)
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            list(pool.map(run_stream, tasks))
    streams, parts = inventory(folder, bundle, binding, total)
    done = all(m["paths"] == total for pair in streams.values() for m in pair.values())
    state = "complete" if done else "deadline"
    manifest = dict(scope=SCOPE, binding=binding, state=state, g_pass=0, parts=parts, streams=streams,
                    paths_per_method=total, added_evaluation_cells=0)
    atomic(folder / "manifest.json", encode(manifest))
    atomic(folder / "status.json", encode(dict(state=state, binding=binding, g_pass=0,
                                                manifest_sha256=digest(encode(manifest)))))
    return manifest


def execute(job, output, workers):
    batch, bundle, binding = load_job(job)
    folder = data(output)
    local = folder.is_relative_to(data("cache/z25_20261214"))
    cloud = folder == data("z12/r12/results")
    if not (local or cloud) or not 1 <= workers <= (2 if local else 16):
        raise ValueError("invalid R12 output root or worker count")
    if local and batch["paths_per_method"] > DRAW:
        raise ValueError("local execution limited to one draw per stream")
    folder.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + batch["deadline_seconds"] - 300
    with data(folder / "z25_run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            return execute_locked(folder, batch, bundle, binding, workers, deadline)
        except BaseException:
            atomic(folder / "status.json", encode(dict(state="failed", binding=binding, g_pass=0)))
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job")
    parser.add_argument("output")
    parser.add_argument("--workers", type=int, required=True)
    args = parser.parse_args()
    print(execute(args.job, args.output, args.workers)["state"], flush=True)
