"""V9 preregistered OOS test, candidate C12-08 (CR-DISP-SHARPE-LS, lookback 30, disp 0.4, rebalance 5d, UM15).

Frozen rule and simulator are imported from plugins_coin / hx_coin / h5_coin_core (not edited).
New data: Binance UM 1d klines and 8h funding records (monthly archive, sha256 checked against MANIFEST).

usage:
  .venv/bin/python -X utf8 V9_C12.py parity   -> trading_data/cache/v9_20261223/C12/parity.json (exit 3 if NOT_EVALUABLE)
  .venv/bin/python -X utf8 V9_C12.py window   -> requires parity PASS; writes result.json once
"""
from __future__ import annotations

import hashlib
import importlib
import io
import json
import os
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hx_coin as H  # noqa: E402  frozen harness
import h5_coin_core as C  # noqa: E402  frozen circular-shift null + fast simulator
from hx_coin import CryptoPanel, UM_SYMBOLS  # noqa: E402

PLUG = importlib.import_module("plugins_coin")
RULE = next(p for p in PLUG.PLUGINS if p.prefix == "C12")
LB, DISP = 30, 0.4
assert RULE.name == "CR-DISP-SHARPE-LS" and RULE.warmup == 105 and RULE.step(None, None) == 5
assert RULE.axes[0][2] == LB and RULE.axes[1][1] == DISP  # cell id C12-08 = 3*2+1+1
WARM, REBAL = 105, 5
REPORTED_NET = 1.988  # H10 table row C12-08 UM_BASE_15 (H2 cell net=+1.99x)
PARITY_TOL = 0.25
SEED = 20261223
N_DRAWS = 1000

TD = Path(os.environ["TRADING_DATA_DIR"])
EXT = TD / "external/crypto"
KL_DIR = EXT / "binance_um_klines_1d_all"
FU_DIR = EXT / "binance_um_funding_all"
OUT_DIR = TD / "cache/v9_20261223/C12"

