"""T2 DEV grid worker. Loads only the DEV slice (CONFIRM refused by the loader) and writes raw cell rows.

Usage: t2_worker.py PANEL_NPZ OUT_DIR --shard K --nshards N [--workers W] [--limit-groups M]
Holm and shift-null verdicts are computed in the analysis step over all shards, not here.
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

_PANEL = None
_BENCH = None
_GROUPS = None
FIELDS = ["cell_id", "group", "fam", "params", "h", "L", "subset", "n_days", "excess_mean", "excess_se", "t",
          "p_norm", "p_shift", "strat_total", "bench_total", "capture_up", "capture_down", "max_dd",
          "bench_max_dd", "trades", "liq_events"]


def _init(panel_path):
    global _PANEL, _BENCH, _GROUPS
    _PANEL = C.load_panel(panel_path)
    _BENCH = C.daily(C.benchmark_bar(_PANEL), _PANEL["ts"])
    _GROUPS = G.groups()


def _run(i):
    rows = G.run_group(_PANEL, _GROUPS[i], _BENCH)
    out = []
    for r in rows:
        subset = "-".join(str(x) for x in r["subset"])
        rec = dict(cell_id=f"g{i}-L{r['L']}-s{subset}", group=i, fam=r["fam"],
                   params=json.dumps(r["params"], sort_keys=True), h=r["h"], L=r["L"], subset=subset)
        for k in ("n_days", "excess_mean", "excess_se", "t", "p_norm", "p_shift", "strat_total", "bench_total",
                  "capture_up", "capture_down", "max_dd", "bench_max_dd", "trades", "liq_events"):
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
    meta = dict(shard=a.shard, nshards=a.nshards, groups=len(idx), cells=cells, seconds=round(time.time() - t0, 1),
                workers=a.workers, dev_only=True, prereg_sha256=(HERE / "t2_prereg.sha256").read_text().strip())
    (out / f"t2_dev_shard{a.shard:03d}.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta), flush=True)


if __name__ == "__main__":
    main()
