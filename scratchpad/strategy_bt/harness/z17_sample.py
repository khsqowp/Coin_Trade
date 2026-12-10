"""Measure up to 280 actual declared r5 cells against the pinned TRAIN inputs."""
from collections import defaultdict
import json

from ba5_common import atomic, data, encode
from z15_checkpoint import stage
from z17_audit import root, source
from z17_design import RATES, make_spec
from z17_run import declaration, execute


def selected(batch):
    chosen = {}
    for _, grid in declaration(batch):
        by_kind = defaultdict(list)
        for i in range(0, grid.total, 7):
            cell = grid.cell(i)
            kind = ("us" if grid.market == "us" else "expansion"
                    if "combination" in cell else "precision")
            by_kind[kind].append(i // 7)
        positions = []
        for group in by_kind.values():
            count = min(len(group), 40 // max(1, len(batch["grids"])) // len(by_kind))
            positions.extend(group[(2*i+1)*len(group)//(2*count)] for i in range(count))
        points = []
        for index in sorted(positions):
            family, n, t, top = grid.plan.points[index]
            points.append((n, t, top, grid.plan.families[family]))
        chosen[grid.market] = points
    return make_spec(chosen)


def main():
    batch = json.loads(data(root() / "z17_spec_r5.json").read_bytes())
    sample = selected(batch)
    path = data(root() / "z17_sample_batch.json")
    atomic(path, encode(sample))
    manifest = execute(source("r3")[1], path, root() / "sample", 2)
    if manifest["failed_cells"]:
    output = data(root() / "sample")
    upload = data(root() / "sample_upload")
    stage(output, upload)
    for name in manifest["parts"]:
        if not (upload / name).samefile(output / name):
            raise ValueError("checkpoint did not stage the closed r5 part")
    resumed = execute(source("r3")[1], path, output, 2)
    if resumed["parts"] != manifest["parts"] or resumed["ledger"] != manifest["ledger"]:
        raise ValueError("r5 resume changed the verified sample")
        raise RuntimeError("r5 sample has failed cells")
    output = data(root() / "sample")
    upload = data(root() / "sample_upload")
    stage(output, upload)
    for name in manifest["parts"]:
        if not (upload / name).samefile(output / name):
            raise ValueError("checkpoint did not stage the closed r5 part")
    resumed = execute(source("r3")[1], path, output, 2)
    if resumed["parts"] != manifest["parts"] or resumed["ledger"] != manifest["ledger"]:
        raise ValueError("r5 resume changed the verified sample")
    measured = defaultdict(lambda: [0, 0.])
    for part, receipt in manifest["parts"].items():
        for kind, stats in receipt["timing"].items():
            name = "us" if part.startswith("z8_us") else kind
            measured[name][0] += stats["cells"]
            measured[name][1] += stats["cpu_seconds"]
    rates = {kind: cpu / n for kind, (n, cpu) in measured.items()}
    counts = defaultdict(int)
    for entry, grid in declaration(batch):
        for f, *_ in grid.plan.points:
            kind = ("us" if grid.market == "us" else
                    "expansion" if len(grid.plan.families[f]) == 7 else "precision")
            counts[kind] += 7
    # Match historical one-host effective throughput and adjust for the
    # measured ratio of r5 work to the frozen reference workloads.
    effective = sum(count * rates[kind] / RATES[kind] for kind, count in counts.items())
    stats = dict(cells=dict(counts), sample_cells=manifest["evaluated_cells"],
                 failed_cells=manifest["failed_cells"], measured_cpu=measured,
                 checkpoint_parts=len(manifest["parts"]), resumed_exact=True,
                 rates=rates, lower_hours=effective / 81400, upper_hours=effective / 75000,
                 weighted_cpu_seconds=sum(count * rates[kind] for kind, count in counts.items()))
    atomic(data(root() / "z17_sample.json"), encode(stats))
    print(stats, flush=True)


if __name__ == "__main__":
    main()
