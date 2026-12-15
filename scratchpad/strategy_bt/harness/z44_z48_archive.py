"""Read only archived TRAIN scores. No extraction, strategy calls or price inputs."""
import io
import json
import os
import tarfile
from math import isfinite

from research_paths import require_trading_data_dir, require_within_trading_data

# Lanes with an archived results.tar only (r12/r14/r16/r18 have no results).
COUNTS = {24: 66785, 26: 20771, 28: 66785, 30: 64535, 32: 78870}


def summarize(lane):
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    source = root / f"cache/z{lane}_20261214/aws_r{lane-13}/results.tar"
    path = require_within_trading_data(source)
    import pyarrow.parquet as pq
    count = COUNTS[lane]
    seen = bytearray(count)
    best, smallest, np = -float("inf"), 1., 0
    with tarfile.open(path, "r|*", bufsize=1048576) as archive:
        for member in archive:
            if not member.isfile() or not member.name.endswith(".parquet"):
                continue
            raw = archive.extractfile(member).read()
            cols = ["ordinal", "scope", "status", "evidence"]
            table = pq.ParquetFile(io.BytesIO(raw)).read(columns=cols, use_threads=False)
            for ordinal, scope, status, evidence in zip(*table.columns):
                idx, arm = divmod(ordinal.as_py(), 7)
                if arm != 0:
                    continue
                if not 0 <= idx < count or seen[idx] or scope.as_py() != "TRAIN_ONLY_NOT_G" or status.as_py() != "ok":
                    raise ValueError((lane, idx, scope, status))
                seen[idx] = 1
                row = json.loads(evidence.as_py())
                score = row["benchmarks"]["BTC"]
                if score["dates"][-1] > "2023-11-06" or not isfinite(score["strategy"]["total_return"]):
                    raise ValueError(idx)
                best = max(best, score["strategy"]["total_return"])
                p = row.get("hac_intersection_p")
                if p is not None:
                    if not 0 <= p <= 1:
                        raise ValueError(p)
                    smallest, np = min(smallest, p), np + 1
    if not all(seen):
        raise ValueError((lane, sum(seen), count))
    return count, best, np, smallest if np else None


if __name__ == "__main__":
    for lane in COUNTS:
        print(lane, summarize(lane), flush=True)
