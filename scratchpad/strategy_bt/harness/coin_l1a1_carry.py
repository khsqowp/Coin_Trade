"""A1 carry sleeve screen (reuse range E2 2020-11-01..2023-10-31). Prereg: PREREG_COIN_L1_A1_20261222.md.
Writes $TRADING_DATA_DIR/L1A1_carry_20261222.json and prints a table. Run once; no tuning.
"""
import json
import os
import sys

import numpy as np

import coin_l1_core as C


def block_boot_p(x, seed, B, block):
    """One-sided p = share of cluster-block bootstrap means <= 0 (blocks of `block` consecutive days)."""
    rng = np.random.default_rng(seed)
    T = len(x)
    nb = int(np.ceil(T / block))
    starts = rng.integers(0, T - block + 1, (B, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(B, -1)[:, :T]
    return float(np.mean(x[idx].mean(axis=1) <= 0))

CUTOFF = np.datetime64("2023-10-31")
E2 = np.datetime64("2020-11-01")
BANDS = (0.05, 0.10)
FUND_MIN = 0.0001
TIME_BLOCK = 60
COST = 0.0006


def load_pair(path):
    z = np.load(path, allow_pickle=True)
    um_d = z["um_index_ms"].astype("int64").astype("datetime64[ms]").astype("datetime64[D]")
    sp_d = z["spot_index_ms"].astype("int64").astype("datetime64[ms]").astype("datetime64[D]")
    um_syms = [str(s) for s in z["um_symbols"]]
    sp_syms = [str(s) for s in z["spot_symbols"]]
    m = (um_d >= E2) & (um_d <= CUTOFF)
    dates = um_d[m]
    perp = z["um_closes"][m][:, um_syms.index("BTCUSDT")]
    # um_funding has one row fewer than um_index (the last row is the 2023-11-01 settlement row): align by date
    nf = z["um_funding"].shape[0]
    fund_all = np.full(len(um_d), np.nan)
    fund_all[:nf] = z["um_funding"][:, um_syms.index("BTCUSDT")]
    fund = fund_all[m]
    assert np.isfinite(fund).all(), "funding missing inside E2"
    # spot aligned to the same dates; the spot series must start before E2 for SMA200 warm-up
    spot_all = z["spot_closes"][:, sp_syms.index("BTCUSDT")]
    pos = np.searchsorted(sp_d, dates)
    assert np.all(sp_d[pos] == dates), "spot dates not aligned"
    spot = spot_all[pos]
    # 200-day SMA needs history: use full spot series up to each date
    sma_full = C.sma(spot_all, 200)
    sma = sma_full[pos]
    assert np.isfinite(sma).all(), "SMA200 not available inside E2"
    # regime labels from full spot series (prereg section 1)
    lab_full = C.labels(spot_all)
    lab = lab_full[pos]
    return {"dates": dates, "perp": perp, "fund": fund, "spot": spot, "sma": sma, "lab": lab}


def cell(D, band, stress=False):
    spot, perp, fund, sma = D["spot"], D["perp"], D["fund"], D["sma"]
    T = len(spot)
    dev = np.abs(spot / sma - 1)
    f30 = C.roll_mean(fund, 30)
    active = (dev < band) & (f30 > FUND_MIN) & np.isfinite(f30)
    w = active.astype(float)
    delay = 2 if stress else 1
    c = 2 * (2 * COST if stress else COST)  # two legs
    wk = np.zeros(T)
    wk[delay:] = w[:T - delay]  # position on day k
    basis = np.zeros(T)
    basis[1:] = (spot[1:] / spot[:-1] - 1) - (perp[1:] / perp[:-1] - 1)
    gross = wk * (basis + fund)
    wprev = np.concatenate([[0.0], wk[:-1]])
    cost = c * np.abs(wk - wprev)
    net = gross - cost
    net[0] = 0.0
    return net, wk


def sample_block_p(x, seed=20261222, B=2000):
    return block_boot_p(x, seed=seed, B=B, block=TIME_BLOCK)


def summarize(D, band):
    net, wk = cell(D, band)
    net_s, _ = cell(D, band, stress=True)
    lab = D["lab"]
    lp = np.concatenate([["warm"], lab[:-1]])  # day-k label from decision day k-1
    side, bear, bull = lp == "side", lp == "bear", lp == "bull"
    trades = np.abs(np.diff(np.concatenate([[0.0], wk]))) >= 0.5
    years = len(net) / 365.25
    return {
        "band": band, "n": int(len(net)),
        "mean_net": float(net.mean()), "sd_net": float(net.std(ddof=1)),
        "ann_net_simple": float(net.mean() * 365.25),
        "p_mean_gt0": sample_block_p(net),
        "sum_net_side": float(net[side].sum()), "sum_net_bear": float(net[bear].sum()),
        "sum_net_bull": float(net[bull].sum()),
        "mean_net_bull": float(net[bull].mean()), "mean_net_side": float(net[side].mean()), "mean_net_bear": float(net[bear].mean()),
        "side_trades_per_yr": float((trades & side).sum() / years),
        "active_frac_bull": float(wk[bull].mean()), "active_frac_side": float(wk[side].mean()), "active_frac_bear": float(wk[bear].mean()),
        "stress_mean_net": float(net_s.mean()),
        "n_active_days": int(wk.sum()),
    }


def main():
    path = os.path.join(os.environ["TRADING_DATA_DIR"], "d1_daily_panels_20261206.npz")
    D = load_pair(path)
    rows = [summarize(D, b) for b in BANDS]
    # Holm over the 2 primary p-values
    p = np.array([r["p_mean_gt0"] for r in rows])
    adj = C.holm(p)
    for r, a in zip(rows, adj):
        r["p_holm"] = float(a)
        g1 = a <= 0.05
        g2 = r["sum_net_side"] > 0 and r["side_trades_per_yr"] <= 12
        g3 = r["sum_net_bear"] >= 0
        g4 = r["stress_mean_net"] > 0
        r.update({"G1": bool(g1), "G2": bool(g2), "G3": bool(g3), "G4": bool(g4), "PASS": bool(g1 and g2 and g3 and g4),
                  "sd_gate_ok": bool(r["sd_net"] <= 0.002)})
    btc_bh = float(D["spot"][-1] / D["spot"][0] - 1)
    out = {"prereg": "PREREG_COIN_L1_A1_20261222.md", "window": [str(D["dates"][0]), str(D["dates"][-1])],
           "btc_spot_total_return_E2": btc_bh, "cells": rows,
           "round_pass": bool(any(r["PASS"] for r in rows)),
           "sd_gate_all_ok": bool(all(r["sd_gate_ok"] for r in rows))}
    path_out = os.path.join(os.environ["TRADING_DATA_DIR"], "L1A1_carry_20261222.json")
    with open(path_out, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
