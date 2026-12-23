"""4h features on top of the unchanged M1 kernel, walk-forward and bootstrap."""
import itertools, numpy as np, engine as E
D = 6; LB = (3, 6, 12, 18, 30, 42, 84, 180); US = (10, 20, 50); KS = (3, 5, 10, 20); RS = (1, 3, 6, 18); M = 50
E.CFG = CFG = np.array([(li * 6 + si * 3 + ui, k, r, g, ab, b, v) for li, si, ui, k, r, g, ab, b, v in itertools.product(
    range(8), range(2), range(3), KS, RS, range(6), (0, 1), (1, 2), range(3)) if k <= US[ui]], dtype=np.int32)
def rmean(x, n):
    out = np.full(x.shape, np.nan); bad = np.cumsum(np.isnan(x), 0); s = np.cumsum(np.nan_to_num(x), 0)
    out[n - 1:] = s[n - 1:]; out[n:] -= s[:-n]; nb = bad[n - 1:].copy(); nb[1:] -= bad[:-n]; out[n - 1:][nb > 0] = np.nan
    return out / n
def lagpx(px, c, h):
    """Execution price h hours after the signal close; a coin that has already ended is worth its last close."""
    p = px[h % 4].astype(float); s = h // 4; f = ffill(c)
    if s: p = np.vstack([p[s:], np.full((s, p.shape[1]), np.nan)])
    return np.where(~np.isnan(c) & np.isnan(p), f[-1], p)
def ffill(c):
    i = np.where(np.isnan(c), 0, np.arange(len(c))[:, None]); np.maximum.accumulate(i, 0, out=i); return c[i, np.arange(c.shape[1])]
def features(p, c, q, btc, days, rng=None):
    c = c.astype(float); T, N = c.shape; alive = ~np.isnan(c); last = np.zeros_like(alive); last[:-1] = alive[:-1] & ~alive[1:]
    ret = np.zeros((T, N)); ret[:-1] = p[1:] / p[:-1] - 1; end = last.copy(); end[-1] = alive[-1]; ret[end] = (c / p - 1)[end]
    lr = np.full((T, N), np.nan); lr[1:] = np.log(c[1:] / c[:-1]); mu = rmean(lr, 180); vol = np.sqrt(np.maximum(rmean(lr * lr, 180) - mu * mu, 1e-12))
    md = E.roll(q, 30, np.median); med = np.full((T, N), np.nan); med[D:] = np.repeat(md, D, 0)[:-D]      # volume through yesterday
    elig = alive & ~np.isnan(vol) & (np.nan_to_num(med) >= 1e6)
    u = np.argsort(np.where(elig, -med, np.inf), axis=1, kind="stable")[:, :M]; ue = np.take_along_axis(elig, u, 1)
    src = np.tile(np.arange(N), (T, 1))
    if rng is not None:
        for s in range(0, T, 28 * D): e = np.flatnonzero(elig[s]); src[s:s + 28 * D, e] = rng.permutation(e)
    us = np.take_along_axis(src, u, 1); rows = np.arange(T)[:, None]; X = 48
    ords = np.zeros((X, T, M), np.int16); cnt = np.zeros((X, T), np.int16); npos = np.zeros((X, T), np.int16)
    for li, L in enumerate(LB):
        m = np.full((T, N), np.nan); m[L:] = c[L:] / c[:-L] - 1
        for si in range(2):
            y = (m / vol if si else m)[rows, us]
            for ui, U in enumerate(US):
                ok = ue & ~np.isnan(y); ok[:, U:] = False; j = np.argsort(np.where(ok, -y, np.inf), axis=1, kind="stable"); x = li * 6 + si * 3 + ui
                ords[x] = np.take_along_axis(u, j, 1); cnt[x] = ok.sum(1); npos[x] = (ok & (np.nan_to_num(y) > 0)).sum(1)
    b = c[:, [btc]]; gate = np.ones((6, T), np.uint8)
    for k, n in ((1, 50), (2, 100), (3, 200)): gate[k] = (b > np.nan_to_num(rmean(b, n * D), nan=np.inf))[:, 0]
    gate[4] = 0; gate[4, 30 * D:] = (b[30 * D:] > b[:-30 * D])[:, 0]
    s50 = np.take_along_axis(rmean(c, 50 * D), u, 1); h = ue & ~np.isnan(s50)
    gate[5] = ((np.take_along_axis(c, u, 1) > np.nan_to_num(s50, nan=np.inf)) & h).sum(1) > .5 * np.maximum(h.sum(1), 1)
    sc = np.ones((3, T), np.float32); bv = vol[:, btc] * np.sqrt(365 * D)
    for k in (1, 2): sc[k] = np.nan_to_num(np.minimum(1, E.VT[k] / bv), nan=0)
    bd = np.repeat(days, D); qi = bd.astype("datetime64[M]").astype(int) // 3; d0 = int(np.searchsorted(bd, np.datetime64("2017-10-01"))); qidx = np.where(np.arange(T) >= d0, qi - qi[d0], -1).astype(np.int32)
    qsel = qidx.copy(); qsel[:-D][qidx[D:] != qidx[:-D]] = -1      # last day of each quarter is not used for selection: its exit price is the new quarter's fill
    return dict(qsel=qsel, T=T, N=N, ret=np.nan_to_num(ret).astype(np.float32), alive=alive.astype(np.uint8), last=last.astype(np.uint8), ord=ords, cnt=cnt, npos=npos,
                gate=gate, sc=sc, d0=d0, q=qidx, btc=btc, days=bd, q0=int(qidx[np.searchsorted(bd, np.datetime64("2019-01-01"))]))
def daily(x): return x.reshape(-1, D).sum(1)
def synth(c, btc, delta, rng):
    """Real mask, bootstrapped BTC, heavy-tailed noise, +/- delta per day drift with a mean life of 10 days. Returns (price one hour after the signal, close)."""
    c = c.astype(float); T, N = c.shape; alive = ~np.isnan(c); f = ffill(c)[:, btc]; r = f[1:] / f[:-1] - 1; r = r[np.isfinite(r)]; idx = np.zeros(T, int)
    for t in range(T): idx[t] = rng.integers(len(r)) if t == 0 or rng.random() < 1 / 180 else (idx[t - 1] + 1) % len(r)
    st = np.where(np.cumsum(rng.random((T, N)) < 1 / 60, 0) % 2 ^ (rng.random(N) < .5), 1., -1.)
    x = r[idx][:, None] * rng.normal(1, .2, N) + rng.standard_t(4, (T, N)) / np.sqrt(2) * .045 / np.sqrt(D) + delta / D * st; x[:, btc] = r[idx]
    l = np.cumsum(np.log1p(np.clip(x, -.6, 1.5)), 0); pl = l - .75 * np.diff(l, axis=0, prepend=0)
    return np.where(alive, 100 * np.exp(pl), np.nan), np.where(alive, 100 * np.exp(l), np.nan)
