#!/usr/bin/env python3
"""L1R3 funding-settlement window fade, v2 (job l1r3_fw2). Spec: L1R3_PREREG_funding_window.md (A1, A2, A3).
Order: unit tests (alignment, loader cut) -> oracle gate on synthetic panels -> real DEV read only after both pass.
Exit: 0 ok, 2 oracle gate fail, 3 ABORT (hash, NaN, empty, missing>2%, DEV cut, alignment), 1 other error."""
import os, sys, json, csv, argparse, datetime as dt
import numpy as np

UTC = dt.timezone.utc
def ms(y, m, d):
    return int(dt.datetime(y, m, d, tzinfo=UTC).timestamp()) * 1000
S0, S1, HALF = ms(2026, 10, 28), ms(2026, 12, 1), ms(2026, 11, 15)   # DEV = [S0, S1)
MIN = 60000
M = (S1 - S0) // MIN                 # 48960 minutes
STEP = 480                            # 8h in minutes (00/08/16 UTC)
SYMS = ["BNB", "BTC", "DOGE", "ETH", "SOL", "XRP"]
HS = [15]
CELLS = [("C1", 15, None)]            # A2: all settlements with f != 0
C12, C24 = 0.0012, 0.0024
B, SEED = 2000, 20261223
MAX_MISS = 0.02
RHO = 0.78
SIG1M = 30.5e-4 / np.sqrt(15)
FSD = 1e-4
DELTA = 0.0040

def settle_idx(m):
    return np.arange(0, m - 61, STEP)

def build_events(opens, fund, H, m):
    T = settle_idx(m)
    sy, t0, f, e, x = [], [], [], [], []
    for k, s in enumerate(SYMS):
        sy.append(np.full(len(T), k)); t0.append(T); f.append(fund[s][T])
        e.append(opens[s][T + 1]); x.append(opens[s][T + 1 + H])
    return [np.concatenate(a) for a in (sy, t0, f, e, x)]

def holm(ps):
    ps = np.asarray(ps, float); m = len(ps); order = np.argsort(ps); adj = np.empty(m); run = 0.0
    for r, i in enumerate(order):
        run = max(run, (m - r) * ps[i]); adj[i] = min(1.0, run)
    return adj

def cell_stats(opens, fund, H, q, m, c12, c24):
    _, t0, f, e, x = build_events(opens, fund, H, m)
    fin = np.isfinite(f)
    cut = 0.0 if q is None else float(np.quantile(np.abs(f[fin]), q))
    elig = fin & (f != 0) & (np.abs(f) >= cut)
    good = np.isfinite(e) & np.isfinite(x) & (e > 0) & (x > 0)
    n_elig = int(elig.sum()); miss = int((elig & ~good).sum())
    use = elig & good
    side = -np.sign(f[use])
    gross = side * np.log(x[use] / e[use])
    cl = t0[use]
    g12, g24 = gross - c12, gross - c24
    n = len(gross)
    out = dict(cut=cut, n_elig=n_elig, miss=miss, n=n, K=0, mean12=float("nan"), mean24=float("nan"),
               p_boot=float("nan"), half1=float("nan"), half2=float("nan"))
    if n == 0:
        return out, cl, g12, g24
    uniq, inv = np.unique(cl, return_inverse=True); K = len(uniq)
    S = np.bincount(inv, weights=g12, minlength=K); cnt = np.bincount(inv, minlength=K).astype(float)
    rng = np.random.default_rng(SEED)
    idx = rng.integers(0, K, size=(B, K))
    bm = S[idx].sum(axis=1) / cnt[idx].sum(axis=1)
    h1 = cl < (HALF - S0) // MIN   # cl is a minute index
    out.update(K=K, mean12=float(g12.mean()), mean24=float(g24.mean()), p_boot=float(np.mean(bm <= 0)),
               half1=float(g12[h1].mean()) if h1.any() else float("nan"),
               half2=float(g12[~h1].mean()) if (~h1).any() else float("nan"))
    return out, cl, g12, g24

def evaluate(panels, m, c12, c24):
    res = {}
    for name, H, q in CELLS:
        opens, fund = panels[H]
        res[name] = cell_stats(opens, fund, H, q, m, c12, c24)[0]
    ps = [res[n]["p_boot"] if np.isfinite(res[n]["p_boot"]) else 1.0 for n, _, _ in CELLS]
    adj = holm(ps)
    for (n, _, _), a in zip(CELLS, adj):
        r = res[n]; r["holm"] = float(a)
        r["pass"] = bool(a <= 0.05 and r["mean12"] > 0 and r["mean24"] > 0 and r["n"] >= 50 and r["K"] >= 20
                         and r["half1"] > 0 and r["half2"] > 0)
    return res