DAY = 86_400_000
H8 = DAY // 3
START = pd.Timestamp("2020-11-01", tz="UTC")
START_MS = int(START.value // 10**6)
LAST_DAY = pd.Timestamp("2026-11-30", tz="UTC")
N = (LAST_DAY - START).days + 1                                     # complete days 2020-11-01..2026-11-30
N_TRAIN = (pd.Timestamp("2023-11-06", tz="UTC") - START).days      # frozen LAST_OPEN row index (1100)
S0 = (pd.Timestamp("2023-11-01", tz="UTC") - START).days           # first trading day (1095)
MONTHS = pd.period_range("2020-11", "2026-11", freq="M")
KL_NAMES = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume",
            "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
FU_NAMES = ["calc_time", "funding_interval_hours", "last_funding_rate"]
SHA_COUNT = {"n": 0}


def _manifest(d: Path) -> dict[str, str]:
    m = pd.read_csv(d / "MANIFEST.csv", dtype=str)
    return dict(zip(m["key"], m["sha256"]))


KL_SHA = _manifest(KL_DIR)
FU_SHA = _manifest(FU_DIR)


def _read_zip(path: Path, key: str, sha_map: dict, names: list[str]) -> pd.DataFrame:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha_map.get(key):
        raise ValueError(f"sha256 mismatch or missing manifest key: {key}")
    SHA_COUNT["n"] += 1
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        txt = z.read(z.namelist()[0])
    header = 0 if txt[:len(names[0])] == names[0].encode() else None
    return pd.read_csv(io.BytesIO(txt), header=header, names=names)


def load_symbol(sym: str):
    kl_parts, fu_parts = [], []
    for m in MONTHS:
        f = KL_DIR / "zip" / f"{sym}-1d-{m}.zip"
        kl_parts.append(_read_zip(f, f"data/futures/um/monthly/klines/{sym}/1d/{f.name}", KL_SHA, KL_NAMES))
        g = FU_DIR / "zip" / f"{sym}-fundingRate-{m}.zip"
        fu_parts.append(_read_zip(g, f"data/futures/um/monthly/fundingRate/{sym}/{g.name}", FU_SHA, FU_NAMES))
    kl = pd.concat(kl_parts).drop_duplicates("open_time").set_index("open_time").sort_index()
    idx = START_MS + np.arange(N) * DAY
    missing = np.setdiff1d(idx, kl.index.to_numpy(np.int64))
    if len(missing):
        raise ValueError(f"{sym}: {len(missing)} missing daily bars, first {missing[:3]}")
    kl = kl.loc[idx]
    fu = pd.concat(fu_parts)
    fu = fu[~fu["calc_time"].duplicated()]
    rates = pd.Series(fu["last_funding_rate"].to_numpy(float), index=fu["calc_time"].to_numpy(np.int64)).sort_index()
    return kl, rates


def build_arrays():
    K = len(UM_SYMBOLS)
    O = np.zeros((N + 1, K)); Cl = np.zeros((N + 1, K)); Hi = np.zeros((N, K)); Lo = np.zeros((N, K))
    Vo = np.zeros((N, K)); Qv = np.zeros((N, K)); SET = np.zeros((N + 1, 3, K))
    t_day = START_MS + np.arange(N + 1) * DAY
    for j, s in enumerate(UM_SYMBOLS):
        kl, rates = load_symbol(s)
        o = np.r_[kl["open"].to_numpy(float), kl["close"].to_numpy(float)[-1]]   # pseudo open = last close
        c = np.r_[kl["close"].to_numpy(float), kl["close"].to_numpy(float)[-1]]
        O[:, j], Cl[:, j] = o, c
        Hi[:, j], Lo[:, j] = kl["high"].to_numpy(float), kl["low"].to_numpy(float)
        Vo[:, j], Qv[:, j] = kl["volume"].to_numpy(float), kl["quote_volume"].to_numpy(float)
        r0 = np.array(rates.reindex(t_day, fill_value=0.0).to_numpy(float))
        r0[0] = 0.0                                   # frozen: no pre-settlement mark for 2020-11-01 00:00
        SET[:, 0, j] = r0 * np.r_[o[0], c[:-1]]       # 00:00 mark = previous day's last trade close
        for step in (1, 2):                           # 08:00 / 16:00 mark approximated by day open
            SET[:, step, j] = rates.reindex(t_day + step * H8, fill_value=0.0).to_numpy(float) * o
    return dict(O=O, C=Cl, H=Hi, L=Lo, V=Vo, Q=Qv, SET=SET)


def mk_panel(opens, closes, highs, lows, settlements, volume, qvol) -> CryptoPanel:
    n, K = len(highs), len(UM_SYMBOLS)
    dates = pd.date_range(START, periods=len(opens), freq="D")
    z = np.zeros((n, K))
    return CryptoPanel(
        universe="um", symbols=tuple(UM_SYMBOLS), index_ms=np.zeros(len(opens), dtype=np.int64), dates=dates,
        opens=opens, highs=highs, lows=lows, closes=closes, volume=volume if volume is not None else z,
        qvol_eff=qvol if qvol is not None else z, settlements=settlements, funding=z,
        btc_2022=0.0, btc_2018=None,
    )


def net_of(path) -> float | None:
    return None if path.failed else float(path.nav[-1] - 1.0)


def sim(panel, days_rel, targets, fee, lag):
    path, _, _ = H.simulate_weights(panel, days_rel, targets, fee, lag, long_only=False)
    return path


def train_panel(A) -> CryptoPanel:
    n = N_TRAIN
    o = A["O"][: n + 1].copy()
    c = A["C"][: n + 1].copy()
    c[n] = o[n]                                        # frozen convention: final row closes at its open
    return mk_panel(o, c, A["H"][:n], A["L"][:n], A["SET"][: n + 1], A["V"][:n], A["Q"][:n])


def window_panel(A) -> CryptoPanel:
    o = A["O"].copy()
    c = A["C"].copy()
    c[N] = o[N]
    return mk_panel(o, c, A["H"], A["L"], A["SET"], A["V"], A["Q"])


def slice_panel(p: CryptoPanel, s0: int) -> CryptoPanel:
    return mk_panel(p.opens[s0:].copy(), p.closes[s0:].copy(), p.highs[s0:].copy(), p.lows[s0:].copy(),
                    p.settlements[s0:].copy(), p.volume[s0:].copy(), p.qvol_eff[s0:].copy())


def rule_targets(panel: CryptoPanel, days: np.ndarray) -> np.ndarray:
    return RULE.fn(panel.signal_frame(), days, LB, DISP)


def train_net(panel: CryptoPanel) -> float | None:
    days = np.arange(WARM, panel.n_complete, REBAL, dtype=int)
    return net_of(sim(panel, days, rule_targets(panel, days), *H.SCENARIOS["base"]))


def old_cache_panel() -> CryptoPanel:
    z = np.load(H._cache_dir() / "daily_panels_v1.npz")
    idx = z["um_index_ms"]
    return mk_panel(z["um_opens"], z["um_closes"], z["um_highs"], z["um_lows"], z["um_settlements"], None, None), idx


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, allow_nan=False, default=float) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def run_parity() -> int:
    A = build_arrays()
    newp = train_panel(A)
    oldp, old_idx = old_cache_panel()
    n = N_TRAIN
    new_net = train_net(newp)
    old_net = train_net(oldp)
    rel = None if new_net is None else new_net / REPORTED_NET - 1.0
    oo, oc = oldp.opens[: n + 1], oldp.closes[: n + 1]
    data_rel_open = float(np.max(np.abs(newp.opens / oo - 1.0)))
    data_rel_close = float(np.max(np.abs(newp.closes[:n] / oc[:n] - 1.0)))
    data_set = float(np.max(np.abs(newp.settlements - oldp.settlements[: n + 1])))
    passed = rel is not None and abs(rel) <= PARITY_TOL
    out = {
        "candidate": "C12-08", "rule": "CR-DISP-SHARPE-LS lb=30 disp=0.4 rebal=5 UM15 6bp, 1-bar lag",
        "training_span": "2020-11-01..2023-11-05 (1100 complete days, final row 2023-11-06 open)",
        "reported_net_training": REPORTED_NET, "reported_source": "H10 / H2 cell (net +1.99x)",
        "new_data_rebuilt_net": new_net, "relative_diff": rel, "gate_relative_tolerance": PARITY_TOL,
        "old_cache_rerun_net": old_net, "old_cache_index_start_ms": int(old_idx[0]),
        "corr_gate": "not applicable: no saved daily NAV series for C12-08 located",
        "data_check_max_rel_diff_open": data_rel_open, "data_check_max_rel_diff_close": data_rel_close,
        "data_check_max_abs_diff_settlement": data_set,
        "sha256_verified_files": SHA_COUNT["n"],
        "status": "PASS" if passed else "NOT_EVALUABLE",
        "note": "settlement 08:00/16:00 marks approximated by daily open (no intraday marks in daily archive)",
    }
    write_json(OUT_DIR / "parity.json", out)
    print(f"parity new_net={new_net} old_cache_net={old_net} rel={rel} status={out['status']} "
          f"data_rel_open={data_rel_open:.3e} data_rel_close={data_rel_close:.3e}")
    return 0 if passed else 3


