"""Z73 runner: vol-managed market and factor overlays, exposure-matched comparison and FWER nulls.
Spec: z73_prereg.md (commit eceac58). Standalone; no Z67/Z68 import. Run with TRADING_DATA_DIR set."""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

TD = os.environ["TRADING_DATA_DIR"]
FF = os.path.join(TD, "external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv")
MOMF = os.path.join(TD, "external/french/raw_zip_z73_20261215/F-F_Momentum_Factor_daily.csv")
OUT = os.path.join(TD, "z73_out")
CUT = 20181026
ERAS = {"E1": (19260701, 19591231), "E2": (19600101, 19921231), "E3": (19930201, 20181026)}
EPIS = {"B1": (19290901, 19320731), "B2": (19730101, 19741231), "B3": (20000301, 20021031), "B4": (20071001, 20090331)}
DETS = ("V80", "V90", "DD10", "DD20")
FACS = ("SMB", "HML", "MOM")
BURN = 524
COST6, COST12 = 0.0006, 0.0012
SPREAD = 0.01 / 252
TV_MKT = 0.15
TV_FAC = 0.10
NB = 2000
SEED = 73
MIN_SHIFT = 63


def read_french(path, names):
    rows = []
    with open(path) as fh:
        for line in fh:
            parts = [p.strip() for p in line.strip().split(",")]
            if len(parts) < 2 or len(parts[0]) != 8 or not parts[0].isdigit():
                continue
            d = int(parts[0])
            if d > CUT:
                break
            vals = []
            for p in parts[1:1 + len(names)]:
                try:
                    v = float(p)
                except ValueError:
                    v = np.nan
                vals.append(np.nan if v in (-99.99, -999.0) else v)
            if len(vals) == len(names):
                rows.append([d] + vals)
    arr = np.array(rows, dtype=float)
    return arr[~np.isnan(arr).any(axis=1)]


def load_panels():
    ff = read_french(FF, ["Mkt-RF", "SMB", "HML", "RF"])
    mo = read_french(MOMF, ["Mom"])
    assert ff[:, 0].max() <= CUT and mo[:, 0].max() <= CUT, "date guard"
    d = ff[:, 0].astype(np.int64)
    mk = {"d": d, "rm": (ff[:, 1] + ff[:, 4]) / 100.0, "rf": ff[:, 4] / 100.0}
    common, ia, ib = np.intersect1d(ff[:, 0], mo[:, 0], return_indices=True)
    fc = {"d": common.astype(np.int64),
          "F": np.column_stack([ff[ia, 2] / 100.0, ff[ia, 3] / 100.0, mo[ib, 1] / 100.0])}
    return mk, fc


def eras_of(panel):
    out = {}
    for e, (a, b) in ERAS.items():
        m = np.nonzero((panel["d"] >= a) & (panel["d"] <= b))[0]
        out[e] = {k: v[m] for k, v in panel.items()}
    return out


def rv(x, w):
    return pd.Series(x).rolling(w).std(ddof=1).to_numpy() * np.sqrt(252)


def decision_mask(dates, cal, dropped=False):
    n = len(dates)
    if cal == "D":
        return np.ones(n, dtype=bool)
    dt = pd.DatetimeIndex(pd.to_datetime(pd.Series(dates).astype(str), format="%Y%m%d"))
    per = dt.to_period("W" if cal == "W" else "M")
    mask = np.ones(n, dtype=bool)
    mask[:-1] = np.asarray(per[:-1] != per[1:])
    return mask


def detector(E, det):
    rm = E["rm"]
    if det in ("V80", "V90"):
        q = pd.Series(rv(rm, 21)).rolling(504).rank(pct=True).to_numpy()
        flag = q > (0.8 if det == "V80" else 0.9)
    else:
        lvl = np.cumprod(1.0 + rm)
        dd = lvl / pd.Series(lvl).rolling(252).max().to_numpy() - 1.0
        flag = dd <= (-0.10 if det == "DD10" else -0.20)
    return np.nan_to_num(flag.astype(float), nan=0.0).astype(bool)


