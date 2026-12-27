"""M6 runner. Spec: docs/research/M6_PREREG_ml_xs.md (frozen). TRAIN only.
usage: run.py PANEL OUT [--null-reps 200] [--workers N] [--prefix CUT_PANEL] [--smoke]
Order: gates (synthetic oracle, embargo, prefix) -> primary -> nulls (checkpointed) -> secondaries -> final models -> results.json
Exit: 0 done, 4 gate failed (NOT_EVALUABLE), 5 prefix panel missing (NOT_EVALUABLE).
"""
import argparse, json, os, resource, time, warnings
from multiprocessing import get_context
import numpy as np
import lightgbm as lgb
from scipy.stats import rankdata

DAY, HR, STEP = 86400, 3600, 14400
def ep(s): return int(np.datetime64(s, "s").astype(np.int64))
TRAIN_START, TEST_START, SPLIT, DATA_END = ep("2020-01-31"), ep("2021-01-01"), ep("2022-06-01"), ep("2023-11-01")
REFITS = [TEST_START + k * 60 * DAY for k in range(100) if TEST_START + k * 60 * DAY < DATA_END]
TAKER = "fd_v42_tbshare28"
def train_mask(t, h, R):
    """Rows whose label is public at refit R: t >= TRAIN_START and t+h+1h <= R."""
    return (t >= TRAIN_START) & (t + (h + 1) * HR <= R)
HOURS, HSTEP = (24, 72, 168), (6, 18, 42)  # 4h rows per horizon
MODELS = ["lgb24", "lgb72", "lgb168", "ridge24", "ridge72", "ridge168"]
LGB = dict(objective="regression", num_leaves=15, max_depth=4, learning_rate=0.03, min_data_in_leaf=2000,
           feature_fraction=0.7, bagging_fraction=0.7, bagging_freq=1, lambda_l2=10, seed=1,
           num_threads=1, deterministic=True, force_col_wise=True, verbose=-1)
NTREE, RIDGE_A = 200, 100.0
G = {}  # set before each fork; workers read it copy-on-write


def xrank(V, M):
    """Per row, rank over names (axis 1) among M and finite, mapped to [-0.5, 0.5]; ties averaged; NaN kept.
    V (T,N,K), M (T,N) bool. One valid name maps to 0."""
    ok = M[:, :, None] & np.isfinite(V)
    A = np.where(ok, V, np.inf)
    out = np.full(V.shape, np.nan, np.float32)
    nv = ok.sum(1, keepdims=True)
    for i in range(V.shape[0]):
        if not ok[i].any():
            continue
        z = (rankdata(A[i], axis=0) - 1) / np.maximum(nv[i] - 1, 1) - 0.5
        out[i] = np.where(ok[i], np.where(nv[i] > 1, z, 0.0), np.nan)
    return out


def labels(px):
    """Raw targets px[t+h]/px[t]-1 for h in HOURS (px is the fill price of decision t)."""
    T, N = px.shape
    Y = np.full((T, N, 3), np.nan)
    with np.errstate(all="ignore"):
        for j, k in enumerate(HSTEP):
            Y[:-k, :, j] = px[k:] / px[:-k] - 1
    return Y


def prep(z):
    t = np.asarray(z["t"], np.int64)
    assert len(t) > 50 and np.all(np.diff(t) == STEP) and t[-1] < DATA_END, "t must be a contiguous 4h grid before 2023-11-01"
    e100, e45 = np.asarray(z["elig100"], bool), np.asarray(z["elig45"], bool)
    assert not (e45 & ~e100).any(), "elig45 must lie inside elig100"
    px, fund = np.asarray(z["px"], np.float64), np.asarray(z["fund"], np.float64)
    X = np.asarray(z["X"], np.float32)
    feat = [str(s) for s in z["feat"]]
    btc = int(z["btc"])
    dr = np.flatnonzero(t % DAY == 0)
    dr = dr[dr + 6 < len(t)]
    dr = dr[t[dr + 6] - t[dr] == DAY]
    tr = dr[(t[dr] >= TEST_START) & (t[dr] + DAY < DATA_END)]  # 00:00 decision rows in the test window
    with np.errstate(all="ignore"):
        ret = px[tr + 6] / px[tr] - 1
    fund_d = np.nansum(np.stack([fund[tr + k] for k in range(6)]), axis=0)  # funding over the day
    tk = [j for j, f in enumerate(feat) if f == TAKER]
    assert tk, f"{TAKER} missing from panel feat"
    fund_stack = np.stack([fund[tr + k] for k in range(6)])
    fmiss = np.all(~np.isfinite(fund_stack), axis=0)
    rmiss = ~np.isfinite(ret)
    smiss = rmiss & ~np.vstack([np.zeros((1, rmiss.shape[1]), bool), rmiss[:-1]])
    D = dict(t=t, sym=[str(s) for s in z["sym"]], feat=feat, group=[str(s) for s in z["group"]], e100=e100, e45=e45, tr=tr,
             dtime=t[tr], btc_col=btc, fmiss=fmiss, smiss=smiss, ret=np.nan_to_num(ret), miss=~np.isfinite(ret), fund=np.nan_to_num(fund_d),
             btc=np.nan_to_num(ret[:, btc]), taker=X[tr, :, tk[0]].astype(np.float64),
             Yr=xrank(labels(px), e100), Xr=xrank(X, e100))
    return D


