"""Z74 runner: volatility-scaled overlay on the Z69/Z70 replicated industry-momentum cells.
Spec: z74_prereg.md (commit bc3d841). Loaders, cell grammar, simulator and benchmark convention come from z67-z70 unchanged."""
from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("FF_FILE", "/home/noroot/CODE/Coin_Trade/trading_data/external/french/ff_z67_20261215/F-F_Research_Data_Factors_daily.csv")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import z67_run as z  # noqa: E402
import z68_run as z68  # noqa: E402
import z69_run as z69  # noqa: E402
import z70_run as z70  # noqa: E402

TAU = 0.10
SFIN = 0.01 / 252.0
VARS = (("V1", 63, 1.0), ("V2", 63, 1.5), ("V3", 126, 1.0), ("V4", 126, 1.5))
VNAMES = ("V0",) + tuple(v[0] for v in VARS)
NV = len(VNAMES)
NCELL = len(z70.PREREG_CELLS)
SEED = 20261274  # seed chosen after prereg commit; disclosed in report
OUT = z.TD / "z74_out"
GATE = ("U0-E1", "U0-E2", "U0-E3", "U2-E1", "U2-E2")
REPORT_ONLY = ("U1-EA", "U1-EB")
COSTS = {"U0-E1": (z68.COST6, z68.COST12), "U0-E2": (z68.COST6, z68.COST12), "U0-E3": (z68.COST6, z68.COST12),
         "U1-EA": (z68.COST6, z68.COST12), "U1-EB": (z68.COST6, z68.COST12),
         "U2-E1": (z70.COST_BASE, z70.COST_STRESS), "U2-E2": (z70.COST_BASE, z70.COST_STRESS)}
WINDOWS = {
    "U0-E1": [("B1", "1929-09-01", "1932-07-31")],
    "U0-E2": [("B2", "1973-01-01", "1974-12-31")],
    "U0-E3": [("B3", "2000-03-01", "2002-10-31"), ("B4", "2007-10-01", "2009-03-31")],
    "U1-EA": [("B2", "1973-01-01", "1974-12-31")],
    "U1-EB": [("B3", "2000-03-01", "2002-10-31"), ("B4", "2007-10-01", "2009-03-31")],
    "U2-E1": [("ETF_2000_02", "2000-03-01", "2002-10-31"), ("ETF_2007_08", "2007-10-01", "2009-03-31")],
    "U2-E2": [("ETF_2007_08", "2007-10-01", "2009-03-31")],
}


def roll_sd_prior(r, L):
    """Sample sd (ddof 1) of r[t-L..t-1] at each row t; NaN for t < L. Prior rows only."""
    T = r.shape[-1]
    zero = np.zeros(r.shape[:-1] + (1,))
    c1 = np.concatenate([zero, np.cumsum(r, axis=-1)], axis=-1)
    c2 = np.concatenate([zero, np.cumsum(r * r, axis=-1)], axis=-1)
    t = np.arange(L, T)
    s1 = c1[..., t] - c1[..., t - L]
    s2 = c2[..., t] - c2[..., t - L]
    out = np.full(r.shape, np.nan)
    out[..., L:] = np.sqrt(np.maximum((s2 - s1 * s1 / L) / (L - 1), 0.0))
    return out


def multiplier(sd, cap):
    """min(cap, tau / annualised sd); NaN (warm-up) gives 1; sd 0 gives cap."""
    with np.errstate(divide="ignore", invalid="ignore"):
        m = np.minimum(cap, TAU / (np.sqrt(252.0) * sd))
    return np.where(np.isnan(sd), 1.0, m)


def overlay(r, ex, rf, cost, L, cap, sd=None):
    """Vol-scaled cell path. r, ex: n x T base net return and risky exposure; rf: T. Returns (r_v, E, turnover)."""
    if sd is None:
        sd = roll_sd_prior(r, L)
    mult = multiplier(sd, cap)
    prev = np.concatenate([np.ones(mult.shape[:-1] + (1,)), mult[..., :-1]], axis=-1)
    dm = np.abs(mult - prev)
    E = mult * ex
    rv = rf + mult * (r - rf) - np.maximum(E - 1.0, 0.0) * SFIN - cost * ex * dm
    return rv, E, ex * dm


def variant_paths(r, ex, rf, cost):
    """Stack control (V0) and the four candidates. Each output is NV x n x T."""
    rv, E, TU = [r], [ex], [np.zeros_like(ex)]
    for _, L, cap in VARS:
        a, b, c = overlay(r, ex, rf, cost, L, cap)
        rv.append(a)
        E.append(b)
        TU.append(c)
    return np.stack(rv), np.stack(E), np.stack(TU)


def bench(Amk, sig, ebar, cost):
    """Exposure-matched constant market/cash mix (Z68 engine convention) per row of ebar, minus RF financing above 1."""
    TWb = np.repeat(np.stack([ebar, 1.0 - ebar], axis=1)[None], len(sig), axis=0)
    rb, _ = z68.simulate_x(Amk, TWb, sig, cost)
    return rb - np.maximum(ebar - 1.0, 0.0)[:, None] * SFIN


