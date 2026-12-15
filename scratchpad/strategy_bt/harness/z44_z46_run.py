"""Z12-style offline entry point. Only the isolated r46 cloud root admits full runs."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path

import numpy as np

from ba5_common import atomic, data, digest, encode
from rm0_contract import TrialLedger, TrialRecord, TrialState
from z44_z46_worker import GRID, K, group, references

PIN = "efcfa16228400c0ff3d7711709b53ed5525a21acba897e1f1c3c9e214619b85e"
JOB = "cache/z44_20261214/job_r46"
DENOMS = (4327751, 5205418)


def adjust(rows, phase):
    index = {(r["cell"], r["part"]): r for r in rows}
    full = sorted((r for r in rows if not r["part"]), key=lambda r: r["p"])
    high = 0.
    for rank, r in enumerate(full):
        high = min(1., max(high, r["p"]*(len(full)-rank)))
        r["holm"] = high
        r["cumulative"] = [min(1., r["p"]*n) for n in DENOMS]
        r["base"] = high <= .05 and r["positive"] and (phase == "early" or r["max_share"] <= .7)
    for r in full:
        c = r["cell"]
        if c[1] == 2:
            balanced = all(min(index[c, i]["excess"]) > 0 for i in (1, 2))
        else:
            peer = (c[0], 1-c[1], *c[2:])
            balanced = index[peer, 0]["base"]
        r["pass"] = r["base"] and balanced
    return {r["cell"]: r for r in full}


def fixture(seed):
    rng = np.random.default_rng(seed)
    n = 24*60
    p = np.exp(rng.normal(0, .003, (n, 4)).cumsum(0))
    v = rng.uniform(1, 5, p.shape)
    a = np.ones_like(p)
    b = np.stack([p, p*1.01, p*.99, p*1.001, v, v*rng.random(p.shape),
                  a*.0001*(np.arange(n)[:, None]%8 == 0), a, a], axis=2)
    return b, p[:, 0], np.repeat([2021, 2022], n//2)


def snapshot(inputs, phase, spec):
    blob = data(inputs/f"{phase}.npz").read_bytes()
    if digest(blob) != spec[phase]:
        raise ValueError("snapshot digest")
    from io import BytesIO
    with np.load(BytesIO(blob), allow_pickle=False) as f:
        return f["bars"], f["spot"], f["years"]


def evaluate(arrays, phase, cells, workers, ledger, output):
    bars, spot, years = arrays
    groups = defaultdict(list)
    for c in cells:
        groups[c[0], c[2], c[3]].append(c)
    keys = [(c, part) for c in cells for part in range(3 if c[1] == 2 else 1)]
    keys += [("benchmark", i) for i in range(3)]
    ids = {key: ledger.admit(digest(encode((PIN, phase, key)))).cell_id for key in keys}
    atomic(output/f"{phase}_admitted.json", encode(list(ids.values())))
    refs = references(bars, spot)
    tasks = ((bars, refs, years[::24], chunk) for chunk in groups.values())
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = [r for batch in pool.map(group, tasks) for r in batch]
    if len(rows) != len(keys)-3 or {(r["cell"], r["part"]) for r in rows} != set(keys[:-3]):
        raise ValueError("coverage")
    full = adjust(rows, phase)
    for key, cid in ids.items():
        ledger.update(TrialRecord(cid, TrialState.SCREENED))
    for r in rows:
        r["cell_id"] = ids[r["cell"], r["part"]]
    frozen = encode(dict(rows=rows, benchmarks=np.expm1(refs.sum(1)).tolist(),
                         ledger=ledger.summary(), phase=phase, prereg=PIN))
    atomic(output/f"{phase}_frozen.json", frozen)
    return full, digest(frozen)


def main():
    parser = argparse.ArgumentParser()
    for arg in ("inputs", "batch", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--workers", type=int, required=True)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--snapshot-smoke", action="store_true")
    a = parser.parse_args()
    if a.snapshot_smoke and not a.smoke:
        parser.error("--snapshot-smoke requires --smoke")
    root = data(JOB if a.smoke else "z12/r46")
    inputs = data(root/"inputs")
    output = data(root/("smoke" if a.smoke else "results"))
    if a.snapshot_smoke:
        output = data(root/"snapshot_smoke")
    if (a.inputs, a.batch, a.output) != (inputs, inputs/"batch.json", output):
        raise ValueError("unbound paths")
    if not a.smoke and (os.getenv("Z46_CLOUD_RUNTIME") != "1" or
                        os.getenv("Z12_JOB_ROOT") != str(root)):
        raise ValueError("cloud only")
    if not 1 <= a.workers <= (2 if a.smoke else 16):
        raise ValueError("workers")
    spec = json.loads(data(a.batch).read_bytes())
    pin = digest(Path(__file__).with_name("z46_prereg.md").read_bytes())
    if pin != PIN or spec["pin"] != PIN or len(set(GRID)) != len(GRID) or len(GRID) != K:
        raise ValueError("registration")
    output.mkdir(exist_ok=True)
    if not a.smoke:
        data(output/"started").touch(exist_ok=False)
    ledger = TrialLedger()
    cells = [c for c in GRID if c[3:] == (6, 24, 0., 4)] if a.smoke else GRID
    results, hashes = {}, {}
    for i, phase in enumerate(("train", "early")):
        arrays = fixture(i) if a.smoke and not a.snapshot_smoke else snapshot(inputs, phase, spec)
        # Fail fast: a failed TRAIN phase must not go on to score the later sample.
        results[phase], hashes[phase] = evaluate(arrays, phase, cells, a.workers, ledger, output)
        if a.snapshot_smoke:
            print(phase, len(arrays[0]), len(cells), "OK")
    both = [dict(cell=c, train=results["train"][c]["pass"], early=results["early"][c]["pass"],
                 joint=all(results[p][c]["pass"] for p in results)) for c in cells]
    manifest = dict(snapshot_smoke=a.snapshot_smoke, pin=PIN, k=len(cells), hashes=hashes, g_pass=0, smoke=a.smoke, denominators=DENOMS,
                    ledger=ledger.summary(), joint=sum(r["joint"] for r in both))
    atomic(output/"decisions.json", encode(both))
    atomic(output/"manifest.json", encode(manifest))
    if not a.snapshot_smoke:
        print(manifest)


if __name__ == "__main__":
    main()
