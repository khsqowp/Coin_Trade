"""T2 grid v2: families, parameter sets, per-cell DEV evaluation, and finalist-only checks.

Cell stage: HAC t, Holm over all cells. Finalist stage (top DEV passers only): day-block bootstrap and
whole-day exposure-shift timing test. Every signal uses data through bar close."""
from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

from t2_core import (ANNUAL_MIN, bar_returns_full, block_bootstrap_p, daily_days, features, holm, roll_mean,
                     roll_std, shift, stats, timing_days)

SYMS = 6
LB = [60 * k for k in (1, 2, 3, 4, 6, 8, 12, 16, 24, 36, 48, 72, 96, 120, 168)]  # 1h..7d in 1m bars
LB_TREND = [60 * k for k in range(1, 169)]  # dense 1h steps up to 7d for trend family A
LEVERAGE = (0.5, 1.0, 2.0, 3.0)
SMOOTH = (1, 15, 60, 240)  # causal trailing mean of the signal (minimum-hold proxy)
SUBSETS = [(i,) for i in range(SYMS)] + list(itertools.combinations(range(SYMS), 2)) + [tuple(range(SYMS))]
MODES = ("long", "ls")


def lagdiff(x, n):
    return x - shift(x, n)


def _sign0(x):
    return np.nan_to_num(np.sign(x))


def _clean(s):
    return np.nan_to_num(s, nan=0.0)


def sig_trend(f, lb, mode):
    s = _sign0(lagdiff(f["lc"], lb))
    return np.maximum(s, 0) if mode == "long" else s


def sig_dual(f, l1, l2, mode):
    a, b = _sign0(lagdiff(f["lc"], l1)), _sign0(lagdiff(f["lc"], l2))
    s = np.where((a > 0) & (b > 0), 1.0, np.where((a < 0) & (b < 0), -1.0, 0.0))
    return np.maximum(s, 0) if mode == "long" else s


def sig_donch(f, n, vw, tv):
    c = f["c"]
    hi = pd.DataFrame(c).rolling(n).max().shift(1).to_numpy()
    lo = pd.DataFrame(c).rolling(n).min().shift(1).to_numpy()
    st = np.where(c > hi, 1.0, np.where(c < lo, -1.0, np.nan))
    state = pd.DataFrame(st).ffill().fillna(0.0).to_numpy()
    vol = roll_std(f["r1"], vw) * np.sqrt(ANNUAL_MIN)
    scale = np.clip(np.divide(tv, vol, out=np.zeros_like(vol), where=vol > 0), 0, 1)
    return _clean(scale) * state


def sig_carry(f, fw, thr, mode):
    m = roll_mean(f["fund"], fw)
    s = _clean(np.where(np.abs(m) > thr, -np.sign(m), 0.0))
    if mode == "contra_trend":  # crowded side is faded only when the 1-day trend already turned
        tr = _sign0(lagdiff(f["lc"], 1440))
        s = np.where(np.sign(tr) == np.sign(s), s, 0.0)
    return s


def sig_xs(f, lb, k, mode):
    m = lagdiff(f["lc"], lb)
    valid = np.isfinite(m).all(1)
    rank = np.argsort(np.argsort(-np.nan_to_num(m, nan=0.0), axis=1), axis=1)
    top = (rank < k).astype(float)
    bot = (rank >= SYMS - k).astype(float)
    s = top / k - (bot / k if mode == "ls" else 0.0)
    return np.where(valid[:, None], s, 0.0)


def sig_regime(f, n, thr, lb):
    c, lc = f["c"], f["lc"]
    dc = np.abs(np.vstack([np.zeros((1, c.shape[1])), np.diff(c, axis=0)]))
    path = n * roll_mean(dc, n)
    er = np.divide(np.abs(c - shift(c, n)), path, out=np.zeros_like(c), where=path > 0)
    z = (lc - roll_mean(lc, n)) / roll_std(lc, n)
    mr = -np.clip(_clean(z), -2, 2) / 2
    tr = _sign0(lagdiff(lc, lb))
    return np.where(er > thr, tr, _clean(mr))


