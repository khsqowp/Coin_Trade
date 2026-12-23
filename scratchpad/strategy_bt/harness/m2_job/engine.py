import ctypes, itertools, os
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as sw
HERE = os.path.dirname(os.path.abspath(__file__))
LIB = ctypes.CDLL(os.path.join(HERE, "kernel.so")); LIB.run.restype = None
LS = (7, 14, 21, 30, 45, 60, 90, 120); US = (2, 10, 20, 50); KS = (1, 2, 3, 5, 10, 20); RS = (1, 3, 7, 14); VT = (0, .4, .6); M = 50
CFG = np.array([(li * 8 + si * 4 + ui, k, r, g, ab, b, v) for li, si, ui, k, r, g, ab, b, v in itertools.product(
    range(8), range(2), range(4), KS, RS, range(6), (0, 1), (1, 2), range(3)) if k <= US[ui]], dtype=np.int32)
TOP = 50

def roll(x, n, f):
    out = np.full(x.shape, np.nan)
    if len(x) >= n: out[n - 1:] = f(sw(x, n, axis=0), axis=-1)
    return out

def features(o, c, q, btc, days, perm_rng=None, shift=0):
    T, N = c.shape; alive = ~np.isnan(c)
    last = np.zeros_like(alive); last[:-1] = alive[:-1] & ~alive[1:]
    ret = np.zeros((T, N)); ret[:-1] = o[1:] / o[:-1] - 1
    end = last.copy(); end[-1] = alive[-1]; ret[end] = (c / o - 1)[end]
    lr = np.full((T, N), np.nan); lr[1:] = np.log(c[1:] / c[:-1])
    vol = roll(lr, 30, np.std); med = roll(q, 30, np.median)
    elig = alive & ~np.isnan(vol) & (med >= 1e6)
    u = np.argsort(np.where(elig, -med, np.inf), axis=1, kind="stable")[:, :M]
    ue = np.take_along_axis(elig, u, 1)
    src = np.tile(np.arange(N), (T, 1))
    if perm_rng is not None:
        for s in range(0, T, 28):
            e = np.flatnonzero(elig[s]); src[s:s + 28, e] = perm_rng.permutation(e)
    us = np.take_along_axis(src, u, 1); rows = np.arange(T)[:, None]
    ords = np.zeros((64, T, M), np.int16); cnt = np.zeros((64, T), np.int16); npos = np.zeros((64, T), np.int16)
    for li, L in enumerate(LS):
        m = np.full((T, N), np.nan); m[L:] = c[L:] / c[:-L] - 1
        for si in range(2):
            z = (m / vol if si else m)[rows, us]
            for ui, U in enumerate(US):
                ok = ue & ~np.isnan(z); ok[:, U:] = False
                j = np.argsort(np.where(ok, -z, np.inf), axis=1, kind="stable"); x = li * 8 + si * 4 + ui
                ords[x] = np.take_along_axis(u, j, 1); cnt[x] = ok.sum(1); npos[x] = (ok & (np.nan_to_num(z) > 0)).sum(1)
    b = c[:, btc]; gate = np.ones((6, T), np.uint8)
    for k, n in ((1, 50), (2, 100), (3, 200)): gate[k] = b > np.nan_to_num(roll(b[:, None], n, np.mean)[:, 0], nan=np.inf)
    gate[4] = 0; gate[4, 30:] = b[30:] > b[:-30]
    s50 = np.take_along_axis(roll(c, 50, np.mean), u, 1); h = ue & ~np.isnan(s50)
    gate[5] = ((np.take_along_axis(c, u, 1) > np.nan_to_num(s50, nan=np.inf)) & h).sum(1) > .5 * np.maximum(h.sum(1), 1)
    bv = vol[:, btc] * np.sqrt(365); sc = np.ones((3, T), np.float32)
    for k in (1, 2): sc[k] = np.nan_to_num(np.minimum(1, VT[k] / bv), nan=0)
    if shift: gate[:, 200:] = np.roll(gate[:, 200:], shift, 1); sc[:, 200:] = np.roll(sc[:, 200:], shift, 1)
    dt = days.astype("datetime64[M]").astype(int); qi = dt // 3; d0 = int(np.searchsorted(days, np.datetime64("2017-10-01")))
    qidx = np.where(np.arange(T) >= d0, qi - qi[d0], -1).astype(np.int32)
    return dict(T=T, N=N, ret=np.nan_to_num(ret).astype(np.float32), alive=alive.astype(np.uint8), last=last.astype(np.uint8), ord=ords, cnt=cnt,
                npos=npos, gate=gate, sc=sc, d0=d0, q=qidx, btc=btc, days=days, q0=int(qidx[np.searchsorted(days, np.datetime64("2019-01-01"))]))