def core(X, TW, cost, vol):
    n = TW.shape[1]
    r, ex = z68.simulate_x(X["A"], TW, X["sig"], cost)
    rv, E, TU = variant_paths(r, ex, X["f"], cost)
    flat = rv.reshape(NV * n, -1)
    rb = bench(X["Amk"], X["sig"], E.mean(axis=-1).reshape(-1), cost)
    m, f = X["m"], X["f"]
    ps, pb = z.perf(flat, m, f), z.perf(rb, m, f)
    out = {"dS": (ps["sharpe"] - pb["sharpe"]).reshape(NV, n), "dC": (ps["calmar"] - pb["calmar"]).reshape(NV, n)}
    if vol:
        ev = np.minimum(1.0, flat.std(axis=-1, ddof=1) / m.std(ddof=1))
        rvb = bench(X["Amk"], X["sig"], ev, cost)
        out["dSv"] = (ps["sharpe"] - z.perf(rvb, m, f)["sharpe"]).reshape(NV, n)
    return out, flat, rb, TU, ps, pb


def evaluate(X, cost, vol=True):
    out, flat, rb, TU, ps, _ = core(X, X["TW"], cost, vol)
    n, m, f, dates = X["TW"].shape[1], X["m"], X["f"], X["dates"]
    _, traded = z.simulate(X["A"], X["TW"], X["sig"], cost)
    turn = traded[None] / len(m) * 252 + TU.sum(axis=-1) / len(m) * 252
    out["uc"], out["dc"], out["turn"] = ps["uc"].reshape(NV, n), ps["dc"].reshape(NV, n), turn
    out["DR"] = {}
    for label, lo, hi in X["win"]:
        mask = np.asarray((dates >= pd.Timestamp(lo)) & (dates <= pd.Timestamp(hi)))
        if mask.sum() == 0:
            continue
        out["DR"][label] = ((z.mdd_of(flat[:, mask]) - z.mdd_of(rb[:, mask])) * 100.0).reshape(NV, n)
    return out


def null_block(X, cost, B, rng):
    """Circular shift of the base target sequence (Z68 null_shift); returns B x C x NV dS."""
    K, C = X["TW"].shape[0], X["TW"].shape[1]
    out = np.empty((B, C, NV))
    for b0 in range(0, B, z68.CHUNK):
        nn = min(z68.CHUNK, B - b0)
        js = rng.integers(z68.MIN_SHIFT, K - z68.MIN_SHIFT, size=nn)
        o, _, _, _, _, _ = core(X, z68.rot_targets(X["TW"], js), cost, False)
        out[b0: b0 + nn] = o["dS"].reshape(NV, nn, C).transpose(1, 2, 0)
    return out


def make_unit(d, rm, rf, R, sig, TW, win):
    s0 = int(sig[0])
    return {"A": np.column_stack([R, rf]), "Amk": np.column_stack([rm, rf]), "sig": sig, "TW": TW,
            "m": rm[s0 + 1:], "f": rf[s0 + 1:], "dates": d[s0 + 1:], "win": win}


def build_units():
    units = {}
    panel0, cols0 = z.load_panel()
    for key in ("E1", "E2", "E3"):
        lo, hi = z.ERAS[key]
        p = panel0[(panel0.index >= lo) & (panel0.index <= hi)]
        d, rm, rf, R = p.index, p["rm"].to_numpy(), p["rf"].to_numpy(), p[cols0].to_numpy()
        sig = z.month_end_idx(d)
        SW, E, F = z.targets(rm, rf, R, sig)
        TW = z.cell_targets(SW, E, F, z70.D11, z70.C11, z70.S11, z70.V11)
        units["U0-" + key] = make_unit(d, rm, rf, R, sig, TW, WINDOWS["U0-" + key])
    panel1, cols1 = z69.load_panel49()
    for key, (lo, hi, _) in z69.ERA_U.items():
        p = panel1[(panel1.index >= lo) & (panel1.index <= hi)]
        d, rm, rf, R = p.index, p["rm"].to_numpy(), p["rf"].to_numpy(), p[cols1].to_numpy()
        sig = z.month_end_idx(d)
        SW, E, F = z69.targets_k(rm, rf, R, sig, z69.KS_PROP)
        TW = z.cell_targets(SW, E, F, z70.D11, z70.C11, z70.S11, z70.V11)
        units["U1-" + key] = make_unit(d, rm, rf, R, sig, TW, WINDOWS["U1-" + key])
    px = z70.load_prices()
    PX, D, R2, rm2, rf2, F2 = z70.build(px)
    sig_all = z70.decisions(D)
    SW, E, F = z70.targets(R2, F2, sig_all)
    TW2 = z.cell_targets(SW, E, F, z70.D11, z70.C11, z70.S11, z70.V11)
    e1 = z70.era_cut(D)
    for key in ("E1", "E2"):
        rows, msk, sig = z70.era_inputs(key, sig_all, e1)
        units["U2-" + key] = make_unit(D[rows], rm2[rows], rf2[rows], R2[rows], sig, TW2[msk], WINDOWS["U2-" + key])
    return units