def cell_specs():
    specs = []
    for w in (21, 63, 126):
        for cap in (1, 2):
            for cal in ("D", "W", "M"):
                specs.append(dict(id=f"a_w{w}_cap{cap}_{cal}", fam="a", kind="mkt", cal=cal, w=w, cap=cap))
    for det in DETS:
        for L in (0.0, 0.5):
            specs.append(dict(id=f"b_{det}_L{L}", fam="b", kind="mkt", cal="M", det=det, L=L))
    for f in FACS:
        for w in (21, 63, 126):
            specs.append(dict(id=f"c_{f}_w{w}", fam="c", kind="fac", cal="M", facs=[f], w=w))
    for w in (21, 63, 126):
        specs.append(dict(id=f"c_IVOL_w{w}", fam="c", kind="fac", cal="M", facs=list(FACS), w=w))
    return specs


def decisions(spec, E, future_vol=False):
    D = decision_mask(E["d"], spec["cal"])
    if spec["kind"] == "mkt":
        if spec["fam"] == "a":
            r = rv(E["rm"], spec["w"])
            if future_vol:
                r = np.roll(r, -1)
            dv = np.minimum(spec["cap"], TV_MKT / r)
        else:
            dv = np.where(detector(E, spec["det"]), spec["L"], 1.0)
        return D, np.nan_to_num(dv, nan=0.0)[:, None]
    idx = {"SMB": 0, "HML": 1, "MOM": 2}
    sig = {f: rv(E["F"][:, idx[f]], spec["w"]) for f in spec["facs"]}
    if len(spec["facs"]) == 1:
        dv = np.minimum(2.0, TV_FAC / sig[spec["facs"][0]])[:, None]
    else:
        s252 = {f: rv(E["F"][:, idx[f]], 252) for f in FACS}
        tot = sum(1.0 / s252[f] for f in FACS)
        cols = [np.minimum(2.0, TV_FAC / sig[f]) * ((1.0 / s252[f]) / tot) for f in spec["facs"]]
        dv = np.column_stack(cols)
    return D, np.nan_to_num(dv, nan=0.0)


def held_from(D, dv, samebar=False):
    n = len(D)
    idx = np.where(D, np.arange(n), -1)
    last = np.maximum.accumulate(idx)
    if not samebar:
        last = np.concatenate([[-1], last[:-1]])
    out = np.zeros_like(dv)
    ok = last >= 0
    out[ok] = dv[last[ok]]
    return out


def cell_H(spec, E, samebar=False, future_vol=False):
    D, dv = decisions(spec, E, future_vol=future_vol)
    return held_from(D, dv, samebar=samebar)


def mkt_total(h, rm, rf, c):
    prev = np.concatenate([[0.0], h[:-1]])
    return h * rm + (1 - h) * rf - np.maximum(h - 1, 0) * SPREAD - c * np.abs(h - prev)


def fac_total(H, F, c):
    prev = np.vstack([np.zeros((1, H.shape[1])), H[:-1]])
    return (H * F).sum(axis=1) - c * np.abs(H - prev).sum(axis=1)


def mdd_of(total):
    eq = np.concatenate([[1.0], np.cumprod(1.0 + total)])
    return float((eq / np.maximum.accumulate(eq) - 1.0).min())


def perf(total, excess):
    n = len(total)
    sd = excess.std(ddof=1)
    sh = excess.mean() / sd * np.sqrt(252) if sd > 0 else np.nan
    end = np.prod(1.0 + total)
    cagr = end ** (252.0 / n) - 1.0 if end > 0 else -1.0
    mdd = mdd_of(total)
    calmar = cagr / abs(mdd) if mdd < 0 else np.nan
    return dict(sharpe=sh, cagr=cagr, mdd=mdd, calmar=calmar)


def fsel(spec, E):
    return E["F"][:, [FACS.index(f) for f in spec["facs"]]]


