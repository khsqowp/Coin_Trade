"""T2 DEV analysis (prereg v3 s.6-7). Rules fixed in t2_dev_analysis_interpretation.txt (I1-I10).
Usage: t2_analyze.py SHARD_DIR PANEL_NPZ OUT_DIR
"""
import glob, json, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import t2_core as C  # noqa: E402
import t2_grid as G  # noqa: E402
import t2_worker as W  # noqa: E402

NUM = ["n_days", "excess_mean", "excess_se", "t", "p_norm", "strat_total", "bench_total", "capture_up",
       "capture_down", "max_dd", "bench_max_dd", "trades", "liq_events", "L", "h", "group"]


def integrity(shard_dir):
    files = sorted(glob.glob(f"{shard_dir}/t2_dev_shard*.csv"))
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    out = dict(files=len(files), rows=len(df), unique_cell_ids=int(df.cell_id.nunique()),
               groups=int(df.group.nunique()), expected_cells=G.cell_count(), expected_groups=len(G.groups()))
    out["nan_cells_per_column"] = {c: int(df[c].isna().sum()) for c in df.columns if df[c].isna().any()}
    out["inf_values"] = int(np.isinf(df[NUM].to_numpy(float)).sum())
    out["cells_by_family"] = df.fam.value_counts().to_dict()
    out["cells_by_L"] = {str(k): int(v) for k, v in df.L.value_counts().sort_index().items()}
    out["groups_by_family"] = df.drop_duplicates("group").fam.value_counts().to_dict()
    ok = (out["rows"] == 399200 and out["unique_cell_ids"] == 399200 and out["groups"] == 4880
          and out["expected_cells"] == 399200 and not out["nan_cells_per_column"] and out["inf_values"] == 0)
    out["integrity_ok"] = bool(ok)
    return df, out


def main(shard_dir, panel, out_dir):
    t0 = time.time()
    df, rep = integrity(shard_dir)
    print(json.dumps(rep, indent=1, default=str), flush=True)
    if not rep["integrity_ok"]:
        raise SystemExit("I1 integrity FAILED; stop")
    p = df.p_norm.to_numpy(float)
    df["holm_p"] = C.holm(p)
    f_holm = df.holm_p <= 0.05
    f_cu = df.capture_up >= 1.0
    f_tr = df.trades >= 30
    f_dd = df.max_dd <= 0.40
    f_ex = df.excess_mean > 0
    passed = f_holm & f_cu & f_tr & f_dd & f_ex
    df["cell_pass"] = passed
    rep["holm_le_0.05"] = int(f_holm.sum())
    rep["filter_counts_each"] = dict(holm=int(f_holm.sum()), capture_up=int(f_cu.sum()), trades=int(f_tr.sum()),
                                     max_dd=int(f_dd.sum()), excess_pos=int(f_ex.sum()))
    rep["cell_stage_pass"] = int(passed.sum())
    rep["cell_stage_pass_by_family"] = df[passed].fam.value_counts().to_dict()
    rep["cell_stage_pass_beats_bench_total"] = int((passed & (df.strat_total > df.bench_total)).sum())
    rep["all_cells_beats_bench_total"] = int((df.strat_total > df.bench_total).sum())
    rep["liq_events_dist"] = dict(cells_with_liq=int((df.liq_events > 0).sum()),
                                  max=int(df.liq_events.max()), p99=float(df.liq_events.quantile(0.99)))
    rep["trades_dist_all"] = {k: float(v) for k, v in df.trades.describe().items()}
    fin = df[passed].sort_values(["t", "cell_id"], ascending=[False, True]).head(10)
    segs = W.build_segments(panel)
    rep["segments"] = len(segs)
    rep["complete_days"] = int(sum(len(s["offsets"]) for s in segs))
    groups = G.groups()
    rows = []
    for _, r in fin.iterrows():
        g = groups[int(r.group)]
        subset = tuple(int(x) for x in str(r.subset).split("-"))
        L = float(r.L)
        rec = dict(cell_id=r.cell_id, fam=r.fam, params=r.params, h=int(r.h), L=L, subset=str(r.subset),
                   t=float(r.t), holm_p=float(r.holm_p), p_norm=float(r.p_norm), excess_mean=float(r.excess_mean),
                   strat_total=float(r.strat_total), bench_total=float(r.bench_total),
                   capture_up=float(r.capture_up), capture_down=float(r.capture_down), max_dd=float(r.max_dd),
                   trades=int(r.trades), liq_events=int(r.liq_events))
        try:
            chk = G.finalist_checks(segs, g, L, subset)
            rec.update(boot_p=chk["boot_p"], timing_p=chk["timing_p"], guard="ok")
        except ValueError as e:
            rec.update(boot_p=None, timing_p=None, guard=f"FAIL: {e}")
        rec["beats_bench_total"] = bool(r.strat_total > r.bench_total)
        rec["dev_pass"] = bool(rec.get("boot_p") is not None and rec["boot_p"] <= 0.05
                               and rec.get("timing_p") is not None and rec["timing_p"] <= 0.05)
        rows.append(rec)
        print(json.dumps(rec, default=str), flush=True)
    rep["finalists"] = rows
    rep["finalist_dev_pass"] = int(sum(r["dev_pass"] for r in rows))
    rep["finalist_beats_bench_total"] = int(sum(r["beats_bench_total"] for r in rows))
    rep["seconds"] = round(time.time() - t0, 1)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    df.drop(columns=[]).to_csv(out / "t2_dev_cells_with_holm.csv", index=False)
    (out / "t2_dev_analysis.json").write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({k: v for k, v in rep.items() if k != "finalists"}, indent=1, default=str), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:4])