def reconcile(obs):
    r68 = json.loads((z68.OUT / "z68_result.json").read_text())
    r69 = json.loads((z69.OUT / "z69_result.json").read_text())["prop"]
    r70 = json.loads((z70.OUT / "z70_result.json").read_text())
    ref = {"U0-E1": (r68["eras"]["E1"]["dS6"], z.CELL_NAMES), "U0-E2": (r68["eras"]["E2"]["dS6"], z.CELL_NAMES),
           "U0-E3": (r68["eras"]["E3"]["dS6"], z.CELL_NAMES), "U1-EA": (r69["eras"]["EA"]["dS6"], z69.PREREG_CELLS),
           "U1-EB": (r69["eras"]["EB"]["dS6"], z69.PREREG_CELLS), "U2-E1": (r70["eras"]["E1"]["dS"], z70.PREREG_CELLS),
           "U2-E2": (r70["eras"]["E2"]["dS"], z70.PREREG_CELLS)}
    worst = 0.0
    for name, (vals, names) in ref.items():
        ref_vals = np.array([vals[names.index(c)] for c in z70.PREREG_CELLS])
        worst = max(worst, float(np.abs(obs[name]["base"]["dS"][0] - ref_vals).max()))
    if worst > 1e-9:
        raise SystemExit("reconciliation failed, max abs diff " + repr(worst))
    return worst


def gate_stats(obs, nulls):
    G = GATE
    Tobs = np.stack([obs[u]["base"]["dS"] for u in G]).min(axis=0)
    Tn = np.min(np.stack([nulls[u] for u in G]), axis=0)
    M = Tn[:, :, 1:].reshape(Tn.shape[0], -1).max(axis=1)
    p_fam = float((M >= Tobs[1:].max()).mean())
    p = np.array([[float((M >= Tobs[v, c]).mean()) for c in range(NCELL)] for v in range(1, NV)])
    holm = z.holm_adjust(p.reshape(-1)).reshape(p.shape)
    M0 = Tn[:, :, 0].max(axis=1)
    p0 = [float((M0 >= Tobs[0, c]).mean()) for c in range(NCELL)]
    base_all = lambda key: np.stack([obs[u]["base"][key] for u in G])
    s1 = np.all((base_all("dS") > 0) & (base_all("dC") > 0), axis=0)[1:]
    s1b = np.all(base_all("dSv") > 0, axis=0)[1:]
    s3 = holm < 0.05
    stress_all = lambda key: np.stack([obs[u]["stress"][key] for u in G])
    s4 = np.all((stress_all("dS") > 0) & (stress_all("dC") > 0), axis=0)[1:]
    rep = s1 & s1b & s3 & s4
    if p_fam < 0.05 and rep.any():
        verdict = "REPAIRED"
    elif p_fam >= 0.5 or not (s1 & s1b).any():
        verdict = "CONTRADICTED"
    else:
        verdict = "NOT REPAIRED"
    names = [c + "|" + VNAMES[v] for v in range(1, NV) for c in z70.PREREG_CELLS]
    return {"p_family": p_fam, "p_control_by_cell": p0, "p_cand": p.reshape(-1).tolist(),
            "holm_cand": holm.reshape(-1).tolist(), "names": names,
            "S1": s1.reshape(-1).tolist(), "S1b": s1b.reshape(-1).tolist(), "S3": s3.reshape(-1).tolist(),
            "S4": s4.reshape(-1).tolist(), "replicated": rep.reshape(-1).tolist(),
            "counts": {"S1": int(s1.sum()), "S1b": int(s1b.sum()), "S3": int(s3.sum()), "S4": int(s4.sum()),
                       "replicated": int(rep.sum())},
            "cum_p_min": [min(1.0, float(p.min()) * d) for d in (4327751, 5205418)],
            "M_obs": float(Tobs[1:].max()), "verdict": verdict}


def run(B):
    units = build_units()
    obs, nulls = {}, {}
    for i, name in enumerate(GATE + REPORT_ONLY):
        X = units[name]
        cb, cs = COSTS[name]
        obs[name] = {"base": evaluate(X, cb, True), "stress": evaluate(X, cs, False)}
        if name in GATE:
            nulls[name] = null_block(X, cb, B, np.random.default_rng(SEED + i))
        print(name, "days", len(X["m"]), "K", len(X["sig"]), "done", flush=True)
    worst = reconcile(obs)
    print("reconciliation max abs diff", worst, flush=True)
    stats = gate_stats(obs, nulls)
    gap3 = {u: int(np.min(units[u]["sig"][3:] - units[u]["sig"][:-3])) for u in units}; print("min 3-decision gap in rows", gap3, flush=True)
    res = {"B": B, "seed": SEED, "reconcile_max_abs": worst, "stats": stats,
           "units": {u: {"base": obs[u]["base"], "stress": obs[u]["stress"], "n_eval": len(units[u]["m"])} for u in obs}}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "z74_result.json").write_text(json.dumps(res, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
    print("verdict", stats["verdict"], "p_family", stats["p_family"], "counts", stats["counts"], flush=True)


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 2000)
