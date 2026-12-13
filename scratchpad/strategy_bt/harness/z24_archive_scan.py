"""Read the full reconciled TRAIN checkpoint archive sequentially."""
from io import BytesIO
from pathlib import PurePosixPath
import json
import tarfile

import pyarrow.parquet as pq

from ba5_common import MAX_PART, data, digest
from z12_standalone_run import read
from z21_design import ARMS, state
from z24_sources import margins


def records(run, folder):
    path = data(folder / f"aws_{run}")
    manifest = json.loads(read(path / "results/manifest.json", 256 * 1024**2))
    if manifest["g_pass"] != 0 or manifest["scope"] != "TRAIN_ONLY_NOT_G":
        raise ValueError(f"{run} has invalid TRAIN scope")
    seen, groups = set(), {}
    receipts, ids = manifest["parts"], manifest["declared_cell_ids"]
    if manifest["state"] != "complete" or len(ids) != manifest["evaluated_cells"]:
        raise ValueError(f"{run} is not a completed prior batch")
    with data(path / "results.tar").open("rb") as stream:
        with tarfile.open(fileobj=stream, mode="r|", bufsize=2**20) as bundle:
            for member in bundle:
                name = PurePosixPath(member.name).name
                if name not in receipts:
                    continue
                if (not member.isfile() or member.name != f"results/{name}"
                        or name in seen or not 0 < member.size <= MAX_PART):
                    raise ValueError(f"{run} invalid archive member {name}")
                saved = receipts[name]
                blob = bundle.extractfile(member).read()
                if len(blob) != saved["bytes"] or digest(blob) != saved["sha256"]:
                    raise ValueError(f"{run} part digest differs: {name}")
                table = pq.ParquetFile(BytesIO(blob)).read(
                    columns=["ordinal", "cell_id", "cell", "status", "evidence", "scope"], use_threads=False)
                rows = table.to_pylist()
                if ([r["cell_id"] for r in rows] != saved["cell_ids"]
                        or [r["cell_id"] for r in rows if r["status"] == "failed"] != saved["failed_ids"]
                        or len(rows) != saved["cells"]):
                    raise ValueError(f"{run} part receipt differs: {name}")
                for row in rows:
                    if (row["scope"] != manifest["scope"] or ids[row["ordinal"]] != row["cell_id"]
                            or row["status"] not in ("ok", "failed")):
                        raise ValueError(f"{run} checkpoint row differs")
                    cell = json.loads(row["cell"])
                    arm = ARMS.index((cell["sample"], cell["cost"], cell["delay"]))
                    if run == "r9":
                        point = (cell["lookback"], round(cell["threshold"] * 160), cell["top_k"],
                                 tuple(cell["combination"]))
                    else:
                        family, w, tick, smooth, steps = cell["overlay"]
                        source = cell.get("overlay_source", "breadth" if run == "r8" else "btc")
                        point = source, cell["base"], (family, w, tick if run == "r10" else tick*2, smooth, steps)
                    arms = groups.setdefault(point, {})
                    if arm in arms:
                        raise ValueError(f"{run} repeated economic scenario")
                    score = None
                    if row["status"] == "ok":
                        evidence = json.loads(row["evidence"])
                        if any(not start <= end <= "2023-11-06"
                               for start, end in (r["dates"] for r in evidence["benchmarks"].values())):
                            raise ValueError(f"{run} non-TRAIN evidence")
                        score = {"excess_vs_benchmark": evidence["excess_vs_benchmark"]}
                        if arm == 0:
                            score["year_metrics"] = {"BTC": evidence["year_metrics"]["BTC"]}
                    arms[arm] = score
                seen.add(name)
    if seen != set(receipts) or sum(map(len, groups.values())) != len(ids):
        raise ValueError(f"{run} archive coverage differs")
    for point, by_arm in groups.items():
        arms = [by_arm.get(i) for i in range(len(ARMS))]
        if run != "r9" and point[1] == 5:
            arms[5:] = [arms[0], arms[0]]
        reason = "CONTROL" if run != "r9" and point[2][0] == "unit" else state(arms)
        yield point, reason, margins(arms) if reason == "KEEP" else []
