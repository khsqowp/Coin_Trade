#!/usr/bin/env python3
"""L1R3 funding-settlement window fade. Spec: L1R3_PREREG_funding_window.md (sha256 in .sha256 file).
Order: oracle gate on synthetic panels first. Real DEV data is read only after the gate passes.
Exit codes: 0 ok, 2 oracle gate failed (no real read), 3 ABORT (NaN, empty, missing > 2%), 1 other error."""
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
CELLS = [("C1", 15, None)]   # A2: single cell, all settlements with f != 0
RHO = 0.78          # DEV cross-symbol corr of 15m delayed returns (L1R3_neff_check)
C12, C24 = 0.0012, 0.0024
B, SEED = 2000, 20261223
MAX_MISS = 0.02
SIG1M = 30.5e-4 / np.sqrt(15)         # oracle per-minute sigma from DEV 15m delayed-return sigma 30.5 bp
FSD = 1e-4
DELTA = 0.0040                        # oracle planted gross drift, 40 bp

def settle_idx(m):
    return np.arange(0, m - 61, STEP)  # t0 with t0+1+60 < m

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
    h1 = cl < (HALF - S0) // MIN   # cl is a minute index, not ms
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
    common = rng.normal(0.0, SIG1M * np.sqrt(RHO), size=M)   # shared factor -> cross-symbol corr RHO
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
            if planted:
                res = evaluate(panels, M, C12, C24)
                for n in res:
                    nan_hits += int(not np.isfinite(res[n]["mean12"]))
                    rec[n] += int(res[n]["pass"])
            else:
                res = evaluate(panels, M, 0.0, 0.0)
                for n in res:
                    nan_hits += int(not np.isfinite(res[n]["mean12"]))
                    fp[n] += int(res[n]["pass"])
    rec_rate = {n: rec[n] / reps for n in rec}; fp_rate = {n: fp[n] / reps for n in fp}
    gate = all(rec_rate[n] >= 0.80 for n in rec_rate) and all(fp_rate[n] <= 0.10 for n in fp_rate) and nan_hits == 0
    return dict(reps=reps, recovery=rec_rate, null_false_pass=fp_rate, nan_hits=nan_hits, gate_pass=bool(gate))

def load_real(data, slice_days=None):
    import pandas as pd
    m = M if slice_days is None else slice_days * 1440
    t_end = S0 + m * MIN
    opens, fund = {}, {}
    bars = pd.read_parquet(os.path.join(data, "bars/1m/crypto_perp.parquet"), columns=["symbol", "bar_open_ms", "open"])
    gr = pd.read_parquet(os.path.join(data, "funding/funding_minute_grid.parquet"),
                         columns=["symbol", "minute_open_ms", "last_funding_rate"])
    check = dict(raw_bars_max_ms=int(bars.bar_open_ms.max()), raw_grid_max_ms=int(gr.minute_open_ms.max()),
                 dev_end_excl_ms=S1, slice_end_excl_ms=int(t_end))
    bars = bars[(bars.bar_open_ms >= S0) & (bars.bar_open_ms < t_end)]
    gr = gr[(gr.minute_open_ms >= S0) & (gr.minute_open_ms < t_end)]
    check.update(filt_bars_max_ms=int(bars.bar_open_ms.max()), filt_grid_max_ms=int(gr.minute_open_ms.max()))
    assert check["filt_bars_max_ms"] < S1 and check["filt_grid_max_ms"] < S1, "DEV cut failed"
    assert check["filt_bars_max_ms"] < t_end and check["filt_grid_max_ms"] < t_end, "slice cut failed"
    json.dump(check, open(os.path.join(os.environ.get("OUTDIR", "."), "input_check.json"), "w"), indent=1)
    for s in SYMS:
        a = np.full(m, np.nan)
        b = bars[bars.symbol == s].drop_duplicates("bar_open_ms", keep="first")
        a[((b.bar_open_ms.values - S0) // MIN).astype(int)] = b.open.values
        opens[s] = a
        fa = np.full(m, np.nan)
        g = gr[gr.symbol == s].drop_duplicates("minute_open_ms", keep="first")
        ix = ((g.minute_open_ms.values - S0) // MIN).astype(int) + 1   # rate known at t0 = row of minute t0-1
        ok = (ix >= 0) & (ix < m)
        fa[ix[ok]] = g.last_funding_rate.values[ok]
        fund[s] = fa
    return opens, fund, m

def bh_benchmark(opens, m):
    r = []
    for s in SYMS:
        fin = np.flatnonzero(np.isfinite(opens[s]))
        if len(fin) >= 2:
            r.append(np.log(opens[s][fin[-1]] / opens[s][fin[0]]))
    return float(np.mean(r)) if r else float("nan")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="./work")
    ap.add_argument("--tar", default=None)
    ap.add_argument("--out", default="./out")
    ap.add_argument("--mode", default="full", choices=["full", "smoke"])
    ap.add_argument("--slice-days", type=int, default=None)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    reps = int(os.environ.get("ORACLE_REPS", "200"))
    orc = oracle(reps)
    json.dump(orc, open(os.path.join(a.out, "oracle.json"), "w"), indent=1)
    print("ORACLE", json.dumps(orc))
    if not orc["gate_pass"]:
        print("ABORT oracle gate failed; no real data read"); return 2
    if a.tar:  # extracted only after the oracle gate passed
        import tarfile
        os.makedirs(os.path.join(a.data, "bars/1m"), exist_ok=True); os.makedirs(os.path.join(a.data, "funding"), exist_ok=True)
        with tarfile.open(a.tar) as tf:
            for mem in ["bars/1m/crypto_perp.parquet", "funding/funding_minute_grid.parquet"]:
                src = tf.extractfile(mem); open(os.path.join(a.data, mem), "wb").write(src.read())
    opens, fund, m = load_real(a.data, a.slice_days if a.mode == "smoke" else None)
    panels = {H: (opens, fund) for H in HS}
    res = evaluate(panels, m, C12, C24)
    bench = bh_benchmark(opens, m)
    rows = []
    for n, H, q in CELLS:
        r = res[n]
        vals = [r[k] for k in ("mean12", "mean24", "p_boot", "half1", "half2", "holm")]
        if r["n"] == 0 or not all(np.isfinite(v) for v in vals) or (r["n_elig"] and r["miss"] / r["n_elig"] > MAX_MISS):
            print("ABORT cell", n, r); return 3
        rows.append(dict(cell=n, H=H, q=q, **r))
    summary = dict(mode=a.mode, slice_days=a.slice_days, bh_benchmark_log=bench, cells=rows,
                   oracle_gate=orc["gate_pass"])
    json.dump(summary, open(os.path.join(a.out, "results.json"), "w"), indent=1)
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
