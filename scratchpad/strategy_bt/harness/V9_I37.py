"""V9 candidate I37-05 (NEWI-37 breakout 25 / exit 10, frozen rule) on the Binance UM archive.

Frozen signal and simulator functions are imported read-only from i_crypto_lane_p_r2.
Stages:
  parity : rebuild training span 2020-11-01..2023-11-06, gate on reported base net (25 percent).
  window : only if parity.json status is PASS; 2023-11-01..2026-11-30, run once.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for _p in (HERE.parent / "orderblock_loop", HERE.parent / "aws_sprint", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import i_crypto_lane_p_r2 as L  # frozen NEWI-37 signal and simulator, read-only

ROOT = Path("/home/noroot/CODE/Coin_Trade/trading_data")
EXT = ROOT / "external" / "crypto"
OUT = ROOT / "cache" / "v9_20261223" / "I37"
HOUR = 3_600_000
DAY = 86_400_000
START = pd.Timestamp("2020-11-01", tz="UTC")
TRAIN_FINAL = pd.Timestamp("2023-11-06", tz="UTC")  # training LAST_OPEN, as frozen
WIN_START = pd.Timestamp("2023-11-01", tz="UTC")
WIN_FINAL = pd.Timestamp("2026-11-30", tz="UTC")
REPORTED_NET = 1.9469652682792917  # registry I37-05 base net_return, newi37_03_train_server_20261206.json
REPORTED_TRADES = 181
BREAK, EXIT_D = 25, 10
SYMS = list(L.UM_SYMBOLS)
BTC_I = L.BTC_IDX
ALT_I = list(L.ALT_INDICES)
SCEN = {"base": (0.0006, 1), "cost_2x": (0.0012, 1), "delay_1bar": (0.0006, 2), "cost_2x_delay": (0.0012, 2)}
NULL_DRAWS, NULL_SEED = 1000, 202612231
PERIODS = {
    "P1_2023-11..2024-10": (pd.Timestamp("2023-11-01", tz="UTC"), pd.Timestamp("2024-10-31", tz="UTC")),
    "P2_2024-11..2025-10": (pd.Timestamp("2024-11-01", tz="UTC"), pd.Timestamp("2025-10-31", tz="UTC")),
    "P3_2025-11..2026-11": (pd.Timestamp("2025-11-01", tz="UTC"), pd.Timestamp("2026-11-30", tz="UTC")),
}


def ms(ts) -> int:
    return int(pd.Timestamp(ts).value // 1_000_000)


def pos(ts) -> int:
    return (ms(ts) - ms(START)) // DAY


def _zip_frame(path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as f:
            raw = pd.read_csv(f, header=None, dtype=str)
    raw = raw[pd.to_numeric(raw[0], errors="coerce").notna()].astype(float)
    if len(raw) and raw[0].max() > 1e14:  # microsecond stamps
        raw[0] = raw[0] // 1000
    raw[0] = raw[0].astype("int64")
    return raw


def _monthly(folder: str, pattern: str) -> pd.DataFrame:
    files = sorted((EXT / folder).glob(pattern))
    if not files:
        raise SystemExit(f"no files: {folder} {pattern}")
    return pd.concat([_zip_frame(p) for p in files], ignore_index=True)


def build_panel() -> dict:
    days = np.arange(ms(START), ms(WIN_FINAL) + 1, DAY)
    n, m = len(days), len(SYMS)
    O, Hi, Lo, C = (np.empty((n, m)) for _ in range(4))
    ST = np.zeros((n, 3, m))
    for j, sym in enumerate(SYMS):
        k = _monthly("binance_um_klines_1d_all/zip", f"{sym}-1d-*.zip")
        k = k.drop_duplicates(0).set_index(0).sort_index().reindex(days)
        if k[[1, 2, 3, 4]].isna().to_numpy().any():
            raise SystemExit(f"daily gap {sym}")
        O[:, j], Hi[:, j], Lo[:, j], C[:, j] = k[1].to_numpy(), k[2].to_numpy(), k[3].to_numpy(), k[4].to_numpy()
        hc = _monthly("binance_um_v8/1h", f"{sym}-1h-*.zip")
        hc = hc.drop_duplicates(0).set_index(0)[4].sort_index()
        fu = _monthly("binance_um_funding_all/zip", f"{sym}-fundingRate-*.zip")
        if not (fu[1] == 8).all():
            raise SystemExit(f"funding interval {sym}")
        fu_t = (fu[0] // 60_000 * 60_000).astype("int64")
        rate = pd.Series(fu[2].to_numpy(), index=fu_t.to_numpy()).sort_index()
        rate = rate[~rate.index.duplicated()]
        for kk in range(3):  # 00/08/16 UTC settlements; mark = close of the 1h bar ending at settlement
            T = days + kk * 8 * HOUR
            req = (T > ms(START)) & (T <= ms(WIN_FINAL))
            r = rate.reindex(T[req]).to_numpy(dtype=float)
            mk = hc.reindex(T[req] - HOUR).to_numpy(dtype=float)
            if not (np.isfinite(r).all() and np.isfinite(mk).all() and (np.abs(r) < 1).all()):
                raise SystemExit(f"funding/mark gap {sym} step {kk}")
            ST[req, kk, j] = r * mk
    dates = pd.DatetimeIndex(pd.to_datetime(days, unit="ms", utc=True))
    return {"O": O, "H": Hi, "L": Lo, "C": C, "ST": ST, "dates": dates}


def btc_2022(P) -> float:
    return float(P["C"][pos("2022-12-31"), BTC_I] / P["O"][pos("2022-01-01"), BTC_I] - 1.0)


def run_path(P, s: int, f: int, fee: float, lag: int, sig):
    ex, en, be = sig
    o = P["O"][s:f + 1]
    c = P["C"][s:f + 1].copy()
    c[-1] = o[-1]  # frozen convention: final close equals final open
    st = P["ST"][s:f + 1].copy()
    st[-1, 1:, :] = 0.0  # no settlements after the final open
    return L.simulate_newi37(o, c, ex[s:f], en[s:f], be[s:f], st, fee, lag)


def score(P, path, s: int, f: int) -> dict:
    return L.score(path, P["dates"][s:f + 1], tuple(L.ALT_SYMBOLS), btc_2022(P))


def beta_matrix(C: np.ndarray, f: int) -> np.ndarray:
    W = L.BETA_WINDOW_37
    ret = np.full((f, len(SYMS)), np.nan)
    ret[1:] = C[1:f] / C[:f - 1] - 1.0
    beta = np.full((f, len(ALT_I)), np.nan)
    for t in range(W, f):
        x = ret[t - W + 1:t + 1, BTC_I]
        vx = float(np.var(x, ddof=1)) if np.isfinite(x).all() else np.nan
        if not np.isfinite(vx) or vx <= 0:
            continue
        y = ret[t - W + 1:t + 1, ALT_I]
        raw = ((x - x.mean())[:, None] * (y - y.mean(axis=0))).sum(axis=0) / ((W - 1) * vx)
        beta[t] = np.where(np.isfinite(raw), np.clip(raw, -L.BETA_CLIP_37, L.BETA_CLIP_37), np.nan)
    return beta


def states(ex: np.ndarray, en: np.ndarray) -> np.ndarray:
    f, A = en.shape
    S = np.zeros((f, A), np.int8)
    cur = np.zeros(A, np.int8)
    for t in range(f):
        cur = np.where(ex[t], 0, cur).astype(np.int8)
        cur = np.where(en[t] != 0, en[t], cur).astype(np.int8)
        S[t] = cur
    return S


def shifted_transitions(S, B, s0, k_draw: int, f: int):
    """Per-alt circular shift of the held-state series inside its own beta-eligible span,
    then rebuilt transitions with the frozen caps (2 new entries per day, 6 concurrent)."""
    A = S.shape[1]
    S2 = S.copy()
    for a in range(A):
        span = f - s0[a]
        if span > 1 and np.any(S2[s0[a]:, a] != 0):
            rk = k_draw % span or 1
            S2[s0[a]:, a] = np.roll(S2[s0[a]:, a], rk)
    ex = np.zeros((f, A), bool)
    en = np.zeros((f, A), np.int8)
    eb = np.full((f, A), np.nan)
    active: set[int] = set()
    prev = np.zeros(A, np.int8)
    for t in range(f):
        cur = S2[t]
        for a in range(A):
            if prev[a] != 0 and cur[a] != prev[a]:
                ex[t, a] = True
                active.discard(a)
        cand = [a for a in range(A) if cur[a] != 0 and cur[a] != prev[a] and np.isfinite(B[t, a])]
        room = max(0, min(L.MAX_DAILY_ENTRIES_37, L.K_MAX_37 - len(active)))
        for a in cand[:room]:
            en[t, a] = cur[a]
            eb[t, a] = B[t, a]
            active.add(a)
        prev = cur.copy()
    return ex, en, eb


def period_ret(nav: np.ndarray, dates, lo, hi):
    idx = np.flatnonzero((dates >= lo) & (dates <= hi))
    if len(idx) == 0:
        return None
    a, b = idx[0], idx[-1]
    base = nav[a - 1] if a > 0 else 1.0
    return float(nav[b] / base - 1.0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["parity", "window"], required=True)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    P = build_panel()

    if args.stage == "parity":
        f = pos(TRAIN_FINAL)
        ex, en, be = L.signals_newi37(P["H"][:f], P["L"][:f], P["C"][:f], BREAK, EXIT_D)
        res = {}
        for name, (fee, lag) in SCEN.items():
            path = run_path(P, 0, f, fee, lag, (ex, en, be))
            sc = score(P, path, 0, f)
            res[name] = {k: sc.get(k) for k in ("status", "trades", "pf", "ev_bp", "mdd", "net_return")}
        rebuilt = res["base"]["net_return"]
        rel = (rebuilt - REPORTED_NET) / REPORTED_NET
        ok = res["base"]["status"] == "OK" and abs(rel) <= 0.25
        out = {
            "status": "PASS" if ok else "NOT_EVALUABLE",
            "scope": "parity on training span 2020-11-01..2023-11-06 (final open 2023-11-06)",
            "tolerance_rel": 0.25,
            "reported_base_net": REPORTED_NET,
            "reported_base_trades": REPORTED_TRADES,
            "rebuilt_base_net": rebuilt,
            "rel_error": rel,
            "correlation_daily_nav": "no saved daily series located, not computed",
            "scenarios": res,
        }
        (OUT / "parity.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"PARITY {out['status']} rebuilt_net={rebuilt:.4f} reported={REPORTED_NET:.4f} rel={rel:+.3f} trades={res['base']['trades']}")
        if not ok:
            sys.exit(3)
        return

    par = json.loads((OUT / "parity.json").read_text(encoding="utf-8"))
    if par.get("status") != "PASS":
        sys.exit("parity not PASS: window stage refused")
    s, f = pos(WIN_START), pos(WIN_FINAL)
    ex, en, be = L.signals_newi37(P["H"][:f], P["L"][:f], P["C"][:f], BREAK, EXIT_D)
    B = beta_matrix(P["C"], f)
    chk = np.isfinite(be) & (en != 0)
    beta_dev = float(np.max(np.abs(be[chk] - B[chk]))) if chk.any() else 0.0
    scen, base_path = {}, None
    for name, (fee, lag) in SCEN.items():
        path = run_path(P, s, f, fee, lag, (ex, en, be))
        if name == "base":
            base_path = path
        sc = score(P, path, s, f)
        scen[name] = {k: sc.get(k) for k in ("status", "trades", "pf", "ev_bp", "mdd", "net_return",
                                             "annual_returns", "max_bar_entries_observed", "max_concurrent_observed")}
    obs = scen["base"]["net_return"]
    # circular-shift null, base cost and lag, 1000 draws, one-sided on net return
    S = states(ex, en)
    s0 = np.array([int(np.flatnonzero(np.isfinite(B[:, a]))[0]) if np.isfinite(B[:, a]).any() else f
                   for a in range(len(ALT_I))])
    rng = np.random.default_rng(NULL_SEED)
    nulls, nfail = [], 0
    for _ in range(NULL_DRAWS):
        kd = int(rng.integers(1, 10**9))
        exn, enn, ebn = shifted_transitions(S, B, s0, kd, f)
        path = run_path(P, s, f, 0.0006, 1, (exn, enn, ebn))
        if path.failed:
            nfail += 1
            nulls.append(-1.0)
        else:
            nulls.append(float(path.nav[-1] - 1.0))
    nulls = np.asarray(nulls)
    p = float((1 + np.sum(nulls >= obs)) / (1 + NULL_DRAWS))

    nav = np.asarray(base_path.nav, float)
    dates = P["dates"][s:f + 1]
    periods = {k: period_ret(nav, dates, lo, hi) for k, (lo, hi) in PERIODS.items()}
    ob = P["O"][s:f + 1, BTC_I]
    cb = P["C"][s:f + 1, BTC_I].copy()
    cb[-1] = ob[-1]
    bp = np.r_[ob[0], cb]
    pct = bp[1:] / bp[:-1] - 1.0
    nf = np.r_[1.0, nav]
    rs = nf[1:] / nf[:-1] - 1.0
    btc_hold = float(bp[-1] / bp[0] - 1.0)
    btc_mix = float(np.prod(1.0 + 0.5 * rs + 0.5 * pct) - 1.0)

    g1 = obs > 0
    g2 = all(scen[k]["net_return"] is not None and scen[k]["net_return"] > 0 for k in ("cost_2x", "delay_1bar", "cost_2x_delay"))
    g4_pos = sum(1 for v in periods.values() if v is not None and v > 0)
    g4 = g4_pos >= 2
    if not (g1 and g2 and g4):
        decision = "REJECT"
    else:
        decision = "PENDING_FAMILY_HOLM (other four candidates not run in this task; Holm needs their p-values)"
    result = {
        "status": "EVALUATED",
        "candidate": {"id": "I37-05", "family": "NEWI-37", "breakout_days": BREAK, "exit_days": EXIT_D},
        "window": "2023-11-01..2026-11-30 (trading from 2023-11-01, final forced exit at 2026-11-30 open)",
        "parity_file": str(OUT / "parity.json"),
        "beta_recompute_max_abs_dev_at_observed_entries": beta_dev,
        "scenarios": scen,
        "G1_base_net_gt0": g1,
        "G2_cost12_and_delay_and_cost12_delay_all_gt0": g2,
        "G3_one_sided_p_circular_shift": p,
        "G3_null_draws": NULL_DRAWS,
        "G3_null_fail_draws": nfail,
        "G3_null_median_net": float(np.median(nulls)),
        "G3_null_p95_net": float(np.quantile(nulls, 0.95)),
        "G4_periods_net": periods,
        "G4_positive_periods": g4_pos,
        "G4_pass": g4,
        "holm_five_family_partial": min(1.0, 5.0 * p),
        "btc_hold_net_open_to_open": btc_hold,
        "btc_plus_half_sleeve_daily_rebalanced_net": btc_mix,
        "decision": decision,
    }
    (OUT / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    b = scen["base"]
    print(f"WINDOW base net={obs:+.4f} trades={b['trades']} pf={b['pf']} mdd={b['mdd']:.3f} "
          f"cost2={scen['cost_2x']['net_return']:+.4f} delay={scen['delay_1bar']['net_return']:+.4f} "
          f"c2d={scen['cost_2x_delay']['net_return']:+.4f} p={p:.4f} periods={g4_pos}/3 btc={btc_hold:+.4f} "
          f"mix={btc_mix:+.4f} beta_dev={beta_dev:.2e} -> {decision}")


if __name__ == "__main__":
    main()
