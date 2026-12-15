"""Recover the existing r18 rule selections from receipt-pinned TRAIN results."""
from io import BytesIO
from itertools import groupby
import json

from pyarrow import parquet

from ba5_common import MAX_PART, SCOPE, digest, encode
from z12_standalone_run import read
from z25_common import window
from z31_analysis import evaluate_funnel
from z31_design import ARMS, GROUP_SIZE, SPLITS
from z31_worker import Grid

MIB = 1024**2


def compact(score):
    benchmarks = score["benchmarks"]
    if set(benchmarks) != {"BTC", "BTC_CASH_50_50", "ALT_EW"}:
        raise ValueError("r18 benchmark set differs")
    for ref in benchmarks.values():
        window(ref["dates"])
    return dict(excess_vs_benchmark=score["excess_vs_benchmark"],
                benchmarks={name: {k: row.get(k) for k in ("excess_sharpe", "excess_cagr")}
                            for name, row in benchmarks.items()},
                metrics={"mdd": score["metrics"]["mdd"]},
                wf_defense=score["wf_defense"], hac_intersection_p=score.get("hac_intersection_p"))


def rows(folder, manifest, grid):
    ids = manifest["declared_cell_ids"]
    for g in range(grid.groups):
        name = f"z8_coin_{g:08d}.parquet"
        saved = manifest["parts"][name]
        blob = read(folder / name, MAX_PART)
        if (digest(blob) != saved["sha256"] or len(blob) != saved["bytes"]
                or saved["failed_ids"] or saved["cells"] != GROUP_SIZE):
            raise ValueError("r18 receipt does not verify")
        table = parquet.ParquetFile(BytesIO(blob))
        if table.schema_arrow.metadata.get(b"z8_batch") != saved["batch"].encode():
            raise ValueError("r18 part binding differs")
        offset = g * GROUP_SIZE
        result = table.read(columns=["ordinal", "cell_id", "cell", "scope", "status", "evidence"],
                            use_threads=False).to_pylist()
        if (len(result) != GROUP_SIZE or [row["cell_id"] for row in result] !=
                ids[offset:offset + GROUP_SIZE] or saved["cell_ids"] != ids[offset:offset + GROUP_SIZE]):
            raise ValueError("r18 cell identities differ")
        for ordinal, row in enumerate(result, offset):
            if (row["ordinal"] != ordinal or row["scope"] != SCOPE or row["status"] != "ok"
                    or row["cell"].encode() != encode(grid.cell(ordinal))):
                raise ValueError("r18 cell declaration differs")
            yield ordinal, row["cell_id"], compact(json.loads(row["evidence"]))


def recover(folder, points):
    raw = read(folder / "manifest.json", 128 * MIB)
    manifest = json.loads(raw)
    grid = Grid(points)
    if (manifest["state"] != "complete" or manifest["scope"] != SCOPE or manifest["g_pass"] != 0
            or manifest["failed_cells"] or manifest["evaluated_cells"] != grid.total
            or manifest["ledger"]["cells_counted_in_denominator"] != grid.total
            or len(manifest["declared_cell_ids"]) != grid.total or len(manifest["parts"]) != grid.groups):
        raise ValueError("r18 complete TRAIN manifest required")
    splits = {item["split_id"]: [] for item in SPLITS}
    arms = ("sel_base", "sel_cost2x", "eval_base", "eval_cost2x", "eval_delay", "eval_sym0", "eval_sym1")
    for index, group in groupby(rows(folder, manifest, grid), key=lambda row: row[0] // len(ARMS)):
        _, is_anchor, core, layers = grid.plan.points[index]
        values = list(group)
        group_name = grid.cell(values[0][0])["group"]
        for sid, out in splits.items():
            measures = values[7 * sid:7 * (sid + 1)]
            out.append(dict(setting=index, group=group_name, is_anchor=bool(is_anchor),
                            coord=(core, layers), eval_base_id=measures[2][1],
                            **{arm: item[2] for arm, item in zip(arms, measures, strict=True)}))
    return evaluate_funnel(splits), digest(raw)


if __name__ == "__main__":
    from ba5_common import atomic
    from z36_paths import root

    folder = root().parent / "z31_20261214"
    points = json.loads(read(folder / "job_r18/batch.json", 16 * MIB))["points"]
    funnel, sha = recover(folder / "aws_r18/results", points)
    atomic(root() / "r18_train_recovery.json", encode(dict(funnel=funnel, manifest_sha256=sha)))
    print(dict(wf_keep=funnel["wf_keep_count"], manifest_sha256=sha), flush=True)