def groups():
    """Enumerate (family, params, smoothing) in deterministic order."""
    out = []
    for lb, mode, h in itertools.product(LB_TREND, MODES, SMOOTH):
        out.append(dict(fam="A_trend", p=dict(lb=lb, mode=mode), h=h, subsets="ts"))
    for (a, b), mode, h in itertools.product(itertools.combinations(LB, 2), MODES, SMOOTH):
        out.append(dict(fam="A2_dual", p=dict(l1=a, l2=b, mode=mode), h=h, subsets="ts"))
    for n, vw, tv in itertools.product((60, 120, 240, 480, 960, 1440, 2880, 4320), (30, 60, 120, 240, 480, 1440),
                                       (0.3, 0.5, 0.8, 1.2)):
        for h in SMOOTH:
            out.append(dict(fam="C_donch_vt", p=dict(n=n, vw=vw, tv=tv), h=h, subsets="ts"))
    for fw, thr, mode in itertools.product((480, 960, 1440, 2880, 4320, 8640),
                                           (5e-5, 1e-4, 2e-4, 4e-4, 8e-4, 1.6e-3),
                                           ("contra", "contra_trend")):
        for h in SMOOTH:
            out.append(dict(fam="D_carry", p=dict(fw=fw, thr=thr, mode=mode), h=h, subsets="ts"))
    for lb, k, mode in itertools.product(LB, (1, 2, 3), MODES):
        for h in SMOOTH:
            out.append(dict(fam="E_xs", p=dict(lb=lb, k=k, mode=mode), h=h, subsets="basket"))
    for n, thr, lb in itertools.product((60, 120, 240, 480, 960, 1440, 2880, 4320), (0.2, 0.3, 0.4, 0.5, 0.6),
                                        (120, 360, 720, 1440, 2880, 4320, 8640, 10080)):
        for h in SMOOTH:
            out.append(dict(fam="F_regime", p=dict(n=n, thr=thr, lb=lb), h=h, subsets="ts"))
    return out


def unit_signal(f, g):
    p, fam = g["p"], g["fam"]
    if fam == "A_trend":
        s = sig_trend(f, p["lb"], p["mode"])
    elif fam == "A2_dual":
        s = sig_dual(f, p["l1"], p["l2"], p["mode"])
    elif fam == "C_donch_vt":
        s = sig_donch(f, p["n"], p["vw"], p["tv"])
    elif fam == "D_carry":
        s = sig_carry(f, p["fw"], p["thr"], p["mode"])
    elif fam == "E_xs":
        s = sig_xs(f, p["lb"], p["k"], p["mode"])
    elif fam == "F_regime":
        s = sig_regime(f, p["n"], p["thr"], p["lb"])
    else:
        raise ValueError(fam)
    s = _clean(s)
    if g["h"] > 1:
        s = _clean(roll_mean(s, g["h"]))
    return s


def mask_for(subset):
    m = np.zeros(SYMS)
    m[list(subset)] = 1.0
    return m


def subsets_for(g):
    return SUBSETS if g["subsets"] == "ts" else [tuple(range(SYMS))]


def cell_weights(s_unit, L, subset):
    return L * s_unit * mask_for(subset)[None, :]


def cell_eval(segs, sig, L, subset):
    """Pooled daily excess inputs for one cell across continuous segments (complete UTC days only)."""
    sd_parts, bd_parts, trades, liq = [], [], 0, 0
    for sg, s in zip(segs, sig):
        w = cell_weights(s, L, subset)
        r, lq = bar_returns_full(w, sg["panel"])
        sd_parts.append(daily_days(r, sg["offsets"]))
        bd_parts.append(sg["bench"])
        trades += int(np.count_nonzero(np.diff(w, axis=0)))
        liq += lq
    return np.concatenate(sd_parts), np.concatenate(bd_parts), trades, liq


def run_group(segs, g):
    """All (leverage, subset) cells of one group over the DEV continuous segments."""
    sig = [unit_signal(features(sg["panel"]), g) for sg in segs]
    rows = []
    for L, subset in itertools.product(LEVERAGE, subsets_for(g)):
        sd, bd, trades, liq = cell_eval(segs, sig, L, subset)
        row = dict(fam=g["fam"], params=g["p"], h=g["h"], L=L, subset=subset)
        row.update(stats(sd, bd))
        row.update(trades=trades, liq_events=liq)
        rows.append(row)
    return rows


def finalist_checks(segs, g, L, subset):
    """Finalist-only: block-bootstrap p on pooled complete days and day-level exposure-shift timing p."""
    sig = [unit_signal(features(sg["panel"]), g) for sg in segs]
    sd, bd, _, _ = cell_eval(segs, sig, L, subset)
    days = []
    for sg, s in zip(segs, sig):
        w = cell_weights(s, L, subset)
        for o in sg["offsets"]:
            days.append((_day_slice(sg["panel"], o), w[o:o + 1440]))
    return dict(boot_p=block_bootstrap_p(sd, bd), timing_p=timing_days(days, _bench_flat(segs)))


def _day_slice(p, o):
    from t2_core import MIN_PER_DAY
    return {k: p[k][o:o + MIN_PER_DAY] for k in ("ts", "open", "close", "spot_close", "funding")} | {
        "symbols": p["symbols"]}


def _bench_flat(segs):
    return np.concatenate([sg["bench"] for sg in segs])


def cell_count():
    total = 0
    for g in groups():
        total += len(LEVERAGE) * len(subsets_for(g))
    return total


def cell_verdicts(rows):
    """Cell stage: Holm across all cells on HAC p, plus prereg filters. Passing here is NOT a verdict."""
    p = np.array([r["p_norm"] for r in rows], dtype=float)
    adj = holm(p)
    out = []
    for r, a in zip(rows, adj):
        ok = (a <= 0.05 and r["capture_up"] >= 1.0 and r["trades"] >= 30
              and r["max_dd"] <= 0.40 and r["excess_mean"] > 0)
        out.append(dict(holm_p=float(a), pass_cell=bool(ok)))
    return out
