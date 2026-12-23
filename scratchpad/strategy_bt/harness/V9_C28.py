"""V9 preregistered out-of-sample test of C28-06 (rule frozen in plugins_coin_r3.py).

Rule: CR-SPOT-SHARPE-DUALMOM lookback 21, target_vol 0.22, long-only top-3 by 21d Sharpe,
vol-target cash scaling, rebalance every 5 days. Costs/delays from hx_coin.SCENARIOS.

  parity : rebuild the spot-8 daily panel from 1d klines, compare with the H2 training cell
           (writes cache/v9_20261223/C28/parity.json; NOT_EVALUABLE stops here)
  window : 2023-11-01..2026-11-30, run once, refuses unless parity PASS (writes result.json)
"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import hashlib
import json
import math
import random
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hx_coin as H  # noqa: E402
import plugins_coin_r3 as R3  # noqa: E402
from research_paths import require_within_trading_data  # noqa: E402

lane_s = H.lane_s
DAY = lane_s.DAY
SYMS = H.SPOT_SYMBOLS
BTC = H.BTC_SYMBOL
LB, TV, WARM, STEP = 21, 0.22, 50, 5
REPORTED = {"base": 3.4111285140198477, "cost_2x": 3.2269033376932637}  # H2 cell C28-06, hx_coin_c25_28_20261206.json
PARITY_TOL, PARITY_CORR = 0.25, 0.97
TRAIN_START = lane_s.START_05            # 2018-07-01
TRAIN_TERMINAL = lane_s.LAST_OPEN        # 2023-11-06 open (training cutoff row)
WIN_START = int(pd.Timestamp("2023-11-01", tz="UTC").timestamp() * 1000)
WIN_LAST_DAY = int(pd.Timestamp("2026-11-30", tz="UTC").timestamp() * 1000)
N_SHIFTS, SEED = 1000, 202612230
PERIODS = [("2023-11-01", "2024-11-01"), ("2024-11-01", "2025-11-01"), ("2025-11-01", "2026-12-02")]
SPOT_DIRS = [
    "external/crypto/binance_spot_1d_all",
    "external/crypto/binance_spot_1d_all_ext",
    "external/crypto/binance_um_v9_c28/spot_1d_TRXUSDT",
]
OUT_DIR = "cache/v9_20261223/C28"


def _td() -> Path:
    return H._trading_data_root()


def _fin(x):
    x = float(x)
    return x if math.isfinite(x) else None


_MANIFESTS: dict[Path, dict[str, str]] = {}


def _archive(sym: str, ym: str) -> Path:
    key = f"data/spot/monthly/klines/{sym}/1d/{sym}-1d-{ym}.zip"
    for rel in SPOT_DIRS:
        d = _td() / rel
        if d not in _MANIFESTS:
            with (d / "MANIFEST.csv").open(newline="", encoding="utf-8") as fh:
                _MANIFESTS[d] = {r["key"]: r["sha256"] for r in csv.DictReader(fh) if r["status"] == "OK"}
        sha = _MANIFESTS[d].get(key)
        path = require_within_trading_data(d / "zip" / f"{sym}-1d-{ym}.zip")
        if sha is None or not path.is_file():
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise ValueError(f"sha256 mismatch: {path}")
        return path
    raise ValueError(f"no verified 1d archive: {sym} {ym}")


def _read_symbol(sym: str, last: str) -> pd.DataFrame:
    rows = []
    for ym in pd.period_range("2018-07", last, freq="M").astype(str):
        with zipfile.ZipFile(_archive(sym, ym)) as z:
            names = z.namelist()
            if len(names) != 1:
                raise ValueError(f"unexpected zip members: {sym} {ym}")
            text = z.read(names[0]).decode("utf-8")
        for line in text.splitlines():
            f = line.split(",")
            if not f or not f[0].isdigit():
                continue
            rows.append((int(f[0]), float(f[1]), float(f[2]), float(f[3]), float(f[4]), float(f[5]), float(f[7])))
    df = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close", "volume", "quote"])
    df["t"] = np.where(df["t"] > 10**14, df["t"] // 1000, df["t"])  # 2025+ archives are in microseconds
    if df["t"].duplicated().any():
        raise ValueError(f"duplicate bars: {sym}")
    df = df.set_index("t").sort_index()
    want = np.arange(TRAIN_START, int(df.index[-1]) + 1, DAY)
    if not np.array_equal(df.index.to_numpy(dtype=np.int64), want):
        raise ValueError(f"non-contiguous daily grid: {sym}")
    return df


def load_spot(last: str) -> dict[str, pd.DataFrame]:
    return {s: _read_symbol(s, last) for s in SYMS}


def build_panel(data, days: np.ndarray, term_ms: int, term_open: np.ndarray) -> H.CryptoPanel:
    def col(name):
        return np.column_stack([data[s].loc[days, name].to_numpy(dtype=float) for s in SYMS])

    o, h, l, c, v, q = (col(n) for n in ("open", "high", "low", "close", "volume", "quote"))
    opens = np.vstack([o, term_open[None, :]])
    closes = np.vstack([c, term_open[None, :]])
    index = np.append(days, term_ms).astype(np.int64)
    dates = pd.to_datetime(index, unit="ms", utc=True)
    b = SYMS.index(BTC)
    bdf = pd.DataFrame({"open": opens[:, b], "close": closes[:, b]}, index=index)
    return H.CryptoPanel(
        universe="spot", symbols=SYMS, index_ms=index, dates=dates, opens=opens,
        highs=h, lows=l, closes=closes, volume=v,
        qvol_eff=np.where((v > 0) & (q > 0), q, np.nan),
        settlements=np.zeros((len(index), 3, len(SYMS))), funding=np.zeros((len(days), len(SYMS))),
        btc_2022=lane_s._year_btc_return(bdf, dates, 2022), btc_2018=lane_s._year_btc_return(bdf, dates, 2018),
    )


def train_panel(data) -> H.CryptoPanel:
    days = np.arange(TRAIN_START, TRAIN_TERMINAL, DAY)
    term_open = np.array([data[s].loc[TRAIN_TERMINAL, "open"] for s in SYMS], dtype=float)
    return build_panel(data, days, TRAIN_TERMINAL, term_open)


def window_panel(data) -> H.CryptoPanel:
    days = np.arange(TRAIN_START, WIN_LAST_DAY + 1, DAY)
    term_open = np.array([data[s].loc[WIN_LAST_DAY, "close"] for s in SYMS], dtype=float)  # terminal mark
    return build_panel(data, days, WIN_LAST_DAY + DAY, term_open)


def frozen_panel() -> H.CryptoPanel:
    cache = H._cache_dir()
    meta = json.loads(require_within_trading_data(cache / "daily_panels_v1.meta.json").read_text(encoding="utf-8"))
    d = np.load(require_within_trading_data(cache / "daily_panels_v1.npz"))
    idx = d["spot_index_ms"]
    fields = {k: d[f"spot_{k}"] for k in ("opens", "highs", "lows", "closes", "volume", "qvol_eff", "settlements", "funding")}
    return H.CryptoPanel(universe="spot", symbols=SYMS, index_ms=idx,
                         dates=pd.to_datetime(idx, unit="ms", utc=True),
                         btc_2022=meta["panels"]["spot"]["btc_2022"], btc_2018=meta["panels"]["spot"]["btc_2018"], **fields)


def slice_panel(p: H.CryptoPanel, s: int) -> H.CryptoPanel:
    return dataclasses.replace(
        p, index_ms=p.index_ms[s:], dates=p.dates[s:], opens=p.opens[s:], closes=p.closes[s:],
        settlements=p.settlements[s:], highs=p.highs[s:], lows=p.lows[s:], volume=p.volume[s:],
        qvol_eff=p.qvol_eff[s:], funding=p.funding[s:],
    )


def targets_for(panel: H.CryptoPanel, days: np.ndarray) -> np.ndarray:
    return R3.c28_spot_sharpe_dualmom_vt(panel.signal_frame(), days, LB, TV)


def run_cell(panel, days, targets, name):
    fee, lag = H.SCENARIOS[name]
    path, _, _ = H.simulate_weights(panel, days, targets, fee, lag, long_only=True)
    sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
    return sc.get("net_return"), H.nav_series(path, panel.dates)


def cmd_parity() -> int:
    data = load_spot("2023-11")
    p = train_panel(data)
    days = np.arange(WARM, p.n_complete, STEP)
    t = targets_for(p, days)
    res = {n: run_cell(p, days, t, n) for n in H.SCENARIOS}
    fz = frozen_panel()
    fdays = np.arange(WARM, fz.n_complete, STEP)
    _, fnav = run_cell(fz, fdays, targets_for(fz, fdays), "base")
    nav = res["base"][1]
    both = pd.concat([nav.pct_change(), fnav.pct_change()], axis=1, keys=["rebuilt", "frozen"]).dropna()
    corr = float(both.corr().iloc[0, 1])
    net = res["base"][0]
    rel = abs(net - REPORTED["base"]) / REPORTED["base"]
    passed = rel <= PARITY_TOL and corr >= PARITY_CORR
    payload = {
        "status": "PASS" if passed else "NOT_EVALUABLE",
        "rule": "C28-06 CR-SPOT-SHARPE-DUALMOM lookback=21 target_vol=0.22 warmup=50 step=5 long_only top3",
        "reported_training": REPORTED, "rebuilt_net_base": _fin(net),
        "rebuilt_net_cost_2x": _fin(res["cost_2x"][0]), "rebuilt_net_delay_1bar": _fin(res["delay_1bar"][0]),
        "rel_diff_base": _fin(rel), "tolerance_rel": PARITY_TOL,
        "corr_daily_nav_vs_frozen_cache": _fin(corr), "corr_threshold": PARITY_CORR,
        "rebuilt_n_complete_days": int(p.n_complete), "frozen_cache_n_complete_days": int(fz.n_complete),
        "train_span": ["2018-07-01", "2023-11-05 (complete days), terminal open 2023-11-06"],
        "data": {"spot_1d_dirs": SPOT_DIRS, "frozen_reference": "trading_data/cache/hx_coin/daily_panels_v1.npz (1m-reduced)"},
        "deviations": [
            "TRXUSDT 1d klines were absent from both local spot 1d archives; fetched from data.binance.vision (101 monthly zips, sha256 CHECKSUM verified) into external/crypto/binance_um_v9_c28/spot_1d_TRXUSDT",
            "panel built from 1d klines, not from the 1m-reduced daily bars of the frozen cache (the gate compares the two)",
        ],
    }
    out = require_within_trading_data(_td() / OUT_DIR / "parity.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"parity={payload['status']} net_base={net:.4f} reported={REPORTED['base']:.4f} rel={rel:.4f} corr={corr:.4f}")
    return 0 if passed else 2


def circular_shift_schedule(days, targets, start, span, shift_k):
    """Copied verbatim from nulltest_us.circular_shift_schedule (same circular-shift null)."""
    offsets = days - start
    if shift_k % span == 0:
        return days.copy(), targets.copy()
    shifted = (offsets + shift_k) % span
    order = np.argsort(shifted, kind="stable")
    v_sorted = shifted[order]
    t_sorted = targets[order]
    if v_sorted[0] != 0:
        src_off = (span - (shift_k % span)) % span
        idx_init = int(np.searchsorted(offsets, src_off, side="right")) - 1
        idx_init = max(0, min(idx_init, len(targets) - 1))
        v_sorted = np.concatenate(([0], v_sorted))
        t_sorted = np.vstack((targets[idx_init:idx_init + 1], t_sorted))
    return v_sorted + start, t_sorted


def period_returns(nav: pd.Series) -> list[float]:
    out = []
    for a, b in PERIODS:
        a_ts, b_ts = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
        end_v = nav[nav.index < b_ts].iloc[-1]
        before = nav[nav.index < a_ts]
        start_v = before.iloc[-1] if len(before) else 1.0
        out.append(float(end_v / start_v - 1.0))
    return out


def cmd_window() -> int:
    par_path = require_within_trading_data(_td() / OUT_DIR / "parity.json")
    if not par_path.is_file() or json.loads(par_path.read_text(encoding="utf-8"))["status"] != "PASS":
        print("parity not PASS: window NOT computed (NOT_EVALUABLE)")
        return 2
    res_path = require_within_trading_data(_td() / OUT_DIR / "result.json")
    if res_path.exists():
        print("result.json exists: window already run once")
        return 3
    data = load_spot("2026-11")
    full = window_panel(data)
    s = int(np.searchsorted(full.index_ms, WIN_START))
    if full.index_ms[s] != WIN_START:
        raise ValueError("window start not on grid")
    win = slice_panel(full, s)
    sf_days_total = full.n_complete
    offsets = []
    navs, starts, targets_by_o, days_by_o = [], [], [], []
    for o in range(STEP):
        days_abs = np.arange(s + o, sf_days_total, STEP)
        t = targets_for(full, days_abs)
        days_w = days_abs - s
        row = {"offset": o, "start_day_index": int(days_w[0])}
        for n in H.SCENARIOS:
            net, nav = run_cell(win, days_w, t, n)
            row[n] = _fin(net)
            if n == "base":
                navs.append(nav)
                row["periods"] = period_returns(nav)
        offsets.append(row)
        starts.append(int(days_w[0]))
        targets_by_o.append(t)
        days_by_o.append(days_w)

    def mean_of(key):
        return float(np.mean([r[key] for r in offsets]))

    base_mean, c2_mean, dl_mean = mean_of("base"), mean_of("cost_2x"), mean_of("delay_1bar")
    period_mean = [float(np.mean([r["periods"][k] for r in offsets])) for k in range(len(PERIODS))]

    obs = base_mean
    rng = random.Random(SEED)
    min_span = min((len(win.opens) - 2) - st for st in starts)
    shifts = rng.sample(range(1, min_span), N_SHIFTS)
    null = np.empty(N_SHIFTS)
    for i, k in enumerate(shifts):
        vals = []
        for st, d, t in zip(starts, days_by_o, targets_by_o):
            span = (len(win.opens) - 2) - st
            d_k, t_k = circular_shift_schedule(d, t, st, span, k)
            vals.append(_net_of(win, d_k, t_k, "base"))
        null[i] = float(np.mean(vals))
    p = float((1 + np.sum(null >= obs)) / (N_SHIFTS + 1))

    btc_i = win.symbols.index(BTC)
    btc_hold = float(win.closes[-1, btc_i] / win.opens[0, btc_i] - 1.0)
    btc_close = pd.Series(win.closes[:, btc_i], index=win.dates)
    btc_ret = btc_close.pct_change()
    btc_ret.iloc[0] = win.closes[0, btc_i] / win.opens[0, btc_i] - 1.0
    sleeve_nav = pd.concat(navs, axis=1).mean(axis=1)
    sleeve_ret = sleeve_nav.pct_change()
    sleeve_ret.iloc[0] = sleeve_nav.iloc[0] - 1.0
    half = float(np.prod(1.0 + 0.5 * sleeve_ret.to_numpy() + 0.5 * btc_ret.to_numpy()) - 1.0)

    g1 = base_mean > 0
    g2 = c2_mean > 0 and dl_mean > 0
    g4 = sum(v > 0 for v in period_mean) >= 2
    if g1 and g2 and g4 and p < 0.05:
        decision = "HOLM_PENDING (needs the other four family p-values; FORWARD_CANDIDATE only if Holm at 0.05 holds)"
    else:
        decision = "REJECT"
    payload = {
        "candidate": "C28-06", "status": "COMPUTED_ONCE", "parity": "PASS",
        "window": {"trade_from": "2023-11-01", "last_complete_day": "2026-11-30",
                   "terminal_mark": "2026-11-30 close (synthetic 2026-12-01 open row)"},
        "offsets": offsets,
        "G1_base_net_mean": _fin(base_mean), "G1_pass": bool(g1),
        "G2_cost_2x_net_mean": _fin(c2_mean), "G2_delay_1bar_net_mean": _fin(dl_mean), "G2_pass": bool(g2),
        "G3_p_one_sided": _fin(p), "G3_obs_net_mean": _fin(obs), "G3_null_shifts": N_SHIFTS,
        "G3_null_median": _fin(np.median(null)),
        "G4_period_means": [_fin(v) for v in period_mean], "G4_periods": PERIODS, "G4_pass": bool(g4),
        "family_known_p": {"V8_funding_2d": 0.044, "C28_06": _fin(p)},
        "holm": "needs C1, C2, C3 p-values; not computed here",
        "btc_hold_net": _fin(btc_hold), "btc_plus_half_sleeve_net": _fin(half),
        "decision": decision,
        "caveats": [
            "window overlaps the 2023-11-01..11-05 part of the training span (per the prereg start)",
            "terminal liquidation at the 2026-11-30 close",
            "offsets are the first 5 rebalance start days inside the window, averaged",
            "period 3 covers 2025-11-01..2026-11-30 (13 months, includes the 2026-11 tail)",
            "prices loaded before for other hypotheses: a pass is a candidate, not confirmation",
        ],
    }
    res_path.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"G1={g1} G2={g2} G4={g4} p={p:.4f} base_mean={base_mean:.4f} decision={decision}")
    return 0


def _net_of(panel, d, t, name):
    fee, lag = H.SCENARIOS[name]
    path, _, _ = H.simulate_weights(panel, d, t, fee, lag, long_only=True)
    return lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)["net_return"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["parity", "window"])
    a = ap.parse_args(argv)
    return cmd_parity() if a.step == "parity" else cmd_window()


if __name__ == "__main__":
    raise SystemExit(main())