def synth_panel(rng, planted, H):
    T = settle_idx(M)
    opens, fund = {}, {}
    common = rng.normal(0.0, SIG1M * np.sqrt(RHO), size=M)
    for s in SYMS:
        inc = common + rng.normal(0.0, SIG1M * np.sqrt(1 - RHO), size=M)
        fa = np.full(M, np.nan); f = rng.normal(0.0, FSD, size=len(T)); fa[T] = f
        if planted:
            side = -np.sign(f)
            for t, sd in zip(T, side):
                if sd != 0:
                    inc[t + 2: t + 2 + H] += sd * DELTA / H
        opens[s] = np.exp(np.cumsum(inc)); fund[s] = fa
    return opens, fund

def oracle(reps):
    rec = {n: 0 for n, _, _ in CELLS}; fp = {n: 0 for n, _, _ in CELLS}
    nan_hits = 0
    for r in range(reps):
        for planted in (True, False):
            panels = {}
            for H in HS:
                rng = np.random.default_rng([SEED, r, int(planted), H])
                panels[H] = synth_panel(rng, planted, H)
            res = evaluate(panels, M, C12, C24) if planted else evaluate(panels, M, 0.0, 0.0)
            for n in res:
                nan_hits += int(not np.isfinite(res[n]["mean12"]))
                if planted:
                    rec[n] += int(res[n]["pass"])
                else:
                    fp[n] += int(res[n]["pass"])
    rec_rate = {n: rec[n] / reps for n in rec}; fp_rate = {n: fp[n] / reps for n in fp}
    gate = all(rec_rate[n] >= 0.80 for n in rec_rate) and all(fp_rate[n] <= 0.10 for n in fp_rate) and nan_hits == 0
    return dict(reps=reps, recovery=rec_rate, null_false_pass=fp_rate, nan_hits=nan_hits, gate_pass=bool(gate))

