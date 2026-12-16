"""T2 DEV grid worker v2. Loads only the DEV slice (CONFIRM refused by the loader) and writes raw cell rows.

Usage: t2_worker.py PANEL_NPZ OUT_DIR --shard K --nshards N [--workers W] [--limit-groups M]
Holm over all shards and finalist checks (block bootstrap, timing shift) run in the analysis step.
"""
import argparse
import csv
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import t2_core as C  # noqa: E402
import t2_grid as G  # noqa: E402

_SEGS = None
_GROUPS = None
FIELDS = ["cell_id", "group", "fam", "params", "h", "L", "subset", "n_days", "excess_mean", "excess_se", "t",
          "p_norm", "strat_total", "bench_total", "capture_up", "capture_down", "max_dd", "bench_max_dd",
          "trades", "liq_events"]
NUMERIC = ("n_days", "excess_mean", "excess_se", "t", "p_norm", "strat_total", "bench_total", "capture_up",
           "capture_down", "max_dd", "bench_max_dd", "trades", "liq_events")


def build_segments(panel_path):
    """Continuous fully-observed runs; complete UTC days only; benchmark computed inside each run."""
    p = C.load_panel(panel_path)
    segs = []
    for a, b in C.segment_list(p):
        sp = C.validate_segment(C.slice_panel(p, a, b))
        offs = C.day_offsets(a, b)
        if not offs:
            continue
        segs.append(dict(panel=sp, offsets=offs, bench=C.daily_days(C.benchmark_bar(sp), offs)))
    if not segs:
        raise ValueError("no complete days inside observed segments")
    return segs


def _init(panel_path):
    global _SEGS, _GROUPS
    _SEGS = build_segments(panel_path)
    _GROUPS = G.groups()


def _run(i):
    out = []
    for r in G.run_group(_SEGS, _GROUPS[i]):
        subset = "-".join(str(x) for x in r["subset"])
        rec = dict(cell_id=f"g{i}-L{r['L']}-s{subset}", group=i, fam=r["fam"],
                   params=json.dumps(r["params"], sort_keys=True), h=r["h"], L=r["L"], subset=subset)
        for k in NUMERIC:
            rec[k] = r[k]
        out.append(rec)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("panel")
    ap.add_argument("out")
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--nshards", type=int, required=True)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--limit-groups", type=int, default=0)
    a = ap.parse_args(argv)
    if not (0 <= a.shard < a.nshards):
        raise ValueError("shard")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    _init(a.panel)  # populates globals in the parent too, so fork children inherit them
    n_days = sum(len(sg["offsets"]) for sg in _SEGS)
    print(json.dumps(dict(segments=len(_SEGS), complete_days=n_days)), flush=True)
    idx = [i for i in range(len(_GROUPS)) if i % a.nshards == a.shard]
    if a.limit_groups:
        idx = idx[: a.limit_groups]
    t0 = time.time()
    path = out / f"t2_dev_shard{a.shard:03d}.csv"
    cells = 0
    with open(path, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=FIELDS)
        wr.writeheader()
        with Pool(a.workers, initializer=_init, initargs=(a.panel,)) as pool:
            for rows in pool.imap_unordered(_run, idx, chunksize=4):
                for rec in rows:
                    wr.writerow(rec)
                    cells += 1
    meta = dict(segments=len(_SEGS), complete_days=sum(len(sg["offsets"]) for sg in _SEGS), shard=a.shard, nshards=a.nshards, groups=len(idx), cells=cells, seconds=round(time.time() - t0, 1),
                workers=a.workers, dev_only=True, prereg_sha256=(HERE / "t2_prereg.sha256").read_text().strip())
    (out / f"t2_dev_shard{a.shard:03d}.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta), flush=True)


if __name__ == "__main__":
    main()