def ridge_fit(X, y):
    Z = np.nan_to_num(X, nan=0.0).astype(np.float64)
    A = Z.T @ Z
    A[np.diag_indices_from(A)] += RIDGE_A
    return np.linalg.solve(A, Z.T @ y)


def walk_forward(cols, kinds=("lgb", "ridge"), lgb_over=None, ntree=NTREE, Yr=None):
    """Refit every 60 days from 2021-01-01 on rows with label time t+h+1h <= refit. Returns P (T,N,6)."""
    D = G["D"]; t, e100, tr = D["t"], D["e100"], D["tr"]
    Xr = D["Xr"] if cols is None else D["Xr"][:, :, cols]
    Yr = D["Yr"] if Yr is None else Yr
    P = np.full(e100.shape + (6,), np.nan, np.float32)
    params = {**LGB, **(lgb_over or {})}
    for R, R2 in zip(REFITS, REFITS[1:] + [DATA_END]):
        rows = tr[(t[tr] >= R) & (t[tr] < R2)]
        if rows.size == 0:
            continue
        ri, ni = np.nonzero(e100[rows])
        ii = rows[ri]
        Xte = Xr[ii, ni]
        for j, h in enumerate(HOURS):
            m = e100 & np.isfinite(Yr[:, :, j]) & train_mask(t, h, R)[:, None]
            Xtr, ytr = Xr[m], Yr[:, :, j][m].astype(np.float64)
            if "lgb" in kinds:
                P[ii, ni, j] = lgb.train(params, lgb.Dataset(Xtr, ytr), ntree).predict(Xte)
            if "ridge" in kinds:
                P[ii, ni, 3 + j] = np.nan_to_num(Xte, nan=0.0) @ ridge_fit(Xtr, ytr)
    return P


