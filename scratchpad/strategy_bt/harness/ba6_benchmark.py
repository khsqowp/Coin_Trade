"""Build and verify a synthetic million-row BA interface batch on the local HDD."""
import argparse
import json
import os
from pathlib import Path
import resource
import shutil
from time import perf_counter

import pyarrow as pa
import pyarrow.parquet as pq

from ba6_ingest import Batch, VERSION, digest, file_hash
from ba6_report import main as report
from ba6_test import END, START, fixture, row
from research_paths import create_exclusive_data_file, require_trading_data_dir, require_within_trading_data


def synthetic_parts(output, size):
    expected, parts = [], []
    base = fixture()
    prototype = row(0, "with_delisted", plugin="background", evidence=False)
    for offset in range(0, size, 25_000):
        part = []
        for i in range(offset, min(size, offset + 25_000)):
            if i < len(base):
                record = base[i]
            else:
                params = {"slot": i}
                payload = {key: prototype[key] for key in
                           ("interface_version", "market", "plugin", "universe_mode",
                            "cost_mult", "lag", "min_qvol_usd", "delist_haircut")}
                payload["params"] = params
                identity = digest(payload)
                del payload["universe_mode"]
                record = dict(prototype, params=params, cell_id=identity, pair_key=digest(payload),
                              status="FAILED" if i % 50 == 0 else "OK")
            part.append(record)
            expected.append(record["cell_id"])
        path = output / f"ba6_part_{offset:08d}.parquet"
        with os.fdopen(create_exclusive_data_file(path), "wb") as handle:
            pq.write_table(pa.Table.from_pylist(part), handle, compression="zstd")
        with path.open("rb") as handle:
            parts.append({"file": path.name, "rows": len(part), "sha256": file_hash(handle)})
    return expected, parts


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--size", type=int, choices=(18, 1_000_000), default=1_000_000)
    args = cli.parse_args()
    output = require_within_trading_data(args.directory)
    if not output.name.startswith("ba6_") or shutil.disk_usage(output.parent).free < 40 * 1024**3:
        raise ValueError("fresh ba6_* directory and at least 40 GiB required")
    output.mkdir()
    start = perf_counter()
    expected, shards = synthetic_parts(output, args.size)
    manifest = dict(interface_version=VERSION, scope="TRAIN", market="coin", train_start=START,
                    train_end=END, synthetic=True, expected_ids=expected, shards=shards,
                    axes={"example": {"slot": [0, 1, 2]}})
    path = output / "ba6_manifest.json"
    with os.fdopen(create_exclusive_data_file(path), "w") as handle:
        json.dump(manifest, handle, separators=(",", ":"))
    generation_seconds = perf_counter() - start
    generated = Batch(path, _generated=manifest)
    del expected, manifest
    start = perf_counter()
    result = report([str(path), "--out", str(output / "ba6_execution.json")], generated_batch=generated)
    pipeline_seconds = perf_counter() - start
    assert result["cells_counted_in_denominator"] == args.size
    assert sum(f["cells"] for f in result["families"].values()) == args.size
    assert result["candidate_count"] == (1 if args.size == 18 else 0)
    assert result["families"]["EXAMPLE"]["cells"] == 18
    assert result["gate_counts"]["plateau"] == {"evaluated": 3, "passed": 1}
    assert result["pair_counts"] == {"COMPARED": 3, "SURVIVORSHIP_FLAG": 0}
    if args.size == 1_000_000:
        assert result["families"]["BACKGROUND"]["failed"] == 19_999
        assert result["correlation"]["effective_trials"] == 999_983
        assert result["gate_counts"]["multiple_testing"]["passed"] == 0
    timings = dict(rows=args.size, shards=len(shards), generation_seconds=generation_seconds,
                   pipeline_seconds=pipeline_seconds, peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                   parquet_bytes=sum((output / part["file"]).stat().st_size for part in shards),
                   execution_json=result["execution_json"])
    with os.fdopen(create_exclusive_data_file(output / "ba6_performance.json"), "w") as handle:
        json.dump(timings, handle, indent=2)
    print(json.dumps(timings))


if __name__ == "__main__":
    main()