def series(spec, E, H, cost):
    """Returns eval-aligned cell total, cell excess, matched total, matched excess, full-era cell total."""
    if spec["kind"] == "mkt":
        tot = mkt_total(H[:, 0], E["rm"], E["rf"], cost)
        exc = tot - E["rf"]
        hb = H[BURN:, 0].mean()
        mt = hb * E["rm"][BURN:] + (1 - hb) * E["rf"][BURN:] - max(hb - 1, 0) * SPREAD
        me = mt - E["rf"][BURN:]
    else:
        tot = fac_total(H, fsel(spec, E), cost)
        exc = tot
        hb = H[BURN:].mean(axis=0)
        mt = fsel(spec, E)[BURN:] @ hb
        me = mt
    return tot[BURN:], exc[BURN:], mt, me, tot


def dS_only(spec, E, H, cost=COST6):
    ct, ce, mt, me, _ = series(spec, E, H, cost)
    sc = ce.mean() / ce.std(ddof=1) if ce.std(ddof=1) > 0 else np.nan
    sm = me.mean() / me.std(ddof=1) if me.std(ddof=1) > 0 else np.nan
    return (sc - sm) * np.sqrt(252)


def evaluate(spec, E, H, cost=COST6):
    ct, ce, mt, me, _ = series(spec, E, H, cost)
    pc, pm = perf(ct, ce), perf(mt, me)
    out = dict(sh_c=pc["sharpe"], sh_m=pm["sharpe"], dS=pc["sharpe"] - pm["sharpe"],
               dC=pc["calmar"] - pm["calmar"], dCAGR=pc["cagr"] - pm["cagr"],
               mdd_c=pc["mdd"], mdd_m=pm["mdd"])
    sc = ce.std(ddof=1)
    clip = False
    if spec["kind"] == "mkt":
        rmx = E["rm"][BURN:] - E["rf"][BURN:]
        sm = rmx.std(ddof=1)
        w = sc / sm
        clip = bool(w > 1)
        w = min(1.0, w)
        vt = w * E["rm"][BURN:] + (1 - w) * E["rf"][BURN:]
        ve = vt - E["rf"][BURN:]
        up = rmx > 0
        out["UC"] = float(ce[up].mean() / rmx[up].mean())
        out["DC"] = float(ce[~up].mean() / rmx[~up].mean())
    elif len(spec["facs"]) == 1:
        col = {"SMB": 0, "HML": 1, "MOM": 2}[spec["facs"][0]]
        x = sc / E["F"][BURN:, col].std(ddof=1)
        vt = x * E["F"][BURN:, col]
        ve = vt
    else:
        s = sc / me.std(ddof=1)
        vt, ve = s * mt, s * me
    out["dSv"] = pc["sharpe"] - perf(vt, ve)["sharpe"]
    out["clip"] = clip
    dates = E["d"][BURN:]
    out["DR"] = {}
    for name, (a, b) in EPIS.items():
        m = (dates >= a) & (dates <= b)
        if m.sum() > 5:
            out["DR"][name] = float((abs(mdd_of(mt[m])) - abs(mdd_of(ct[m]))) * 100)
    dif = pd.Series(np.log1p(ct) - np.log1p(mt)).groupby(dates // 10000).sum()
    tot = dif.sum()
    out["top3_share"] = float(dif.sort_values(ascending=False).head(3).sum() / tot) if tot != 0 else float("nan")
    out["pos_years"] = float((dif > 0).mean())
    out["hbar"] = float(H[BURN:].mean())
    return out


def holm(p):
    p = np.asarray(p, dtype=float)
    m = len(p)
    adj = np.empty(m)
    run = 0.0
    for rank, i in enumerate(np.argsort(p)):
        run = max(run, min(1.0, (m - rank) * p[i]))
        adj[i] = run
    return adj


def permute_blocks(K, rng):
    nb = K // 6
    o = int(rng.integers(0, 6))
    base = np.arange(K)
    main, rest = base[:6 * nb], base[6 * nb:]
    rot = np.roll(main, -o).reshape(nb, 6)
    flat = rot[rng.permutation(nb)].ravel()
    return np.concatenate([np.roll(flat, o), rest])


def main():
    os.makedirs(OUT, exist_ok=True)
    mk, fc = load_panels()
    EM, EF = eras_of(mk), eras_of(fc)
    specs = cell_specs()
    K = len(specs)
    reg = [i for i, s in enumerate(specs) if s["fam"] == "b"]
    H, obs, d12 = {}, {}, {}
    for e in ERAS:
        for s in specs:
            E = EM[e] if s["kind"] == "mkt" else EF[e]
            assert len(E["d"]) > BURN + 2 * MIN_SHIFT, (e, s["id"])
            H[(e, s["id"])] = cell_H(s, E)
            obs[(e, s["id"])] = evaluate(s, E, H[(e, s["id"])], COST6)
            d12[(e, s["id"])] = evaluate(s, E, H[(e, s["id"])], COST12)
    dS = np.array([[obs[(e, s["id"])]["dS"] for s in specs] for e in ERAS])
    T = dS.min(axis=0)
    M_obs = T.max()
    rng = np.random.default_rng(SEED)
    nullA = {e: np.zeros((NB, K)) for e in ERAS}
    nullB = {e: np.zeros((NB, len(reg))) for e in ERAS}
    for e in ERAS:
        Em, Ef = EM[e], EF[e]
        cache = {}
        D_m = decision_mask(Em["d"], "M")
        pos = np.nonzero(D_m)[0]
        FL = np.stack([detector(Em, det)[pos] for det in DETS])
        for b in range(NB):
            jm = int(rng.integers(MIN_SHIFT, len(Em["d"]) - MIN_SHIFT + 1))
            jf = int(rng.integers(MIN_SHIFT, len(Ef["d"]) - MIN_SHIFT + 1))
            for ci, s in enumerate(specs):
                E = Em if s["kind"] == "mkt" else Ef
                j = jm if s["kind"] == "mkt" else jf
                nullA[e][b, ci] = dS_only(s, E, np.roll(H[(e, s["id"])], j, axis=0), COST6)
            newidx = permute_blocks(len(pos), rng)
            flags = np.zeros((4, len(Em["d"])), dtype=bool)
            flags[:, pos] = FL[:, newidx]
            for k, ci in enumerate(reg):
                s = specs[ci]
                dv = np.where(flags[DETS.index(s["det"])], s["L"], 1.0)[:, None]
                Hp = held_from(D_m, dv)
                nullB[e][b, k] = dS_only(s, Em, Hp, COST6)
        print("null done", e, flush=True)
    TA = np.min(np.stack([nullA[e] for e in ERAS]), axis=0)
    MA = TA.max(axis=1)
    pA = np.array([(MA >= T[ci]).mean() for ci in range(K)])
    p_fam = float((MA >= M_obs).mean())
    TB = np.min(np.stack([nullB[e] for e in ERAS]), axis=0)
    MB = TB.max(axis=1)
    pB = np.array([(MB >= T[ci]).mean() for ci in reg])
    holmA, holmB = holm(pA), holm(pB)
    res = dict(M_obs=float(M_obs), p_fam=p_fam, cells=[])
    for ci, s in enumerate(specs):
        row = dict(id=s["id"], fam=s["fam"], T=float(T[ci]), pA=float(pA[ci]), holmA=float(holmA[ci]))
        if ci in reg:
            k = reg.index(ci)
            row.update(pB=float(pB[k]), holmB=float(holmB[k]))
        row["eras"] = {e: obs[(e, s["id"])] for e in ERAS}
        row["cost12"] = {e: dict(dS=d12[(e, s["id"])]["dS"], dC=d12[(e, s["id"])]["dC"]) for e in ERAS}
        res["cells"].append(row)
    with open(os.path.join(OUT, "z73_results.json"), "w") as fh:
        json.dump(res, fh, indent=1, default=float)
    print("M_obs", M_obs, "p_fam", p_fam)
    for row in res["cells"]:
        print(row["id"], round(row["T"], 4), row["pA"], round(row["holmA"], 4), row.get("pB"))


if __name__ == "__main__":
    sys.exit(main())
