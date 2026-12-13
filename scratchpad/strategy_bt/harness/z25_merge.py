"""Verify final R12 artifacts and combine exact integer exceedance counts."""
import argparse
import json

from ba5_common import SCOPE, atomic, data, digest, encode
from z25_common import MANIFEST_CAP, METHODS, load_job, read
from z25_run import inventory


def bounds(methods, total):
    lower = max((v["exceedances"] + 1) / (total + 1) for v in methods.values())
    upper = max((v["exceedances"] + total - v["paths"] + 1) / (total + 1)
                for v in methods.values())
    return lower, upper


def merge(job, results):
    batch, bundle, binding = load_job(job)
    folder = data(results)
    raw = read(folder / "manifest.json", MANIFEST_CAP)
    manifest = json.loads(raw)
    status = json.loads(read(folder / "status.json", 65536))
    total = batch["paths_per_method"]
    streams, parts = inventory(folder, bundle, binding, total)
    complete = all(v[method]["paths"] == total for v in streams.values() for method in METHODS)
    expected_state = "complete" if complete else "deadline"
    if (status != dict(state=expected_state, binding=binding, g_pass=0, manifest_sha256=digest(raw))
            or manifest != dict(scope=SCOPE, binding=binding, state=expected_state, g_pass=0,
                                parts=parts, streams=streams, paths_per_method=total,
                                added_evaluation_cells=0)):
        raise ValueError("R12 manifest, status or checkpoint hashes differ")
    combined = {}
    for cid, methods in streams.items():
        lower, upper = bounds(methods, total)
        combined[cid] = dict(methods=methods, raw_p_lower=lower, raw_p_upper=upper,
                             complete=all(v["paths"] == total for v in methods.values()))
    return dict(scope=SCOPE, binding=binding, state=expected_state, paths_per_method=total,
                results=combined, manifest_sha256=digest(raw), added_evaluation_cells=0, g_pass=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job")
    parser.add_argument("results")
    parser.add_argument("output")
    args = parser.parse_args()
    target = data(args.output)
    result = merge(args.job, args.results)
    atomic(target, encode(result))
