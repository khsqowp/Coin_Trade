"""V10 D3: NEWI-38 cell I38-01 (3-day bars, ATR stop 2.0), frozen in aws_sprint/i_crypto_stage1.py.

Stages: parity (training span 2018-07-01..2023-11-06, 25 percent gate on the reported base net)
and window (2023-11-01..2026-11-30, run once, only after parity PASS).
Signal and simulator are imported read-only from the frozen runner. Spot long-only, funding zero.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("/home/noroot/CODE/Coin_Trade")
DATA = ROOT / "trading_data"
AWS = ROOT / "scratchpad/strategy_bt/aws_sprint"
sys.path.insert(0, str(AWS))
sys.path.insert(0, str(ROOT / "scratchpad/strategy_bt/orderblock_loop"))
import i_crypto_stage1 as F  # frozen NEWI-38 signal, simulator and score, read-only

EXT = DATA / "external/crypto/binance_spot_1d_all_ext"
TRX_DIR = DATA / "external/crypto/binance_v10_d3/spot_1d/TRXUSDT"
REPORT = DATA / "i_crypto_train_aws_20261205.json"
PREREG = AWS / "PREREG_I_CRYPTO_STAGE1_20261205.md"
OUT = DATA / "cache/v10_20261223/D3"
DAY = 86_400_000
CELL = "I38-01"
BAR_DAYS, ATR_MULT = 3, 2.0
SYMS = list(F.SPOT_SYMBOLS)
BTC = SYMS.index("BTCUSDT")
START = F.START_38
TRAIN_LAST = F.LAST_OPEN
TOL = 0.25
HOLM_BOUND = 0.05 / 9
SCEN = {"base": (0.0006, 1), "cost_2x": (0.0012, 1), "delay_1bar": (0.0006, 2), "cost_2x_delay": (0.0012, 2)}
NULL_DRAWS, NULL_SEED = 1000, 202612231
PERIODS = {
    "P1_2023-11..2024-10": ("2023-11-01", "2024-10-31"),
    "P2_2024-11..2025-10": ("2024-11-01", "2025-10-31"),
    "P3_2025-11..2026-11": ("2025-11-01", "2026-11-30"),
}


class NotEvaluable(Exception):
    pass


def ms(s: str) -> int:
    return int(pd.Timestamp(s, tz="UTC").value // 1_000_000)


def idx(t: int) -> int:
    return (t - START) // DAY


def sha256(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def frozen_checks() -> dict:
    prereg = sha256(PREREG)
    code = sha256(AWS / "i_crypto_stage1.py")
    if prereg != F.FROZEN_SHA256:
        raise NotEvaluable(f"prereg sha mismatch {prereg}")
    if not code.startswith("989b509b"):
        raise NotEvaluable(f"code sha mismatch {code}")
    return {"prereg_sha256": prereg, "code_sha256": code}


def reported_base() -> float:
    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    cell = next(c for c in rep["cells"] if c["id"] == CELL)
    return float(cell["base"]["net_return"]), int(cell["base"]["trades"])


def read_zip(path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as fh:
            raw = pd.read_csv(fh, header=None, dtype=str)
    raw = raw[pd.to_numeric(raw[0], errors="coerce").notna()].astype(float)
    t = raw[0].to_numpy()
    t = np.where(t > 1e14, t // 1000, t).astype(np.int64)  # microsecond stamps
    frame = pd.DataFrame({"open": raw[1].to_numpy(), "high": raw[2].to_numpy(),
                          "low": raw[3].to_numpy(), "close": raw[4].to_numpy()}, index=t)
    return frame[~frame.index.duplicated()].sort_index()


def load_symbol(sym: str, manifest: dict, months, counts: dict) -> pd.DataFrame:
    parts = []
    for ym in months:
        name = f"{sym}-1d-{ym}.zip"
        if sym == "TRXUSDT":
            path = TRX_DIR / name
            side = TRX_DIR / (name + ".CHECKSUM")
            expect = side.read_text(encoding="utf-8").split()[0] if side.is_file() else None
        else:
            path = EXT / "zip" / name
            expect = manifest.get(f"data/spot/monthly/klines/{sym}/1d/{name}")
        if not path.is_file() or expect is None:
            raise NotEvaluable(f"missing {sym} {ym}")
        if sha256(path) != expect:
            raise NotEvaluable(f"sha mismatch {sym} {ym}")
        counts[sym] = counts.get(sym, 0) + 1
        parts.append(read_zip(path))
    return pd.concat(parts).sort_index()


def build_panel(final_ms: int):
    with (EXT / "MANIFEST.csv").open(newline="", encoding="utf-8") as fh:
        manifest = {r["key"]: r["sha256"] for r in csv.DictReader(fh) if r["status"] == "OK"}
    months = pd.period_range("2018-07", pd.Timestamp(final_ms, unit="ms", tz="UTC").strftime("%Y-%m"), freq="M")
    days = np.arange(START, final_ms + 1, DAY)
    n = len(days)
    O, H, L, C = (np.full((n, len(SYMS)), np.nan) for _ in range(4))
    counts: dict = {}
    for j, sym in enumerate(SYMS):
        d = load_symbol(sym, manifest, months, counts).reindex(days)
        O[:, j], H[:, j], L[:, j], C[:, j] = d["open"].to_numpy(), d["high"].to_numpy(), d["low"].to_numpy(), d["close"].to_numpy()
    return days, O, H, L, C, counts


def require_rows(O, H, L, C, f: int) -> None:
    # rows 0..f-1 need full OHLC, row f (final open) needs open only
    for j, sym in enumerate(SYMS):
        if not (np.isfinite(O[:f + 1, j]).all() and np.isfinite(H[:f, j]).all()
                and np.isfinite(L[:f, j]).all() and np.isfinite(C[:f, j]).all()):
            raise NotEvaluable(f"daily gap {sym}")


def signal_actions(H, L, C, f: int) -> np.ndarray:
    act = F.signals_newi38(H[:f], L[:f], C[:f], BAR_DAYS, ATR_MULT)  # frozen; completed days only
    return np.vstack([act, np.zeros((1, len(SYMS)), dtype=int)])


def btc_ret(days, O, C, a: str, b: str) -> float:
    return float(C[idx(ms(b)), BTC] / O[idx(ms(a)), BTC] - 1.0)


def stage_parity(days, O, H, L, C, counts) -> dict:
    f = idx(TRAIN_LAST)
    require_rows(O, H, L, C, f)
    act = signal_actions(H, L, C, f)
    Cc = C[:f + 1].copy()
    Cc[-1] = O[f]
    dates = pd.to_datetime(days[:f + 1], unit="ms", utc=True)
    b18 = btc_ret(days, O, C, "2018-07-01", "2018-12-31")
    b22 = btc_ret(days, O, C, "2022-01-01", "2022-12-31")
    res = {}
    for name, (fee, lag) in SCEN.items():
        path = F.simulate_newi38(O[:f + 1], Cc, act[:f + 1], fee, lag)
        sc = F.score(path, dates, SYMS, b22, b18)
        res[name] = {k: sc.get(k) for k in ("status", "trades", "pf", "ev_bp", "mdd", "net_return")}
    rep_net, rep_trades = reported_base()
    rebuilt = res["base"]["net_return"]
    rel = (rebuilt - rep_net) / rep_net
    ok = res["base"]["status"] == "OK" and abs(rel) <= TOL
    return {
        "status": "PASS" if ok else "NOT_EVALUABLE",
        "candidate": CELL, "family": "NEWI-38", "axis_bar_days": BAR_DAYS, "axis_atr_mult": ATR_MULT,
        "scope": "parity on training span 2018-07-01..2023-11-06 (final open 2023-11-06)",
        "tolerance_rel": TOL,
        "reported_base_net": rep_net, "reported_base_trades": rep_trades,
        "rebuilt_base_net": rebuilt, "rebuilt_base_trades": res["base"]["trades"], "rel_error": rel,
        "correlation_daily_nav": "no saved daily NAV series for I38-01 located, not computed",
        "daily_source": "binance_spot_1d_all_ext (7 symbols) + binance_v10_d3/spot_1d/TRXUSDT (checksum verified)",
        "zip_counts": counts,
        "frozen": frozen_checks(),
        "scenarios": res,
    }


def transitions(S2: np.ndarray) -> np.ndarray:
    n, A = S2.shape
    prev = np.vstack([np.zeros((1, A), np.int8), S2[:-1]])
    act = np.zeros((n + 1, A), dtype=int)
    act[:n] = np.where((S2 == 1) & (prev == 0), 1, np.where((S2 == 0) & (prev == 1), -1, 0))
    return act


def state_series(act: np.ndarray) -> np.ndarray:
    N, A = act.shape
    S = np.zeros((N, A), np.int8)
    cur = np.zeros(A, np.int8)
    for t in range(N):
        cur = np.where(act[t] == 1, 1, np.where(act[t] == -1, 0, cur)).astype(np.int8)
        S[t] = cur
    return S


def period_ret(nav: np.ndarray, dates, lo: str, hi: str):
    idx_ = np.flatnonzero((dates >= pd.Timestamp(lo, tz="UTC")) & (dates <= pd.Timestamp(hi, tz="UTC")))
    if len(idx_) == 0:
        return None
    a, b = idx_[0], idx_[-1]
    base = nav[a - 1] if a > 0 else 1.0
    return float(nav[b] / base - 1.0)


def stage_window(days, O, H, L, C) -> dict:
    s, f = idx(ms("2023-11-01")), idx(ms("2026-11-30"))
    require_rows(O, H, L, C, f)
    act = signal_actions(H, L, C, f)
    Cc = C[:f + 1].copy()
    Cc[-1] = O[f]
    Ow, Cw, Aw = O[s:f + 1], Cc[s:f + 1], act[s:f + 1]
    dates = pd.to_datetime(days[s:f + 1], unit="ms", utc=True)
    b22 = btc_ret(days, O, C, "2022-01-01", "2022-12-31")
    scen, base_path = {}, None
    for name, (fee, lag) in SCEN.items():
        path = F.simulate_newi38(Ow, Cw, Aw, fee, lag)
        if name == "base":
            base_path = path
        sc = F.score(path, dates, SYMS, b22, None)
        scen[name] = {k: sc.get(k) for k in ("status", "trades", "pf", "ev_bp", "mdd", "net_return",
                                             "annual_returns", "positive_pnl_share")}
    obs = scen["base"]["net_return"]
    S = state_series(act[:f])[s:f]  # held state inside the window, from the full signal history
    rng = np.random.default_rng(NULL_SEED)
    nulls, nfail = [], 0
    for _ in range(NULL_DRAWS):
        k = int(rng.integers(1, 10**9))
        rk = (k % S.shape[0]) or 1
        A = transitions(np.roll(S, rk, axis=0))
        path = F.simulate_newi38(Ow, Cw, A, 0.0006, 1)
        if path.failed:
            nfail += 1
            nulls.append(-1.0)
        else:
            nulls.append(float(path.nav[-1] - 1.0))
    nulls = np.asarray(nulls)
    p = float((1 + np.sum(nulls >= obs)) / (1 + NULL_DRAWS))

    nav = np.asarray(base_path.nav, float)
    periods = {k: period_ret(nav, dates, lo, hi) for k, (lo, hi) in PERIODS.items()}
    ob, cb = Ow[:, BTC], Cw[:, BTC]
    bp = np.r_[ob[0], cb]
    pct = bp[1:] / bp[:-1] - 1.0
    nf = np.r_[1.0, nav]
    rs = nf[1:] / nf[:-1] - 1.0
    btc_hold = float(bp[-1] / bp[0] - 1.0)
    btc_mix = float(np.prod(1.0 + 0.5 * rs + 0.5 * pct) - 1.0)

    g1 = obs > 0
    g2 = all(scen[k]["net_return"] is not None and scen[k]["net_return"] > 0
             for k in ("cost_2x", "delay_1bar", "cost_2x_delay"))
    g4_pos = sum(1 for v in periods.values() if v is not None and v > 0)
    g4 = g4_pos >= 2
    g3 = p < HOLM_BOUND
    decision = "FORWARD_CANDIDATE" if (g1 and g2 and g4 and g3) else "REJECT"
    return {
        "status": "EVALUATED",
        "candidate": {"id": CELL, "family": "NEWI-38", "bar_days": BAR_DAYS, "atr_mult": ATR_MULT,
                      "channel_bars": F.CHANNEL_BARS, "atr_bars": F.ATR_BARS},
        "window": "2023-11-01..2026-11-30 (flat book at 2023-11-01 open, final forced exit at 2026-11-30 open)",
        "parity_file": str(OUT / "parity.json"),
        "scenarios": scen,
        "G1_base_net_gt0": g1,
        "G2_cost12_delay_and_cost12_delay_gt0": g2,
        "G3_one_sided_p_circular_shift": p,
        "G3_holm_bound_9_rules": HOLM_BOUND,
        "G3_pass_holm": g3,
        "G3_null_draws": NULL_DRAWS, "G3_null_seed": NULL_SEED, "G3_null_fail_draws": nfail,
        "G3_null_median_net": float(np.median(nulls)), "G3_null_p95_net": float(np.quantile(nulls, 0.95)),
        "G4_periods_net": periods, "G4_positive_periods": g4_pos, "G4_pass": g4,
        "btc_hold_net_open_to_open": btc_hold,
        "btc_plus_half_sleeve_daily_rebalanced_net": btc_mix,
        "decision": decision,
        "notes": [
            "cell I38-01 taken from registry row 271 ('winner I38-01'); V10 prereg names no cell",
            "daily bars from Binance 1d klines, not 1m reduction; parity gate covers this",
            "TRXUSDT 1d from data.binance.vision archive into binance_v10_d3, SHA-256 checked against .CHECKSUM",
            "signals use full history from 2018-07-01; simulation starts flat 2023-11-01 (first lag days' signals not executed)",
            "G2 read as V9 harness: cost 12bp, 1-bar delay, and both together",
            "null: one circular shift per draw applied to all coins' held-state series (V9 convention)",
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["parity", "window"], required=True)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    par_path = OUT / "parity.json"
    if args.stage == "parity":
        try:
            days, O, H, L, C, counts = build_panel(ms("2023-11-30"))
            out = stage_parity(days, O, H, L, C, counts)
        except NotEvaluable as exc:
            out = {"status": "NOT_EVALUABLE", "candidate": CELL, "reason": str(exc)}
        par_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
        b = out.get("scenarios", {}).get("base", {})
        print(f"PARITY {out['status']} rebuilt={out.get('rebuilt_base_net')} reported={out.get('reported_base_net')} "
              f"rel={out.get('rel_error')} trades={b.get('trades')} reason={out.get('reason', '')}")
        if out["status"] != "PASS":
            sys.exit(3)
        return
    par = json.loads(par_path.read_text(encoding="utf-8"))
    if par.get("status") != "PASS":
        sys.exit("parity not PASS: window stage refused")
    days, O, H, L, C, counts = build_panel(WIN_FINAL_MS)
    out = stage_window(days, O, H, L, C)
    (OUT / "result.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    sc = out["scenarios"]
    print(f"WINDOW base={sc['base']['net_return']:+.4f} trades={sc['base']['trades']} mdd={sc['base']['mdd']:.3f} "
          f"cost2={sc['cost_2x']['net_return']:+.4f} delay={sc['delay_1bar']['net_return']:+.4f} "
          f"c2d={sc['cost_2x_delay']['net_return']:+.4f} p={out['G3_one_sided_p_circular_shift']:.4f} "
          f"periods={out['G4_positive_periods']}/3 btc={out['btc_hold_net_open_to_open']:+.4f} "
          f"mix={out['btc_plus_half_sleeve_daily_rebalanced_net']:+.4f} -> {out['decision']}")


WIN_FINAL_MS = ms("2026-11-30")

if __name__ == "__main__":
    main()