def P(a): return None if a is None else np.ascontiguousarray(a).ctypes.data_as(ctypes.c_void_p)   # the kernel reads C order; column-indexed panels are not
def sim(F, cfg, cost, delay=0, hair=0., daily=False):
    cfg = np.ascontiguousarray(cfg, np.int32); C = len(cfg); Q = int(F["q"].max()) + 1; T = F["T"]
    qs = np.zeros((C, Q)); tn = np.zeros(C); D = np.zeros((C, T), np.float32) if daily else None; E = np.zeros((C, T), np.float32) if daily else None
    LIB.run(T, F["N"], M, P(F["ret"]), P(F["alive"]), P(F["last"]), P(F["ord"]), P(F["cnt"]), P(F["npos"]), P(F["gate"]), P(F["sc"]), C, P(cfg),
            F["d0"], ctypes.c_double(cost), delay, ctypes.c_double(hair), P(F["q"]), Q, P(qs), P(D), P(E), P(tn))
    return qs, D, E, tn

def walk(F, cost=.002, delay=0, hair=0., detail=False):
    qs, _, _, tn = sim({**F, "q": F.get("qsel", F["q"])}, CFG, cost, delay, hair); cum = np.cumsum(qs, 1); Q = qs.shape[1]
    picks = [np.argsort(-cum[:, k - 1], kind="stable")[:TOP] for k in range(F["q0"], Q)]
    uq, inv = np.unique(np.concatenate(picks), return_inverse=True); inv = inv.reshape(-1, TOP)
    _, D, E, _ = sim(F, CFG[uq], cost, delay, hair, True)
    out, ex, prev = [], [], 0.
    for j, k in enumerate(range(F["q0"], Q)):
        d = np.flatnonzero(F["q"] == k); nav = np.exp(np.cumsum(D[inv[j]][:, d].astype(float), 1)).mean(0)
        x = np.diff(np.log(np.r_[1., nav])); x[0] += np.log(1 - cost * (prev + E[inv[j], d[0]].mean()))
        prev = float(E[inv[j], d[-1]].mean()); out.append(x); ex.append(E[inv[j]][:, d].mean(0))
    s = np.concatenate(out); b = np.log1p(F["ret"][:, F["btc"]].astype(float))[F["q"] >= F["q0"]]; b[0] += np.log(1 - cost)
    return (s, b, np.concatenate(ex), picks, qs, tn) if detail else (s, b)

def boot_p(x, rng, B=20000, block=30):
    n = len(x); z = np.r_[0, np.cumsum(np.r_[x, x] - x.mean())]; tot = np.zeros(B); left = np.full(B, n)
    while (left > 0).any():
        l = np.minimum(np.minimum(rng.geometric(1 / block, B), left), n); s = rng.integers(0, n, B)
        tot += z[s + l] - z[s]; left -= l
    return float((1 + (tot / n >= x.mean()).sum()) / (B + 1))

def synth(o, c, btc, delta, rng):
    """Real mask, bootstrapped BTC, beta-one coins, heavy-tailed noise, persistent planted drift of +/- delta per day."""
    T, N = c.shape; alive = ~np.isnan(c); r = c[1:, btc] / c[:-1, btc] - 1; idx = np.zeros(T, int)
    for t in range(T): idx[t] = rng.integers(len(r)) if t == 0 or rng.random() < 1 / 30 else (idx[t - 1] + 1) % len(r)
    m = r[idx]; st = np.where(np.cumsum(rng.random((T, N)) < 1 / 45, 0) % 2 ^ (rng.random(N) < .5), 1., -1.)
    x = m[:, None] * rng.normal(1, .2, N) + rng.standard_t(4, (T, N)) / np.sqrt(2) * .045 + delta * st; x[:, btc] = m
    cl = 100 * np.exp(np.cumsum(np.log1p(np.clip(x, -.6, 1.5)), 0)); op = np.vstack([np.full((1, N), 100.), cl[:-1]])
    return np.where(alive, op, np.nan), np.where(alive, cl, np.nan)