def day_signal(Q, M):
    """Mean over model columns of within-universe ranks, on the test day rows."""
    tr = G["D"]["tr"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return np.nanmean(xrank(Q[tr], M[tr]), axis=2)


def book(S, M, K):
    """Long top K / short bottom K, +-0.5/K each. Days with fewer than 2K valid names stay flat."""
    W = np.zeros(S.shape)
    for d in range(len(S)):
        v = np.flatnonzero(M[d] & np.isfinite(S[d]))
        if v.size < 2 * K:
            continue
        o = v[np.argsort(-S[d, v], kind="stable")]
        W[d, o[:K]] = 0.5 / K
        W[d, o[-K:]] = -0.5 / K
    return W


def held(W, delay=0):
    """Held weight = mean of the last 3 daily targets (delay shifts the whole signal by whole days)."""
    Ws = np.zeros_like(W)
    Ws[delay:] = W[:len(W) - delay]
    H = np.zeros_like(W)
    for k in range(3):
        H[k:] += Ws[:len(W) - k] / 3
    return H


def portfolio(P, sel=None, mask=None, K=10, delay=0):
    D = G["D"]
    M = D["e45"] if mask is None else mask
    Q = P if sel is None else P[..., sel]
    return held(book(day_signal(Q, M), M[D["tr"]], K), delay)


def pnl(H):
    """Daily gross (w.ret), funding paid by longs (w.fund), turnover sum|dw|. Cost is applied by net()."""
    D = G["D"]
    prev = np.vstack([np.zeros((1, H.shape[1])), H[:-1]])
    return dict(g=(H * D["ret"]).sum(1), f=(H * D["fund"]).sum(1), tu=np.abs(H - prev).sum(1),
                s=(H * D["smiss"] * -0.5).sum(1), miss=int(((H != 0) & D["miss"]).sum()), fmiss=int(((H != 0) & D["fmiss"]).sum()))


def net(p, c):
    return p["g"] - p["f"] - c * p["tu"]


def sharpe(x):
    return float(x.mean() / x.std(ddof=1) * np.sqrt(365))


def stat_of(H):
    p = pnl(H)
    return sharpe(p["g"] - p["f"])


def summary(H):
    D = G["D"]; p = pnl(H); n10, n20 = net(p, 0.001), net(p, 0.002); h1 = D["dtime"] < SPLIT
    comp = lambda x: float(np.prod(1 + x) - 1)
    s = dict(comp_h1_net10=comp(n10[h1]), comp_h2_net10=comp(n10[~h1]), comp_h1_net20=comp(n20[h1]), comp_h2_net20=comp(n20[~h1]),
             sharpe_gross_minus_fund=stat_of(H), sharpe_net10=sharpe(n10), total_net10=float(n10.sum()),
             total_net20=float(n20.sum()), h1_net10=float(n10[h1].sum()), h2_net10=float(n10[~h1].sum()),
             h1_net20=float(n20[h1].sum()), h2_net20=float(n20[~h1].sum()), turnover_daily=float(p["tu"].mean()),
             missing_px_events=p["miss"], missing_funding_held_events=p["fmiss"],
             stress_total_net10=float((n10 + p["s"]).sum()), stress_sharpe_net10=sharpe(n10 + p["s"]),
             mean_btc_weight=float(H[:, G["D"]["btc_col"]].mean()))
    return s, n10


def block_p(x, B=10000, L=7, seed=5):
    """One-sided 7-day moving block bootstrap p-value for mean(x) > 0 (blocks demeaned)."""
    obs = x.mean(); y = x - obs
    S = np.convolve(y, np.ones(L), "valid")
    nb = int(np.ceil(len(y) / L))
    idx = np.random.default_rng(seed).integers(0, len(S), size=(B, nb))
    return float(((S[idx].sum(1) / (nb * L)) >= obs).mean())


def perm_src(t, e100, i):
    """Target reassignment among eligible names: random key order per 7-day block (fixed inside the block).
    Name with j-th smallest key among E receives the target of the j-th smallest name index in E."""
    T, N = e100.shape
    blk = t // (7 * DAY)
    keys = np.random.default_rng([77, i]).random((int(blk.max()) + 1, N))
    src = np.tile(np.arange(N), (T, 1))
    for r in range(T):
        E = np.flatnonzero(e100[r])
        if E.size > 1:
            src[r, E[np.argsort(keys[blk[r], E])]] = E
    return src


def ckpt_null(i, stat):
    if G.get("OUT"):
        with open(f"{G['OUT']}/null/{i}.json", "w") as f:
            json.dump({"i": i, "stat": stat}, f)


def job(spec):
    kind = spec[0]
    if kind == "primary":
        return walk_forward(None)
    if kind == "null":
        D = G["D"]; T = D["e100"].shape[0]
        src = perm_src(D["t"], D["e100"], spec[1])
        stat = stat_of(portfolio(walk_forward(None, Yr=D["Yr"][np.arange(T)[:, None], src])))
        ckpt_null(spec[1], stat)
        return {"i": spec[1], "stat": stat}
    if kind == "wf":
        s = spec[1]
        P = walk_forward(s.get("cols"), kinds=s.get("kinds", ("lgb", "ridge")), lgb_over=s.get("lgb"), ntree=s.get("ntree", NTREE))
        if s.get("combine"):
            Q = G["P0"].copy(); Q[..., :3] = P[..., :3]; P = Q
        return summary(portfolio(P))[0]
    if kind == "final":
        out = f"{G['OUT']}/models"; os.makedirs(out, exist_ok=True)
        D = G["D"]; t, rows = D["t"], {}
        for j, h in enumerate(HOURS):
            m = D["e100"] & np.isfinite(D["Yr"][:, :, j]) & train_mask(t, h, DATA_END)[:, None]
            X, y = D["Xr"][m], D["Yr"][:, :, j][m].astype(np.float64)
            lgb.train(LGB, lgb.Dataset(X, y), NTREE).save_model(f"{out}/lgb_h{h}.txt")
            np.savez(f"{out}/ridge_h{h}.npz", w=ridge_fit(X, y), feat=np.array(D["feat"]))
            rows[h] = int(m.sum())
        return rows
    raise ValueError(kind)


def pool_run(D, tasks, workers, OUT=None, P0=None):
    G.update(D=D, OUT=OUT, P0=P0)
    with get_context("fork").Pool(workers) as p:
        return list(p.imap(job, tasks, chunksize=1))


def synth(seed, beta, N=40, F=4):
    """Planted: feature 0 at t drives the 4h return after t by beta. Other features and funding are noise."""
    rng = np.random.default_rng(seed)
    t = np.arange(ep("2020-01-01T04:00"), DATA_END, STEP)
    T = len(t)
    X = rng.standard_normal((T, N, F)).astype(np.float32)
    e = 0.02 * rng.standard_normal((T, N))
    e[1:] += beta * X[:-1, :, 0]
    return dict(t=t, sym=np.array([f"S{i}" for i in range(N)]), X=X, feat=np.array([f"s{j}" for j in range(F - 1)] + [TAKER]),
                group=np.array(["flow", "price", "funding", "intraday"][:F]), elig100=np.ones((T, N), bool),
                elig45=rng.random((T, N)) < 0.8, px=100 * np.exp(np.cumsum(e, 0)),
                fund=1e-4 * rng.standard_normal((T, N)), btc=0)


def oracle_gate(workers, nrep=39):
    out = {}
    for beta, tag in ((0.02, "planted"), (0.0, "noise")):
        D = prep(synth(7 if beta else 8, beta))
        tasks = [("primary",)] + ([("null", i) for i in range(nrep)] if beta else [])
        res = pool_run(D, tasks, workers)
        real = stat_of(portfolio(res[0]))
        if beta:
            nulls = [r["stat"] for r in res[1:]]
            p = (1 + sum(v >= real for v in nulls)) / (nrep + 1)
            out[tag] = dict(sharpe_gross_minus_fund=real, null_reps=nrep, p=p, **{"pass": bool(p < 0.05)})
        else:
            out[tag] = dict(sharpe_gross_minus_fund=real, **{"pass": bool(abs(real) < 1.5)})
    out["pass"] = bool(out["planted"]["pass"] and out["noise"]["pass"])
    return out


def embargo_gate(seed=9):
    """Training rows never carry a label available after the refit, and changing prices after the refit leaves them unchanged."""
    z = synth(seed, 0.02); t, e100, px = z["t"], z["elig100"], z["px"]
    R = REFITS[1]; bad = 0; rng = np.random.default_rng(3)
    late = t >= R; px2 = px.copy(); px2[late] = rng.uniform(1, 2, (late.sum(), px.shape[1]))
    Y, Y2 = labels(px), labels(px2)
    changed_after = bool(np.any(np.isfinite(Y2[late]) & (Y2[late] != Y[late])))
    for j, h in enumerate(HOURS):
        fit = train_mask(t, h, R)
        m = e100 & np.isfinite(Y[:, :, j]) & fit[:, None]
        lab_time = (t + h * HR + HR)[fit]
        bad += int(lab_time.max() > R) + int(not np.array_equal(Y[m, j], Y2[m, j], equal_nan=True))
    return dict(**{"pass": bool(bad == 0 and changed_after)}, violations=bad, post_refit_labels_changed=changed_after)


def prefix_gate(full_path, cut_path):
    a, b = np.load(full_path), np.load(cut_path)
    ta, tb = a["t"], b["t"]
    common = np.intersect1d(ta, tb)
    ia, ib = np.searchsorted(ta, common), np.searchsorted(tb, common)
    ok = len(common) == len(tb) and [str(s) for s in a["feat"]] == [str(s) for s in b["feat"]]
    ok = bool(ok and np.array_equal(a["X"][ia], b["X"][ib], equal_nan=True)
              and np.array_equal(a["elig100"][ia], b["elig100"][ib]) and np.array_equal(a["elig45"][ia], b["elig45"][ib]))
    return dict(**{"pass": ok}, rows=int(len(common)), cut_last=int(tb[-1]))


def prefix_recorded(panel, path):
    """Prefix-invariance result recorded on the server for this exact panel file (sha256 must match)."""
    import hashlib
    if not path or not os.path.exists(path):
        return dict(**{"pass": False}, note="NOT_RUN: prefix result file missing")
    rec = json.load(open(path))
    h = hashlib.sha256(open(panel, "rb").read()).hexdigest()
    return dict(**{"pass": bool(rec.get("pass") is True and rec.get("panel_sha256") == h)}, panel_sha256=h, record=rec)

def smoke(path):
    t0 = time.time(); D = prep(np.load(path)); G["D"] = D
    T, N = D["e100"].shape
    info = dict(T=T, N=N, F=D["Xr"].shape[2], test_days=len(D["tr"]), prep_s=round(time.time() - t0, 1))
    t, e100, R = D["t"], D["e100"], REFITS[-1]
    times = []
    for j, h in enumerate(HOURS):
        m = e100 & np.isfinite(D["Yr"][:, :, j]) & train_mask(t, h, R)[:, None]
        X, y = D["Xr"][m], D["Yr"][:, :, j][m].astype(np.float64)
        t1 = time.time(); lgb.train(LGB, lgb.Dataset(X, y), NTREE); times.append(time.time() - t1)
        t1 = time.time(); ridge_fit(X, y); info[f"ridge_s_h{h}"] = round(time.time() - t1, 2)
        info[f"train_rows_h{h}"] = int(m.sum())
    info["lgb_fit_s"] = [round(x, 2) for x in times]
    info["walk_forward_fits"] = len(REFITS) * len(HOURS)
    info["projected_walk_forward_cpu_min"] = round(len(REFITS) * sum(times) / 60, 1)
    info["maxrss_mb_parent"] = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    print(json.dumps(info), flush=True)


def save(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))


