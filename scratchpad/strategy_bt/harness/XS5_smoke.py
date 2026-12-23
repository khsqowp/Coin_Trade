"""Fake panels: real values up to 2023-10-31 (old panels), random values afterwards. Reads only names and day0 from the extended panel."""
import sys, numpy as np
OLD, EXT, OUT = sys.argv[1:4]; rng = np.random.default_rng(7); D = lambda s: int(np.datetime64(s, "D").astype(int))
for name, per, cols in (("m2_panel", 6, ("c",)), ("m1_panel", 1, ("o", "c"))):
    o = np.load(f"{OLD}/{name}.npz"); e = np.load(f"{EXT}/{name}.npz"); A = [str(a) for a in e["assets"]]; A0 = [str(a) for a in o["assets"]]; day0 = int(o["day0"]); assert int(e["day0"]) == day0
    Td = D("2026-11-30") - day0 + 1; T0 = len(o["q"]); T = Td * per; t0 = T0 * per; N = len(A); idx = [A.index(a) for a in A0]
    c = np.full((T, N), np.nan); c[:t0][:, idx] = o["c"]
    start = np.where(np.isnan(c[t0 - 1]), 100., c[t0 - 1]); walk = start * np.exp(np.cumsum(rng.normal(0, .04 / per ** .5, (T - t0, N)), 0))
    born = rng.integers(0, T - t0, N); die = rng.integers(born, (T - t0) * 2)
    for k in range(N):
        if np.isnan(c[t0 - 1, k]): walk[:born[k], k] = np.nan
        walk[die[k]:, k] = np.nan
    b = A.index("BTC#0"); walk[:, b] = start[b] * np.exp(np.cumsum(rng.normal(0, .025 / per ** .5, T - t0))); c[t0:] = walk
    q = np.full((Td, N), np.nan); q[:T0][:, idx] = o["q"]; q[T0:] = np.where(np.isnan(c[t0:][per - 1::per]), np.nan, np.exp(rng.normal(15.5, 1.2, (Td - T0, N))))
    out = dict(q=q, assets=e["assets"], day0=day0)
    if per == 6:
        px = np.full((3, T, N), np.nan, np.float32); px[:, :t0][:, :, idx] = o["px"]; fake = c[t0:] * np.exp(rng.normal(0, .005, (3, T - t0, N))); px[:, t0:] = fake
        out.update(c=c.astype(np.float32), px=px)
    else:
        op = np.full((T, N), np.nan); op[:t0][:, idx] = o["o"]; op[t0:] = c[t0:] * np.exp(rng.normal(0, .01, (T - t0, N))); out.update(c=c, o=op)
    np.savez_compressed(f"{OUT}/{name}.npz", **out); print(name, c.shape)