def _mdd(nav: np.ndarray) -> float:
    full = np.r_[1.0, nav]
    return float(np.max(1.0 - full / np.maximum.accumulate(full)))


def run_window() -> int:
    parity = json.loads((OUT_DIR / "parity.json").read_text(encoding="utf-8"))
    if parity.get("status") != "PASS":
        raise SystemExit("parity not PASS: window not computed")
    if (OUT_DIR / "result.json").exists():
        raise SystemExit("result.json exists: window already run once")
    A = build_arrays()
    full = window_panel(A)
    sl = slice_panel(full, S0)
    fin = sl.n_complete                                    # pseudo final row index (liquidation)
    sf_full = full.signal_frame()
    periods = [("P1_2023-11..2024-10", "2023-11-01", "2024-10-31"),
               ("P2_2024-11..2025-10", "2024-11-01", "2025-10-31"),
               ("P3_2025-11..2026-11", "2025-11-01", None)]
    rel = lambda d: (pd.Timestamp(d, tz="UTC") - pd.Timestamp("2023-11-01", tz="UTC")).days
    per_rows, sleeve_rets, avg_store = [], [], {k: [] for k in H.SCENARIOS}
    for off in range(REBAL):
        days_abs = np.arange(S0 + off, N, REBAL, dtype=int)
        days_rel = days_abs - S0
        tg = RULE.fn(sf_full, days_abs, LB, DISP)
        row = {"offset": off, "n_rebalance_days": int(len(days_abs))}
        paths = {}
        for name, (fee, lag) in H.SCENARIOS.items():
            paths[name] = sim(sl, days_rel, tg, fee, lag)
            row[name] = net_of(paths[name])
            avg_store[name].append(row[name])
        base = paths["base"]
        f_failed, f_net, f_sh, _ = C.simulate_weights_fast(sl.opens, sl.closes, sl.settlements, days_rel, tg, 0.0006, 1)
        row["fast_vs_slow_abs_diff"] = None if (f_failed or row["base"] is None) else abs(f_net - row["base"])
        nf = np.r_[1.0, np.asarray(base.nav, float)]
        sleeve_rets.append(nf[1:] / nf[:-1] - 1.0)
        rets = nf[1:] / nf[:-1] - 1.0
        summ, _, _ = C.run_circular_shift_null_weights(
            sl, 0, days_rel, tg, row["base"], f_sh, rets, {"main": 1}, n_draws=N_DRAWS, seed=SEED)
        row.update(p_sharpe=summ["emp_p_sharpe"], p_net=summ["emp_p_net"], obs_sharpe=summ["obs_sharpe"],
                   null_sharpe_p95=summ["null_sharpe_p95"], n_draws=summ["n_draws"],
                   t_active=summ["t_active"], n_nav_fail=summ["n_nav_fail"])
        pr = {}
        for label, a_d, b_d in periods:
            a = rel(a_d)
            b = fin if b_d is None else rel(b_d)
            pr[label] = float(nf[b + 1] / nf[a] - 1.0)
        row["period_ret"] = pr
        row["annualized_turnover"] = None
        per_rows.append(row)
        print(f"offset={off} net={row['base']:.4f} 2x={row['cost_2x']:.4f} delay={row['delay_1bar']:.4f} "
              f"p_sh={row['p_sharpe']} fast_diff={row['fast_vs_slow_abs_diff']}", flush=True)

    avg = {k: float(np.mean(v)) for k, v in avg_store.items()}
    avg_period = {lab: float(np.mean([r["period_ret"][lab] for r in per_rows])) for lab, _, _ in periods}
    mean_p = float(np.mean([r["p_sharpe"] for r in per_rows]))
    g1 = avg["base"] > 0
    g2 = avg["cost_2x"] > 0 and avg["delay_1bar"] > 0
    g4_pos = sum(v > 0 for v in avg_period.values())
    g4 = g4_pos >= 2
    r_sleeve = np.mean(np.vstack(sleeve_rets), axis=0)
    btc_i = UM_SYMBOLS.index("BTCUSDT")
    cs, os_ = sl.closes[:, btc_i], sl.opens[:, btc_i]
    btc_r = np.empty(len(cs))
    btc_r[0] = cs[0] / os_[0] - 1.0
    btc_r[1:] = cs[1:] / cs[:-1] - 1.0
    btc_hold = float(cs[-1] / os_[0] - 1.0)
    mix = np.cumprod(1.0 + 0.5 * btc_r + 0.5 * r_sleeve)
    verdict = "REJECT" if not (g1 and g2 and g4) else "PENDING_FAMILY_HOLM"
    out = {
        "candidate": "C12-08", "rule": "CR-DISP-SHARPE-LS lb=30 disp=0.4 rebal=5 UM15",
        "window": "2023-11-01..2026-11-30 (warmup from 2020-11-01; trading from 2023-11-01)",
        "costs": "6bp per side base; 12bp cost_2x; delay_1bar = one extra bar lag",
        "parity_ref": parity,
        "per_offset": per_rows,
        "avg_net": avg,
        "avg_period_ret_base": avg_period,
        "G1_net_pos_6bp": bool(g1),
        "G2_net_pos_12bp_and_delay": bool(g2),
        "G3_mean_p_sharpe_onesided": mean_p,
        "G3_p_per_offset": [r["p_sharpe"] for r in per_rows],
        "G3_p_net_mean": float(np.mean([r["p_net"] for r in per_rows])),
        "G4_periods_positive": int(g4_pos),
        "G4_pass": bool(g4),
        "BTC_hold_ret": btc_hold,
        "BTC_hold_mdd": _mdd(np.cumprod(1.0 + btc_r)),
        "BTC_plus_half_sleeve_ret": float(mix[-1] - 1.0),
        "BTC_plus_half_sleeve_mdd": _mdd(mix),
        "verdict": verdict,
        "holm_status": "NOT_COMPUTABLE: needs C1, C2, C4 p-values; Holm threshold for C12 depends on its rank",
        "deviations": [
            "daily UM klines/funding archive instead of 1m-reduced panel (same UTC day bars)",
            "08:00/16:00 settlement marks approximated by daily open",
            "final pseudo row 2026-12-01 has no 00:00 settlement and liquidates at 2026-11-30 close",
            "G3 statistic = Sharpe p (frozen harness primary); net p also reported",
            "G3 decision uses mean of 5 offset p-values (average decides)",
        ],
    }
    write_json(OUT_DIR / "result.json", out)
    print(f"window avg_net={avg} G1={g1} G2={g2} G4={g4} mean_p_sh={mean_p:.4f} verdict={verdict}")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "parity":
        sys.exit(run_parity())
    if mode == "window":
        sys.exit(run_window())
    raise SystemExit("usage: V9_C12.py parity|window")