# ---- A3 item 4: funding alignment -------------------------------------------------
def grid_to_arrays(g, sym, m):
    """g: pandas frame of the funding minute grid. Row keyed by minute_open m_o holds the rate known at its close
    (= minute m_o + 1). Settlement t0 uses the row for minute t0-1, so fa[t0] = row(t0-1).last_funding_rate and
    nf[t0] = row(t0-1).last_next_funding_ts_ms (the settlement that rate applies to)."""
    d = g[g.symbol == sym].drop_duplicates("minute_open_ms", keep="first")
    ix = ((d.minute_open_ms.values - S0) // MIN).astype(np.int64) + 1
    ok = (ix >= 0) & (ix < m)
    fa = np.full(m, np.nan); nf = np.full(m, np.nan)
    fa[ix[ok]] = d.last_funding_rate.values[ok]
    nf[ix[ok]] = (d.last_next_funding_ts_ms.values[ok] - S0) / MIN   # minute index of the settlement it applies to
    return fa, nf

def unit_tests():
    import pandas as pd
    A, B_, C = 0.00020, 0.00037, 0.00051          # previous rate, planted rate for settlement t0=480, decoy at t0 row
    t0 = 480; m = 1000
    minutes = np.arange(m)
    rate = np.where(minutes <= t0 - 2, A, B_)     # row t0-1 is the first row carrying B_
    rate = np.where(minutes == t0, C, rate)       # decoy: the settlement minute row carries another value
    nxt = np.where(minutes <= t0 - 2, t0 - 480, t0)
    nxt = np.where(minutes == t0, t0 + 480, nxt)  # decoy row shows the following settlement
    g = pd.DataFrame(dict(symbol="TST", minute_open_ms=S0 + minutes * MIN, last_funding_rate=rate,
                          last_next_funding_ts_ms=S0 + nxt * MIN))
    fa, nf = grid_to_arrays(g, "TST", m)
    assert fa[t0] == B_, ("settlement t0 must use row t0-1", fa[t0])
    assert fa[t0] != A and fa[t0] != C, "previous or decoy rate used"
    assert nf[t0] == t0, ("next-settlement pointer must equal t0", nf[t0])
    return "unit_tests OK"

def check_cut_metadata(pf, col, t_end):
    """raw max from row-group statistics only (no row decode)."""
    md = pf.metadata
    ci = [i for i in range(md.num_columns) if md.schema.column(i).name == col][0]
    mx = []
    for r in range(md.num_row_groups):
        st = md.row_group(r).column(ci).statistics
        if st is None or not st.has_min_max:
            raise RuntimeError("no statistics for " + col)
        mx.append(int(st.max))
    return max(mx)

def load_real(tar_path, m):
    import pyarrow.parquet as pq, tarfile, pandas as pd
    t_end = S0 + m * MIN
    check = dict(dev_start_ms=S0, dev_end_excl_ms=S1, slice_end_excl_ms=int(t_end))
    with tarfile.open(tar_path) as tf:
        fb = tf.extractfile("bars/1m/crypto_perp.parquet"); fg = tf.extractfile("funding/funding_minute_grid.parquet")
        check["raw_bars_max_ms"] = check_cut_metadata(pq.ParquetFile(fb), "bar_open_ms", t_end)   # metadata only
        check["raw_grid_max_ms"] = check_cut_metadata(pq.ParquetFile(fg), "minute_open_ms", t_end)
        # DEV cut pushed into the read: row predicate on the file, columns limited to what is used.
        bars = pq.read_table(fb, columns=["symbol", "bar_open_ms", "open"],
                             filters=[("bar_open_ms", ">=", S0), ("bar_open_ms", "<", t_end)]).to_pandas()
        gr = pq.read_table(fg, columns=["symbol", "minute_open_ms", "last_funding_rate", "last_next_funding_ts_ms"],
                           filters=[("minute_open_ms", ">=", S0), ("minute_open_ms", "<", t_end)]).to_pandas()
    check["filt_bars_max_ms"] = int(bars.bar_open_ms.max()); check["filt_grid_max_ms"] = int(gr.minute_open_ms.max())
    assert check["filt_bars_max_ms"] < t_end and check["filt_grid_max_ms"] < t_end, "DEV cut failed"
    opens, fund, nxt = {}, {}, {}
    for s in SYMS:
        a = np.full(m, np.nan)
        b = bars[bars.symbol == s].drop_duplicates("bar_open_ms", keep="first")
        a[((b.bar_open_ms.values - S0) // MIN).astype(int)] = b.open.values
        opens[s] = a
        fund[s], nxt[s] = grid_to_arrays(gr, s, m)
    T = settle_idx(m)
    mis = 0; checked = 0
    for s in SYMS:
        ok = np.isfinite(fund[s][T])
        checked += int(ok.sum()); mis += int((nxt[s][T][ok] != T[ok]).sum())
    check.update(align_checked=checked, align_mismatch=mis)
    return opens, fund, check

def bh_benchmark(opens):
    r = []
    for s in SYMS:
        fin = np.flatnonzero(np.isfinite(opens[s]))
        if len(fin) >= 2:
            r.append(np.log(opens[s][fin[-1]] / opens[s][fin[0]]))
    return float(np.mean(r)) if r else float("nan")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tar", required=True)
    ap.add_argument("--out", default="./out")
    ap.add_argument("--mode", default="full", choices=["full", "smoke", "selftest"])
    ap.add_argument("--slice-days", type=int, default=None)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    print(unit_tests())
    reps = int(os.environ.get("ORACLE_REPS", "200"))
    orc = oracle(reps)
    json.dump(orc, open(os.path.join(a.out, "oracle.json"), "w"), indent=1)
    print("ORACLE", json.dumps(orc))
    if not orc["gate_pass"]:
        print("ABORT oracle gate failed; no real data read"); return 2
    if a.mode == "selftest":
        print("SELFTEST done; no real read"); return 0
    m = M if (a.mode == "full" or a.slice_days is None) else a.slice_days * 1440
    opens, fund, check = load_real(a.tar, m)
    json.dump(check, open(os.path.join(a.out, "input_check.json"), "w"), indent=1)
    if check["align_mismatch"] != 0 or check["align_checked"] == 0:
        print("ABORT alignment", check); return 3
    res = evaluate({H: (opens, fund) for H in HS}, m, C12, C24)
    bench = bh_benchmark(opens)
    rows = []
    for n, H, q in CELLS:
        r = res[n]
        vals = [r[k] for k in ("mean12", "mean24", "p_boot", "half1", "half2", "holm")]
        if r["n"] == 0 or not all(np.isfinite(v) for v in vals) or (r["n_elig"] and r["miss"] / r["n_elig"] > MAX_MISS):
            print("ABORT cell", n, r); return 3
        rows.append(dict(cell=n, H=H, q=q if q is not None else "none(f!=0)", **r))
    json.dump(dict(mode=a.mode, slice_days=a.slice_days, bh_benchmark_log=bench, cells=rows,
                   oracle_gate=orc["gate_pass"]), open(os.path.join(a.out, "results.json"), "w"), indent=1)
    with open(os.path.join(a.out, "cells.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    for r in rows:
        print(r["cell"], "n=%d K=%d mean12=%.5f mean24=%.5f p=%.4f holm=%.4f h1=%.5f h2=%.5f miss=%d pass=%s"
              % (r["n"], r["K"], r["mean12"], r["mean24"], r["p_boot"], r["holm"], r["half1"], r["half2"], r["miss"], r["pass"]))
    print("BENCH_log", bench)
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as ex:
        print("ABORT exception:", repr(ex)); sys.exit(1)