def f17_H(D):
    W = book(D["taker"], D["e45"][D["tr"]], 10)
    n = len(W); reb = np.arange(n) % 7 == 0
    last = np.maximum.accumulate(np.where(reb, np.arange(n), 0))
    return (W * reb[:, None])[last]


def yearly(x, dtime):
    yr = dtime.astype("datetime64[s]").astype("datetime64[Y]").astype(int) + 1970
    return {int(y): float(np.prod(1 + x[yr == y]) - 1) for y in np.unique(yr)}


def cagr(r):
    return float(np.prod(1 + r) ** (365 / len(r)) - 1)


def mdd(r):
    E = np.r_[1.0, np.cumprod(1 + r)]
    return float((E / np.maximum.accumulate(E) - 1).min())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("panel"); ap.add_argument("out")
    ap.add_argument("--null-reps", type=int, default=200)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--prefix"); ap.add_argument("--prefix-result"); ap.add_argument("--smoke", action="store_true")
    a = ap.parse_args()
    if a.smoke:
        return smoke(a.panel)
    OUT, W, T0 = a.out, a.workers, time.time()
    os.makedirs(f"{OUT}/null", exist_ok=True)
    log = lambda *x: print(time.strftime("%H:%M:%S"), *x, flush=True)

    log("gates: synthetic oracle")
    gates = dict(oracle=oracle_gate(W), embargo=embargo_gate())
    gates["prefix"] = prefix_gate(a.panel, a.prefix) if a.prefix else prefix_recorded(a.panel, a.prefix_result)
    gates_ok = all(g["pass"] for g in gates.values())
    save(f"{OUT}/gates.json", gates)
    if not gates_ok:
        save(f"{OUT}/results.json", dict(verdict="NOT_EVALUABLE", gates=gates))
        log("gate failed:", json.dumps(gates, default=str)); return 4

    log("data prep")
    D = prep(np.load(a.panel))
    pp = f"{OUT}/primary_P.npy"
    if os.path.exists(pp):
        P0 = np.load(pp)
    else:
        P0 = pool_run(D, [("primary",)], W, OUT=OUT)[0]
        np.save(pp, P0)
    G.update(D=D, P0=P0, OUT=OUT)
    H0 = portfolio(P0); prim, n10 = summary(H0)
    H_del = portfolio(P0, delay=1); dly, _ = summary(H_del)
    log("primary done")

    have = {int(f[:-5]) for f in os.listdir(f"{OUT}/null") if f.endswith(".json")}
    todo = [("null", i) for i in range(a.null_reps) if i not in have]
    if todo:
        pool_run(D, todo, W, OUT=OUT, P0=P0)
    nulls = [json.load(open(f"{OUT}/null/{i}.json"))["stat"] for i in range(a.null_reps)]
    real = prim["sharpe_gross_minus_fund"]
    p_null = (1 + sum(v >= real for v in nulls)) / (len(nulls) + 1)
    log("nulls done", len(nulls))

    sec = {}
    specs = {f"drop_{g}": dict(cols=[j for j, x in enumerate(D["group"]) if x != g]) for g in sorted(set(D["group"]))}
    specs.update({f"only_{g}": dict(cols=[j for j, x in enumerate(D["group"]) if x == g]) for g in sorted(set(D["group"]))})
    specs.update({"lgb_leaves7": dict(kinds=("lgb",), lgb=dict(num_leaves=7), combine=True),
                  "lgb_leaves31": dict(kinds=("lgb",), lgb=dict(num_leaves=31), combine=True),
                  "lgb_trees100": dict(kinds=("lgb",), ntree=100, combine=True),
                  "lgb_trees500": dict(kinds=("lgb",), ntree=500, combine=True)})
    names = list(specs)
    res = pool_run(D, [("wf", specs[k]) for k in names], W, OUT=OUT, P0=P0)
    sec.update(dict(zip(names, res)))
    sec["final_models_rows"] = pool_run(D, [("final",)], W, OUT=OUT, P0=P0)[0]
    for m, name in enumerate(MODELS):
        sec[f"alone_{name}"] = summary(portfolio(P0, sel=[m]))[0]
    sec["elig100_K20"] = summary(portfolio(P0, mask=D["e100"], K=20))[0]
    if D["taker"] is not None:
        H17 = f17_H(D); s17, n17 = summary(H17); sec["F17_taker28_weekly"] = s17
        x = n10; b1 = np.polyfit(n17, x, 1)
        rr = x - b1[0] * n17; nb = len(rr) // 7; bm = rr[:nb * 7].reshape(nb, 7).mean(1)
        sec["alpha_vs_F17"] = dict(alpha_ann=float(b1[1] * 365), beta=float(b1[0]),
                                   t_alpha_7d_blocks=float(b1[1] / (bm.std(ddof=1) / np.sqrt(nb))))
    else:
        sec["F17_taker28_weekly"] = "NA: no taker 28d feature in panel"
    sec["primary_stress_and_holdings"] = {k: prim[k] for k in ("stress_total_net10", "stress_sharpe_net10", "missing_funding_held_events", "mean_btc_weight")}
    log("secondaries done")

    rb = D["btc"]; rc = rb + n10
    h1 = D["dtime"] < SPLIT
    crit = dict(c1_compounded_net_pos_both_halves_10_20bp=bool(min(prim["comp_h1_net10"], prim["comp_h2_net10"], prim["comp_h1_net20"], prim["comp_h2_net20"]) > 0),
                c2_compounded_delay24h_net_pos_both_halves_10bp=bool(min(dly["comp_h1_net10"], dly["comp_h2_net10"]) > 0),
                c3_block7_p_lt_05=bool(block_p(n10) < 0.05), c4_null_p_lt_05=bool(p_null < 0.05),
                c5_btc_plus_sleeve=bool(cagr(rc) > cagr(rb) and mdd(rc) >= mdd(rb) - 0.05))
    verdict = "PASS" if all(crit.values()) else "REJECT"
    p = dict(sleeve_net10_cagr=cagr(n10), btc_cagr=cagr(rb), combo_cagr=cagr(rc), sleeve_mdd=mdd(n10), btc_mdd=mdd(rb), combo_mdd=mdd(rc),
             block7_p=block_p(n10), null_p=p_null, null_n=len(nulls), real_sharpe_gross_minus_fund=real,
             yearly_sleeve_net10=yearly(n10, D["dtime"]), yearly_btc=yearly(rb, D["dtime"]))
    save(f"{OUT}/results.json", dict(verdict=verdict, criteria=crit, primary=prim, delayed_24h=dly, stats=p, secondary=sec,
                                     gates=gates, window=[int(D["dtime"][0]), int(D["dtime"][-1])], nulls_p=p_null,
                                     secs=round(time.time() - T0, 1), maxrss_mb=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)))
    pp_ = pnl(H0)
    np.savez_compressed(f"{OUT}/oos_daily.npz", days=D["dtime"], gross=pp_["g"], funding=pp_["f"], cost10=0.001 * pp_["tu"],
                        net10=n10, btc=rb, net10_delay24h=net(pnl(H_del), 0.001))
    log("verdict", verdict)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
