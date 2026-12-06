"""Lane H10: Delisted / collapsed crypto panel diagnostic (TRAIN <= 2023-11-06, denominator +0).

Evaluates the 4 fixed H5 candidates (NO new grid search, fixed parameters only):
  - C12-08 (CR-DISP-SHARPE-LS, lb=30, disp_pct=0.4, UM universe)
  - C28-06 (CR-SPOT-SHARPE-DUALMOM, lb=21, target_vol=0.22, Spot universe)
  - I37-05 (NEWI-37, breakout_days=25, exit_days=10, UM universe)
  - I06-05 (NEWI-06, vol_accel_min=1.25, ami_ratio_max=0.85, UM universe)

Imports frozen runners (i_crypto_lane_s, i_crypto_lane_p_r2) and hx_coin/plugins read-only.
Uses strictly local pre-cutoff (<= 2023-11-06 00:00 UTC) Kraken Spot OHLCVT data inside
TRADING_DATA_DIR/external/crypto/kraken/ohlcvt_full_2026-09-30/Kraken_OHLCVT_Full.zip as a
local survivorship/collapse stress-test proxy (0 downloads, 0 cost, 0 post-cutoff bytes read).
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import datetime
import json
import os
from pathlib import Path
import sys
from typing import Any
import zipfile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, str(_p))

from research_paths import require_trading_data_dir, require_within_trading_data
import hx_coin as H  # read-only import
import i_crypto_lane_p_r2 as lane_p  # frozen runner, read-only import
import i_crypto_lane_s as lane_s  # frozen runner, read-only import
import plugins_coin as pc1  # read-only import
import plugins_coin_r3 as pc3  # read-only import

CUTOFF_SEC = int(datetime.datetime(2023, 11, 6, 0, 0, 0, tzinfo=datetime.timezone.utc).timestamp())
LAST_OPEN_MS = lane_s.LAST_OPEN
TRAIN_CUTOFF_MS = lane_s.TRAIN_CUTOFF
SCENARIOS = lane_s.SCENARIOS

KRAKEN_ZIP_REL = Path("external/crypto/kraken/ohlcvt_full_2026-09-30/Kraken_OHLCVT_Full.zip")

# Binance pre-cutoff delisting / collapse cohort available locally in Kraken_OHLCVT_Full.zip
# Each tuple: (canonical_sym, kraken_pair, binance_delist_date_or_None, category)
DELIST_UM_SPECS: tuple[tuple[str, str, str | None, str], ...] = (
    ("LUNAUSD", "LUNAUSD", "2022-05-13", "um_delist_collapse"),
    ("SRMUSD", "SRMUSD", "2022-11-28", "um_delist_collapse"),
    ("RAYUSD", "RAYUSD", "2022-11-28", "um_delist_collapse"),
    ("KEEPUSD", "KEEPUSD", "2022-02-28", "um_delist_migration"),
    ("SCUSD", "SCUSD", "2022-06-27", "um_delist_halt"),
)

DELIST_EXTRA_COLLAPSE_SPECS: tuple[tuple[str, str, str | None, str], ...] = (
    ("MIRUSD", "MIRUSD", "2022-12-27", "spot_delist_collapse"),
    ("TRIBEUSD", "TRIBEUSD", "2022-11-28", "kraken_and_binance_delist"),
    ("REPV2USD", "REPV2USD", "2022-12-27", "spot_delist_collapse"),
    ("OMGUSD", "OMGUSD", None, "severe_collapse_98pct"),
    ("WAVESUSD", "WAVESUSD", None, "severe_collapse_98pct"),
)

DELIST_SPOT_SPECS: tuple[tuple[str, str, str | None, str], ...] = (
    ("LUNAUSD", "LUNAUSD", "2022-05-13", "spot_delist_collapse"),
    ("USTUSD", "USTUSD", "2022-05-13", "spot_delist_collapse"),
    ("SRMUSD", "SRMUSD", "2022-11-28", "spot_delist_collapse"),
    ("RAYUSD", "RAYUSD", "2022-11-28", "um_delist_collapse"),
    ("MIRUSD", "MIRUSD", "2022-12-27", "spot_delist_collapse"),
    ("TRIBEUSD", "TRIBEUSD", "2022-11-28", "kraken_and_binance_delist"),
    ("REPV2USD", "REPV2USD", "2022-12-27", "spot_delist_collapse"),
    ("KEEPUSD", "KEEPUSD", "2022-02-28", "spot_delist_migration"),
    ("NANOUSD", "NANOUSD", "2022-01-21", "spot_delist_rebrand"),
    ("MULTIUSD", "MULTIUSD", None, "severe_collapse_95pct"),
)

FALLEN_2018_SPECS: tuple[tuple[str, str, str | None, str], ...] = (
    ("DASHUSD", "DASHUSD", None, "fallen_2018_major_98pct"),
    ("ZECUSD", "ZECUSD", None, "fallen_2018_major_99pct"),
    ("EOSUSD", "EOSUSD", None, "fallen_2018_major_98pct"),
    ("REPUSD", "REPUSD", "2022-12-27", "fallen_2018_delisted"),
    ("OMGUSD", "OMGUSD", None, "severe_collapse_98pct"),
    ("WAVESUSD", "WAVESUSD", None, "severe_collapse_98pct"),
)


@dataclass(frozen=True)
class DynamicPanel:
    """CryptoPanel extended with dynamic listing/delisting masks."""
    panel: H.CryptoPanel
    tradable: np.ndarray            # (T+1, N) bool: True when a bar exists and is tradable
    mark_opens: np.ndarray          # (T+1, N) float: tradable open or last valid close while active
    mark_closes: np.ndarray         # (T+1, N) float: tradable close or last valid close while active
    delist_day: tuple[int | None, ...]  # last active day index (< T) if halted before LAST_OPEN, else None
    injected: tuple[str, ...]
    coin_meta: dict[str, dict[str, Any]]


def _trading_data_root() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def read_kraken_daily_strict_train(zip_path: Path, pair: str) -> pd.DataFrame:
    """Read Kraken *_1440.csv strictly <= 2023-11-06 00:00 UTC (breaks before post-cutoff)."""
    zip_path = require_within_trading_data(zip_path)
    fn = f"{pair}_1440.csv"
    rows: list[tuple[int, float, float, float, float, float]] = []
    with zipfile.ZipFile(zip_path) as zf:
        if fn not in zf.namelist():
            raise FileNotFoundError(f"{fn} not found in {zip_path}")
        with zf.open(fn) as stream:
            for raw in stream:
                parts = raw.split(b",")
                if len(parts) < 6:
                    continue
                ts = int(parts[0])
                if ts > CUTOFF_SEC:
                    break
                o, h, l, c, v = (
                    float(parts[1]), float(parts[2]), float(parts[3]),
                    float(parts[4]), float(parts[5]),
                )
                if not (np.isfinite(o) and np.isfinite(h) and np.isfinite(l)
                        and np.isfinite(c) and np.isfinite(v) and l > 0 and v >= 0):
                    raise ValueError(f"invalid Kraken OHLCV row in {pair} at ts={ts}")
                rows.append((ts, o, h, l, c, v))
    if not rows:
        raise ValueError(f"no pre-cutoff rows for {pair}")
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    if int(df["ts"].max()) > CUTOFF_SEC:
        raise ValueError(f"holdout violation in {pair}")
    if (np.diff(df["ts"].to_numpy(dtype=np.int64)) <= 0).any():
        df = df.drop_duplicates(subset=["ts"], keep="last").sort_values("ts")
    df["ms"] = df["ts"].astype(np.int64) * 1000
    return df.set_index("ms")


def wrap_base_panel(base: H.CryptoPanel) -> DynamicPanel:
    """Wrap an unmodified CryptoPanel as a DynamicPanel (all days tradable, no delistings)."""
    n_days, n_syms = base.opens.shape
    return DynamicPanel(
        panel=base,
        tradable=np.ones((n_days, n_syms), dtype=bool),
        mark_opens=base.opens.copy(),
        mark_closes=base.closes.copy(),
        delist_day=(None,) * n_syms,
        injected=(),
        coin_meta={},
    )


def build_augmented_panel(
    base: H.CryptoPanel,
    specs: tuple[tuple[str, str, str | None, str], ...],
    apply_delist_halt: bool,
    kraken_zip: Path | None = None,
) -> DynamicPanel:
    """Append local Kraken Spot coins onto a base CryptoPanel with strict causal listing/delisting."""
    if not specs:
        return wrap_base_panel(base)
    zpath = require_within_trading_data(kraken_zip or (_trading_data_root() / KRAKEN_ZIP_REL))
    idx_ms = base.index_ms
    n_tot = len(idx_ms)        # T + 1 (includes LAST_OPEN)
    n_comp = base.n_complete   # T
    n_base = len(base.symbols)
    n_add = len(specs)

    opens = np.full((n_tot, n_base + n_add), np.nan, dtype=float)
    highs = np.full((n_comp, n_base + n_add), np.nan, dtype=float)
    lows = np.full((n_comp, n_base + n_add), np.nan, dtype=float)
    closes = np.full((n_tot, n_base + n_add), np.nan, dtype=float)
    volume = np.full((n_comp, n_base + n_add), np.nan, dtype=float)
    qvol_eff = np.full((n_comp, n_base + n_add), np.nan, dtype=float)
    settlements = np.zeros((n_tot, 3, n_base + n_add), dtype=float)
    funding = np.zeros((n_comp, n_base + n_add), dtype=float)

    tradable = np.zeros((n_tot, n_base + n_add), dtype=bool)
    mark_opens = np.full((n_tot, n_base + n_add), np.nan, dtype=float)
    mark_closes = np.full((n_tot, n_base + n_add), np.nan, dtype=float)

    opens[:, :n_base] = base.opens
    highs[:, :n_base] = base.highs
    lows[:, :n_base] = base.lows
    closes[:, :n_base] = base.closes
    volume[:, :n_base] = base.volume
    qvol_eff[:, :n_base] = base.qvol_eff
    settlements[:, :, :n_base] = base.settlements
    funding[:, :n_base] = base.funding
    tradable[:, :n_base] = True
    mark_opens[:, :n_base] = base.opens
    mark_closes[:, :n_base] = base.closes

    ms_to_pos = {int(ms): i for i, ms in enumerate(idx_ms)}
    delist_days: list[int | None] = [None] * n_base
    coin_meta: dict[str, dict[str, Any]] = {}
    new_syms: list[str] = list(base.symbols)

    for k, (sym, kraken_pair, halt_date, category) in enumerate(specs):
        col = n_base + k
        new_syms.append(sym)
        df = read_kraken_daily_strict_train(zpath, kraken_pair)
        halt_ms = None
        if apply_delist_halt and halt_date is not None:
            halt_ms = int(pd.Timestamp(halt_date, tz="UTC").value // 10**6)
            df = df.loc[df.index <= halt_ms]
        # Align to panel index_ms
        in_panel = df.loc[df.index.isin(ms_to_pos)]
        if in_panel.empty:
            delist_days.append(None)
            coin_meta[sym] = {"status": "empty_in_window", "category": category}
            continue

        positions = [ms_to_pos[int(m)] for m in in_panel.index]
        first_p, last_p = min(positions), max(positions)

        for ms_val, row in in_panel.iterrows():
            p = ms_to_pos[int(ms_val)]
            tradable[p, col] = True
            opens[p, col] = float(row["open"])
            closes[p, col] = float(row["open"]) if p == n_comp else float(row["close"])
            mark_opens[p, col] = opens[p, col]
            mark_closes[p, col] = closes[p, col]
            if p < n_comp:
                highs[p, col] = float(row["high"])
                lows[p, col] = float(row["low"])
                vol = float(row["volume"])
                volume[p, col] = vol
                qv = vol * float(row["close"])
                qvol_eff[p, col] = qv if qv > 0 else np.nan

        # Carry mark-to-market across rare internal 0-trade gaps (between first_p and last_p ONLY)
        # Note: opens/closes/highs/lows remain NaN on missing days so no signals or fills occur.
        last_px = np.nan
        for p in range(first_p, last_p + 1):
            if tradable[p, col]:
                last_px = mark_closes[p, col]
            elif np.isfinite(last_px):
                mark_opens[p, col] = last_px
                mark_closes[p, col] = last_px

        # Delisting day: if last active day is strictly before final liquidation day (n_comp)
        d_day = last_p if last_p < n_comp else None
        delist_days.append(d_day)

        c_vals = in_panel["close"].to_numpy(dtype=float)
        peak = float(np.max(c_vals))
        peak_i = int(np.argmax(c_vals))
        min_after = float(np.min(c_vals[peak_i:]))
        coin_meta[sym] = {
            "kraken_pair": kraken_pair,
            "category": category,
            "first_date": base.dates[first_p].strftime("%Y-%m-%d"),
            "last_date": base.dates[last_p].strftime("%Y-%m-%d"),
            "n_tradable_days": int(len(in_panel)),
            "internal_missing_days": int((last_p - first_p + 1) - len(in_panel)),
            "delist_halt_applied": bool(apply_delist_halt and halt_date is not None),
            "delist_day_idx": d_day,
            "peak_close": peak,
            "min_after_peak": min_after,
            "max_dd_in_panel": float(min_after / peak - 1.0) if peak > 0 else 0.0,
            "last_close": float(c_vals[-1]),
            "funding_assumption": "zero_spot_proxy",
        }

    panel = H.CryptoPanel(
        universe=base.universe,
        symbols=tuple(new_syms),
        index_ms=base.index_ms,
        dates=base.dates,
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=volume,
        qvol_eff=qvol_eff,
        settlements=settlements,
        funding=funding,
        btc_2022=base.btc_2022,
        btc_2018=base.btc_2018,
    )
    return DynamicPanel(
        panel=panel,
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=tuple(delist_days),
        injected=tuple(s[0] for s in specs),
        coin_meta=coin_meta,
    )


# ---------------------------------------------------------------------------
# Dynamic-universe simulators (exact parity with frozen runners on base panel)
# ---------------------------------------------------------------------------
def _safe_dot(qty: np.ndarray, prices: np.ndarray) -> float:
    nz = qty != 0.0
    if not nz.any():
        return 0.0
    return float(np.dot(qty[nz], prices[nz]))


def simulate_weights_dynamic(
    dp: DynamicPanel,
    days: np.ndarray,
    targets: np.ndarray,
    fee: float,
    lag: int,
    long_only: bool = False,
    delist_long_haircut: float = 0.0,
) -> tuple[lane_s.PathResult, float, float, list[dict[str, Any]]]:
    """Delisting-aware weight simulator; exact <1e-12 parity with hx_coin.simulate_weights on full panels."""
    panel = dp.panel
    opens, closes, settlements = panel.opens, panel.closes, panel.settlements
    tradable = dp.tradable
    m_opens, m_closes = dp.mark_opens, dp.mark_closes
    delist_day = dp.delist_day
    final = len(opens) - 1
    n_syms = opens.shape[1]

    targets = np.asarray(targets, dtype=float)
    if targets.shape != (len(days), n_syms) or not np.isfinite(targets).all():
        raise ValueError("invalid target weights shape or non-finite values")
    if long_only:
        if (targets < -1e-12).any() or (targets.sum(axis=1) > 1.0 + 1e-9).any():
            raise ValueError("long_only weights must be >= 0 and sum <= 1")
    else:
        if (np.abs(targets).sum(axis=1) > 1.0 + 1e-9).any():
            raise ValueError("gross weight sum(|w|) must be <= 1")

    orders = {
        int(d) + lag: targets[k]
        for k, d in enumerate(days)
        if int(d) + lag < final
    }
    realized_equity = 1.0
    qty = np.zeros(n_syms, dtype=float)
    result = lane_s.PathResult([], [], [])
    turnover = 0.0
    active_days = 0
    delist_events: list[dict[str, Any]] = []

    ep_active = [False] * n_syms
    ep_cf = [0.0] * n_syms
    ep_fund = [0.0] * n_syms
    ep_peak = [0.0] * n_syms

    def _close_ep(i: int, old_q: float, price: float) -> None:
        ep_cf[i] += old_q * price - abs(old_q) * price * fee
        pnl = ep_cf[i] - ep_fund[i]
        margin = max(ep_peak[i], 1e-12)
        result.trades.append((float(pnl), float(margin), i))
        ep_active[i] = False
        ep_cf[i] = 0.0
        ep_fund[i] = 0.0
        ep_peak[i] = 0.0

    for day in range(final + 1):
        if np.any(qty != 0.0):
            nz = qty != 0.0
            pay0 = np.zeros(n_syms, dtype=float)
            pay0[nz] = qty[nz] * settlements[day, 0, nz]
            realized_equity -= float(pay0.sum())
            for i in range(n_syms):
                if ep_active[i]:
                    ep_fund[i] += float(pay0[i])

        if day == final:
            nz = qty != 0.0
            liq_notional = float(np.abs(qty[nz] * m_opens[day, nz]).sum()) if nz.any() else 0.0
            nav_open_pre = realized_equity + _safe_dot(qty, m_opens[day])
            if nav_open_pre > 0:
                turnover += liq_notional / nav_open_pre
            nav_final = nav_open_pre - liq_notional * fee
            for i in range(n_syms):
                if ep_active[i]:
                    _close_ep(i, float(qty[i]), float(m_opens[day, i]))
            result.nav.append(float(nav_final))
            if nav_final <= 0 or not np.isfinite(nav_final):
                result.failed = True
            break

        nav_open = realized_equity + _safe_dot(qty, m_opens[day])
        if nav_open <= 0 or not np.isfinite(nav_open):
            result.failed = True
            return result, 0.0, 0.0, delist_events

        if day in orders:
            raw_tw = orders[day].copy()
            # Cannot open/adjust into non-tradable symbols on fill day
            cur_notional = np.zeros(n_syms, dtype=float)
            for i in range(n_syms):
                if qty[i] != 0.0:
                    cur_notional[i] = qty[i] * m_opens[day, i]
            cur_w = cur_notional / nav_open

            target_w = raw_tw.copy()
            for i in range(n_syms):
                if not tradable[day, i]:
                    # Keep existing position unchanged if internal gap; block new entry
                    target_w[i] = cur_w[i] if qty[i] != 0.0 else 0.0

            rem = H._rebalance_fixed_point(cur_w, target_w, fee)
            if rem <= 0 or not np.isfinite(rem):
                result.failed = True
                return result, 0.0, 0.0, delist_events

            desired_notional = np.zeros(n_syms, dtype=float)
            new_qty = qty.copy()
            traded = 0.0
            for i in range(n_syms):
                if tradable[day, i]:
                    dn = (rem * nav_open) * target_w[i]
                    desired_notional[i] = dn
                    traded += abs(dn - cur_notional[i])
                    new_qty[i] = dn / opens[day, i]
                else:
                    desired_notional[i] = cur_notional[i]

            turnover += traded / nav_open
            entries_now = 0
            for i in range(n_syms):
                if not tradable[day, i]:
                    continue
                oq, nq, px = float(qty[i]), float(new_qty[i]), float(opens[day, i])
                if not ep_active[i]:
                    if abs(nq) > 1e-12:
                        ep_active[i] = True
                        ep_cf[i] = -nq * px - abs(nq) * px * fee
                        ep_fund[i] = 0.0
                        ep_peak[i] = abs(nq) * px
                        entries_now += 1
                else:
                    if abs(nq) <= 1e-12:
                        _close_ep(i, oq, px)
                    elif oq * nq < 0.0:
                        _close_ep(i, oq, px)
                        ep_active[i] = True
                        ep_cf[i] = -nq * px - abs(nq) * px * fee
                        ep_fund[i] = 0.0
                        ep_peak[i] = abs(nq) * px
                        entries_now += 1
                    else:
                        dq = nq - oq
                        ep_cf[i] += -dq * px - abs(dq) * px * fee
                        ep_peak[i] = max(ep_peak[i], abs(nq) * px)

            qty = new_qty
            nav_after = nav_open - fee * traded
            realized_equity = nav_after - _safe_dot(qty, m_opens[day])
            if entries_now > result.max_bar_entries:
                result.max_bar_entries = entries_now
            conc = int(np.count_nonzero(np.abs(qty) > 1e-12))
            if conc > result.max_concurrent:
                result.max_concurrent = conc

        if np.any(qty != 0.0):
            active_days += 1
            nz = qty != 0.0
            pay12 = np.zeros(n_syms, dtype=float)
            pay12[nz] = qty[nz] * (settlements[day, 1, nz] + settlements[day, 2, nz])
            realized_equity -= float(pay12.sum())
            for i in range(n_syms):
                if ep_active[i]:
                    ep_fund[i] += float(pay12[i])

        # Forced liquidation at close of delisting day for any position still open
        for i in range(n_syms):
            if delist_day[i] == day and abs(qty[i]) > 1e-12:
                oq = float(qty[i])
                last_c = float(m_closes[day, i])
                exec_px = last_c * (1.0 - delist_long_haircut) if oq > 0 else last_c
                liq_notional = abs(oq) * exec_px
                realized_equity += oq * exec_px - liq_notional * fee
                if ep_active[i]:
                    _close_ep(i, oq, exec_px)
                delist_events.append({
                    "symbol": panel.symbols[i],
                    "day": int(day),
                    "date": panel.dates[day].strftime("%Y-%m-%d"),
                    "side": "long" if oq > 0 else "short",
                    "last_close": last_c,
                    "exec_price": exec_px,
                    "haircut": delist_long_haircut if oq > 0 else 0.0,
                })
                qty[i] = 0.0

        closing = realized_equity + _safe_dot(qty, m_closes[day])
        result.nav.append(float(closing))
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result, 0.0, 0.0, delist_events

    first_day = min(orders) if orders else 0
    span = max(1, final - first_day)
    ann_turn = float(turnover / 2.0 * 365.0 / span)
    active_frac = float(active_days / max(1, final))
    return result, ann_turn, active_frac, delist_events


def signals_newi37_dynamic(
    sf: H.SignalFrame,
    breakout_days: int,
    exit_days: int,
):
    """Dynamic-universe exact equivalent of lane_p.signals_newi37 (handles NaN pre-list/post-delist)."""
    highs, lows, closes = sf.highs, sf.lows, sf.closes
    n_days, n_syms = closes.shape
    btc_idx = sf.btc_idx
    alt_indices = tuple(i for i in range(n_syms) if i != btc_idx)
    alt_symbols = tuple(sf.symbols[i] for i in alt_indices)
    n_alts = len(alt_indices)
    alt_arr = np.asarray(alt_indices, dtype=int)

    ret = np.full_like(closes, np.nan, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ret[1:] = closes[1:] / closes[:-1] - 1.0
    tr = lane_p._true_range(highs, lows, closes)

    exits = np.zeros((n_days, n_alts), dtype=bool)
    entries = np.zeros((n_days, n_alts), dtype=np.int8)
    entry_betas = np.full((n_days, n_alts), np.nan, dtype=float)
    in_sig = np.zeros(n_alts, dtype=np.int8)

    for t in range(lane_p.BETA_WINDOW_37, n_days):
        exited_today = np.zeros(n_alts, dtype=bool)
        ex_low = lows[t - exit_days : t, alt_arr].min(axis=0)
        ex_high = highs[t - exit_days : t, alt_arr].max(axis=0)
        cur_close = closes[t, alt_arr]
        for a in range(n_alts):
            if in_sig[a] != 0 and not np.isfinite(cur_close[a]):
                # Delisted / missing bar resets signal state
                exits[t, a] = True
                in_sig[a] = 0
                exited_today[a] = True
            elif in_sig[a] == 1 and np.isfinite(ex_low[a]) and cur_close[a] < ex_low[a]:
                exits[t, a] = True
                in_sig[a] = 0
                exited_today[a] = True
            elif in_sig[a] == -1 and np.isfinite(ex_high[a]) and cur_close[a] > ex_high[a]:
                exits[t, a] = True
                in_sig[a] = 0
                exited_today[a] = True

        x = ret[t - lane_p.BETA_WINDOW_37 + 1 : t + 1, btc_idx]
        var_x = float(np.var(x, ddof=1)) if np.isfinite(x).all() else np.nan
        if not np.isfinite(var_x) or var_x <= 0:
            continue
        y = ret[t - lane_p.BETA_WINDOW_37 + 1 : t + 1, alt_arr]
        xc = x - x.mean()
        yc = y - y.mean(axis=0)
        raw_beta = (xc[:, None] * yc).sum(axis=0) / ((lane_p.BETA_WINDOW_37 - 1) * var_x)
        beta = np.where(np.isfinite(raw_beta), np.clip(raw_beta, -lane_p.BETA_CLIP_37, lane_p.BETA_CLIP_37), np.nan)

        active = int(np.count_nonzero(in_sig))
        slots = min(lane_p.MAX_DAILY_ENTRIES_37, lane_p.K_MAX_37 - active)
        if slots <= 0:
            continue
        atr20 = tr[t - lane_p.ATR_WINDOW_37 + 1 : t + 1, alt_arr].mean(axis=0)
        ch_high = highs[t - breakout_days : t, alt_arr].max(axis=0)
        ch_low = lows[t - breakout_days : t, alt_arr].min(axis=0)
        cands = []
        for a in range(n_alts):
            if in_sig[a] != 0 or exited_today[a]:
                continue
            if not (np.isfinite(cur_close[a]) and np.isfinite(atr20[a]) and atr20[a] > 0
                    and np.isfinite(beta[a]) and np.isfinite(ch_high[a]) and np.isfinite(ch_low[a])):
                continue
            if cur_close[a] > ch_high[a]:
                strength = (cur_close[a] - ch_high[a]) / atr20[a]
                cands.append((-float(strength), alt_symbols[a], a, 1))
            elif cur_close[a] < ch_low[a]:
                strength = (ch_low[a] - cur_close[a]) / atr20[a]
                cands.append((-float(strength), alt_symbols[a], a, -1))
        cands.sort()
        for _, _, a, direction in cands[:slots]:
            entries[t, a] = direction
            entry_betas[t, a] = float(beta[a])
            in_sig[a] = direction
    return exits, entries, entry_betas, alt_indices, alt_symbols


def simulate_newi37_dynamic(
    dp: DynamicPanel,
    exits: np.ndarray,
    entries: np.ndarray,
    entry_betas: np.ndarray,
    alt_indices: tuple[int, ...],
    fee: float,
    lag: int,
    delist_long_haircut: float = 0.0,
) -> tuple[lane_p.PathResult, list[dict[str, Any]]]:
    """Delisting-aware exact equivalent of lane_p.simulate_newi37."""
    panel = dp.panel
    btc_idx = panel.symbols.index(H.BTC_SYMBOL)
    opens, closes, settlements = panel.opens, panel.closes, panel.settlements
    m_opens, m_closes = dp.mark_opens, dp.mark_closes
    tradable = dp.tradable
    delist_day = dp.delist_day

    cash = 1.0
    positions: dict[int, lane_p.PairedPosition] = {}
    result = lane_p.PathResult([], [], [])
    delist_events: list[dict[str, Any]] = []
    final = len(opens) - 1
    n_alts = len(alt_indices)

    def _close_p(alt_pos_idx: int, alt_p: float, btc_p: float, day: int) -> float:
        pos = positions.pop(alt_pos_idx)
        exit_fee = (abs(pos.alt_qty) * alt_p + abs(pos.btc_qty) * btc_p) * fee
        val = (pos.total_margin
               + pos.alt_qty * (alt_p - pos.alt_entry)
               + pos.btc_qty * (btc_p - pos.btc_entry))
        pnl = (pos.alt_qty * (alt_p - pos.alt_entry)
               + pos.btc_qty * (btc_p - pos.btc_entry)
               - pos.funding - pos.entry_fee - exit_fee)
        result.trades.append((pnl, pos.total_margin, alt_pos_idx))
        result.fills.append((day, alt_pos_idx, "exit", alt_p, pos.alt_qty, btc_p, pos.btc_qty))
        return val - exit_fee

    def _pos_val(pos: lane_p.PairedPosition, px_row: np.ndarray) -> float:
        return (pos.total_margin
                + pos.alt_qty * (float(px_row[pos.alt_idx]) - pos.alt_entry)
                + pos.btc_qty * (float(px_row[btc_idx]) - pos.btc_entry))

    for day in range(final + 1):
        for pos in positions.values():
            pay = pos.alt_qty * settlements[day, 0, pos.alt_idx] + pos.btc_qty * settlements[day, 0, btc_idx]
            pos.funding += pay
            cash -= pay
        if day == final:
            for a in sorted(list(positions)):
                pos = positions[a]
                cash += _close_p(a, float(m_opens[day, pos.alt_idx]), float(m_opens[day, btc_idx]), day)
            result.nav.append(cash)
            if cash <= 0 or not np.isfinite(cash):
                result.failed = True
            return result, delist_events

        sig_day = day - lag
        if sig_day >= 0:
            for a in sorted(list(positions)):
                pos = positions[a]
                if exits[sig_day, a] and tradable[day, pos.alt_idx]:
                    cash += _close_p(a, float(opens[day, pos.alt_idx]), float(opens[day, btc_idx]), day)

        nav = cash + sum(_pos_val(pos, m_opens[day]) for pos in positions.values())
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            return result, delist_events

        if sig_day >= 0:
            reqs = []
            m_alt_t = nav / (2 * lane_p.K_MAX_37)
            for a in range(n_alts):
                alt_idx = alt_indices[a]
                direction = int(entries[sig_day, a])
                if direction != 0 and a not in positions and tradable[day, alt_idx]:
                    beta = float(entry_betas[sig_day, a])
                    m_tot_t = m_alt_t * (1.0 + abs(beta))
                    reqs.append((a, direction, beta, m_alt_t, m_tot_t))
            if reqs:
                total_target = sum(item[4] for item in reqs)
                available = max(0.0, cash / (1.0 + fee))
                scale = min(1.0, available / total_target) if total_target > 0 else 0.0
                filled_today = 0
                for a, direction, beta, m_alt_t, m_tot_t in reqs:
                    m_tot = m_tot_t * scale
                    if m_tot <= 1e-12:
                        continue
                    m_alt = m_alt_t * scale
                    alt_idx = alt_indices[a]
                    alt_p, btc_p = float(opens[day, alt_idx]), float(opens[day, btc_idx])
                    alt_qty = direction * m_alt / alt_p
                    btc_qty = (-direction * beta) * m_alt / btc_p
                    entry_fee = m_tot * fee
                    positions[a] = lane_p.PairedPosition(
                        alt_idx=alt_idx, alt_qty=alt_qty, alt_entry=alt_p,
                        btc_qty=btc_qty, btc_entry=btc_p,
                        total_margin=m_tot, entry_fee=entry_fee,
                    )
                    cash -= m_tot + entry_fee
                    filled_today += 1
                    result.fills.append((day, a, "entry", alt_p, alt_qty, btc_p, btc_qty))
                if filled_today > result.max_bar_entries:
                    result.max_bar_entries = filled_today
                if len(positions) > result.max_concurrent:
                    result.max_concurrent = len(positions)

        for pos in positions.values():
            pay = (pos.alt_qty * settlements[day, 1:, pos.alt_idx].sum()
                   + pos.btc_qty * settlements[day, 1:, btc_idx].sum())
            pos.funding += pay
            cash -= pay

        # Forced delisting liquidation at close of delisting day
        for a in sorted(list(positions)):
            pos = positions[a]
            if delist_day[pos.alt_idx] == day:
                last_c = float(m_closes[day, pos.alt_idx])
                btc_c = float(m_closes[day, btc_idx])
                exec_px = last_c * (1.0 - delist_long_haircut) if pos.alt_qty > 0 else last_c
                side = "long" if pos.alt_qty > 0 else "short"
                cash += _close_p(a, exec_px, btc_c, day)
                delist_events.append({
                    "symbol": panel.symbols[pos.alt_idx],
                    "day": int(day),
                    "date": panel.dates[day].strftime("%Y-%m-%d"),
                    "side": side,
                    "last_close": last_c,
                    "exec_price": exec_px,
                    "haircut": delist_long_haircut if side == "long" else 0.0,
                })

        closing = cash + sum(_pos_val(pos, m_closes[day]) for pos in positions.values())
        result.nav.append(closing)
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result, delist_events
    return result, delist_events


def signals_newi06_dynamic(
    sf: H.SignalFrame,
    vol_accel_min: float,
    ami_ratio_max: float,
):
    """Dynamic-universe exact equivalent of lane_s.signals_newi06."""
    highs, lows, closes, qvol_eff = sf.highs, sf.lows, sf.closes, sf.qvol_eff
    symbols = sf.symbols
    n_days, n_syms = closes.shape
    ret = np.full_like(closes, np.nan, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ret[1:] = closes[1:] / closes[:-1] - 1.0
    amihud = np.full_like(closes, np.nan, dtype=float)
    valid_ami = np.isfinite(ret[1:]) & np.isfinite(qvol_eff[1:]) & (qvol_eff[1:] > 0)
    amihud[1:][valid_ami] = np.abs(ret[1:][valid_ami]) / qvol_eff[1:][valid_ami]
    tr = lane_s._true_range(highs, lows, closes)

    exits = np.zeros((n_days, n_syms), dtype=bool)
    entries = np.zeros((n_days, n_syms), dtype=bool)
    in_sig = np.zeros(n_syms, dtype=bool)

    for t in range(lane_s.SLOW_WINDOW_06, n_days):
        exited_today = np.zeros(n_syms, dtype=bool)
        ex_low = lows[t - lane_s.EXIT_DAYS_06 : t].min(axis=0)
        for i in range(n_syms):
            if in_sig[i] and (not np.isfinite(closes[t, i]) or (np.isfinite(ex_low[i]) and closes[t, i] < ex_low[i])):
                exits[t, i] = True
                in_sig[i] = False
                exited_today[i] = True

        slots = min(lane_s.MAX_DAILY_ENTRIES_06, lane_s.K_MAX_06 - int(in_sig.sum()))
        if slots <= 0:
            continue
        atr20 = tr[t - lane_s.ATR_WINDOW_06 + 1 : t + 1].mean(axis=0)
        ch_high = highs[t - lane_s.BREAKOUT_DAYS_06 : t].max(axis=0)
        qv_fast_win = qvol_eff[t - lane_s.FAST_WINDOW_06 + 1 : t + 1]
        qv_slow_win = qvol_eff[t - lane_s.SLOW_WINDOW_06 + 1 : t + 1]
        ami_fast_win = amihud[t - lane_s.FAST_WINDOW_06 + 1 : t + 1]
        ami_slow_win = amihud[t - lane_s.SLOW_WINDOW_06 + 1 : t + 1]

        cands = []
        for i in range(n_syms):
            if in_sig[i] or exited_today[i]:
                continue
            if not (np.isfinite(closes[t, i]) and np.isfinite(ch_high[i])
                    and np.isfinite(atr20[i]) and atr20[i] > 0 and closes[t, i] > ch_high[i]):
                continue
            if not (np.isfinite(qv_slow_win[:, i]).all() and np.isfinite(ami_slow_win[:, i]).all()):
                continue
            q_fast = float(qv_fast_win[:, i].mean())
            q_slow = float(qv_slow_win[:, i].mean())
            a_fast = float(ami_fast_win[:, i].mean())
            a_slow = float(ami_slow_win[:, i].mean())
            if not (np.isfinite(q_fast) and np.isfinite(q_slow) and q_slow > 0
                    and np.isfinite(a_fast) and np.isfinite(a_slow) and a_slow > 0):
                continue
            vol_accel = q_fast / q_slow
            ami_ratio = a_fast / a_slow
            if (np.isfinite(vol_accel) and vol_accel >= vol_accel_min
                    and np.isfinite(ami_ratio) and ami_ratio <= ami_ratio_max):
                strength = float((closes[t, i] - ch_high[i]) / atr20[i])
                cands.append((-strength, symbols[i], i))
        cands.sort()
        for _, _, i in cands[:slots]:
            entries[t, i] = True
            in_sig[i] = True
    return exits, entries


def simulate_newi06_dynamic(
    dp: DynamicPanel,
    exits: np.ndarray,
    entries: np.ndarray,
    fee: float,
    lag: int,
    delist_long_haircut: float = 0.0,
) -> tuple[lane_s.PathResult, list[dict[str, Any]]]:
    """Delisting-aware exact equivalent of lane_s.simulate_newi06."""
    panel = dp.panel
    opens, closes, settlements = panel.opens, panel.closes, panel.settlements
    m_opens, m_closes = dp.mark_opens, dp.mark_closes
    tradable = dp.tradable
    delist_day = dp.delist_day

    cash = 1.0
    positions: dict[int, lane_s.UmLongPosition] = {}
    result = lane_s.PathResult([], [], [])
    delist_events: list[dict[str, Any]] = []
    final = len(opens) - 1
    n_syms = opens.shape[1]

    for day in range(final + 1):
        for idx, pos in positions.items():
            pay = pos.quantity * settlements[day, 0, idx]
            pos.funding += pay
            cash -= pay
        if day == final:
            for idx in sorted(list(positions)):
                cash += lane_s._close_um(positions, idx, float(m_opens[day, idx]), fee, day, result)
            result.nav.append(cash)
            if cash <= 0 or not np.isfinite(cash):
                result.failed = True
            return result, delist_events

        sig_day = day - lag
        if sig_day >= 0:
            for idx in sorted(list(positions)):
                if exits[sig_day, idx] and tradable[day, idx]:
                    cash += lane_s._close_um(positions, idx, float(opens[day, idx]), fee, day, result)

        nav = cash + sum(pos.value(float(m_opens[day, idx])) for idx, pos in positions.items())
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            return result, delist_events

        if sig_day >= 0:
            chosen = [i for i in range(n_syms) if entries[sig_day, i] and i not in positions and tradable[day, i]]
            if chosen:
                target_margin = nav / lane_s.K_MAX_06
                total_target = len(chosen) * target_margin
                available = max(0.0, cash / (1.0 + fee))
                scale = min(1.0, available / total_target) if total_target > 0 else 0.0
                margin = target_margin * scale
                if margin > 1e-12:
                    filled_now = 0
                    for idx in chosen:
                        price = float(opens[day, idx])
                        qty = margin / price
                        positions[idx] = lane_s.UmLongPosition(
                            quantity=qty, margin=margin, entry=price, fee=margin * fee,
                        )
                        cash -= margin * (1.0 + fee)
                        filled_now += 1
                        result.fills.append((day, idx, "entry", price, qty))
                    if filled_now > result.max_bar_entries:
                        result.max_bar_entries = filled_now
                    if len(positions) > result.max_concurrent:
                        result.max_concurrent = len(positions)

        for idx, pos in positions.items():
            pay = pos.quantity * settlements[day, 1:, idx].sum()
            pos.funding += pay
            cash -= pay

        for idx in sorted(list(positions)):
            if delist_day[idx] == day:
                last_c = float(m_closes[day, idx])
                exec_px = last_c * (1.0 - delist_long_haircut)
                cash += lane_s._close_um(positions, idx, exec_px, fee, day, result)
                delist_events.append({
                    "symbol": panel.symbols[idx],
                    "day": int(day),
                    "date": panel.dates[day].strftime("%Y-%m-%d"),
                    "side": "long",
                    "last_close": last_c,
                    "exec_price": exec_px,
                    "haircut": delist_long_haircut,
                })

        closing = cash + sum(pos.value(float(m_closes[day, idx])) for idx, pos in positions.items())
        result.nav.append(closing)
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result, delist_events
    return result, delist_events


# ---------------------------------------------------------------------------
# Candidate evaluation (4 fixed H5 candidates, denominator +0)
# ---------------------------------------------------------------------------
def _injected_trade_breakdown(
    path: lane_s.PathResult | lane_p.PathResult,
    symbols: tuple[str, ...],
    injected_set: set[str],
) -> dict[str, Any]:
    by_sym_cnt: dict[str, int] = defaultdict(int)
    by_sym_pnl: dict[str, float] = defaultdict(float)
    total_pnl = 0.0
    inj_pnl = 0.0
    inj_trades = 0
    for pnl, _, idx in path.trades:
        sym = symbols[idx]
        total_pnl += float(pnl)
        if sym in injected_set:
            by_sym_cnt[sym] += 1
            by_sym_pnl[sym] += float(pnl)
            inj_pnl += float(pnl)
            inj_trades += 1
    return {
        "total_trades": len(path.trades),
        "injected_trades": inj_trades,
        "total_episode_pnl": float(total_pnl),
        "injected_episode_pnl": float(inj_pnl),
        "by_injected_symbol": {
            s: {"trades": by_sym_cnt[s], "pnl": round(by_sym_pnl[s], 6)}
            for s in sorted(by_sym_cnt)
        },
    }


def evaluate_candidate(
    candidate_id: str,
    dp: DynamicPanel,
    delist_long_haircut: float = 0.0,
) -> dict[str, Any]:
    """Evaluate one of the 4 fixed H5 candidates on a DynamicPanel across base/2x/delay."""
    panel = dp.panel
    sf = panel.signal_frame()
    injected_set = set(dp.injected)
    scenarios_out: dict[str, Any] = {}
    base_delist_events: list[dict[str, Any]] = []
    base_breakdown: dict[str, Any] = {}

    if candidate_id == "C12-08":
        days = np.arange(105, panel.n_complete, 5, dtype=int)
        targets = pc1.c12_disp_sharpe_ls(sf, days, 30, 0.4)
        for name, (fee, lag) in SCENARIOS.items():
            path, ann_turn, active_frac, d_ev = simulate_weights_dynamic(
                dp, days, targets, fee, lag, long_only=False,
                delist_long_haircut=delist_long_haircut,
            )
            sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["annualized_turnover"] = ann_turn
            sc["active_days_frac"] = active_frac
            scenarios_out[name] = sc
            if name == "base":
                base_delist_events = d_ev
                base_breakdown = _injected_trade_breakdown(path, panel.symbols, injected_set)

    elif candidate_id == "C28-06":
        days = np.arange(50, panel.n_complete, 5, dtype=int)
        targets = pc3.c28_spot_sharpe_dualmom_vt(sf, days, 21, 0.22)
        for name, (fee, lag) in SCENARIOS.items():
            path, ann_turn, active_frac, d_ev = simulate_weights_dynamic(
                dp, days, targets, fee, lag, long_only=True,
                delist_long_haircut=delist_long_haircut,
            )
            sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            sc["annualized_turnover"] = ann_turn
            sc["active_days_frac"] = active_frac
            scenarios_out[name] = sc
            if name == "base":
                base_delist_events = d_ev
                base_breakdown = _injected_trade_breakdown(path, panel.symbols, injected_set)

    elif candidate_id == "I37-05":
        exits, entries, entry_betas, alt_indices, alt_symbols = signals_newi37_dynamic(sf, 25, 10)
        for name, (fee, lag) in SCENARIOS.items():
            path, d_ev = simulate_newi37_dynamic(
                dp, exits, entries, entry_betas, alt_indices, fee, lag,
                delist_long_haircut=delist_long_haircut,
            )
            sc = lane_p.score(path, panel.dates, alt_symbols, panel.btc_2022)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            scenarios_out[name] = sc
            if name == "base":
                base_delist_events = d_ev
                base_breakdown = _injected_trade_breakdown(path, alt_symbols, injected_set)

    elif candidate_id == "I06-05":
        exits, entries = signals_newi06_dynamic(sf, 1.25, 0.85)
        for name, (fee, lag) in SCENARIOS.items():
            path, d_ev = simulate_newi06_dynamic(
                dp, exits, entries, fee, lag,
                delist_long_haircut=delist_long_haircut,
            )
            sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
            ns = H.nav_series(path, panel.dates)
            sc["sharpe"] = H.daily_sharpe(ns)
            scenarios_out[name] = sc
            if name == "base":
                base_delist_events = d_ev
                base_breakdown = _injected_trade_breakdown(path, panel.symbols, injected_set)
    else:
        raise ValueError(f"unsupported candidate_id: {candidate_id}")

    return {
        "candidate_id": candidate_id,
        "n_symbols": len(panel.symbols),
        "n_injected": len(dp.injected),
        "delist_long_haircut": delist_long_haircut,
        "base_delist_liquidations": base_delist_events,
        "base_injected_breakdown": base_breakdown,
        **scenarios_out,
    }


def run_all_diagnostics(kraken_zip: Path | None = None) -> dict[str, Any]:
    """Run all H10 local delisted/collapsed panel diagnostics (denominator +0)."""
    panels, _ = H.load_panels(use_cache=True)
    um_base = panels["um"]
    spot_base = panels["spot"]

    # Build panels
    um_variants = {
        "UM_BASE_15": (wrap_base_panel(um_base), (0.0,)),
        "UM_PLUS_UMDELIST5_CONT": (
            build_augmented_panel(um_base, DELIST_UM_SPECS, apply_delist_halt=False, kraken_zip=kraken_zip),
            (0.0,),
        ),
        "UM_PLUS_UMDELIST5_HALT": (
            build_augmented_panel(um_base, DELIST_UM_SPECS, apply_delist_halt=True, kraken_zip=kraken_zip),
            (0.0, 0.5, 1.0),
        ),
        "UM_PLUS_COLLAPSE10_CONT": (
            build_augmented_panel(
                um_base, DELIST_UM_SPECS + DELIST_EXTRA_COLLAPSE_SPECS,
                apply_delist_halt=False, kraken_zip=kraken_zip,
            ),
            (0.0,),
        ),
        "UM_PLUS_COLLAPSE10_HALT": (
            build_augmented_panel(
                um_base, DELIST_UM_SPECS + DELIST_EXTRA_COLLAPSE_SPECS,
                apply_delist_halt=True, kraken_zip=kraken_zip,
            ),
            (0.0, 0.5, 1.0),
        ),
    }

    spot_variants = {
        "SPOT_BASE_8": (wrap_base_panel(spot_base), (0.0,)),
        "SPOT_PLUS_DELIST10_CONT": (
            build_augmented_panel(spot_base, DELIST_SPOT_SPECS, apply_delist_halt=False, kraken_zip=kraken_zip),
            (0.0,),
        ),
        "SPOT_PLUS_DELIST10_HALT": (
            build_augmented_panel(spot_base, DELIST_SPOT_SPECS, apply_delist_halt=True, kraken_zip=kraken_zip),
            (0.0, 0.5, 1.0),
        ),
        "SPOT_PLUS_DELIST10_FALLEN18_6_HALT": (
            build_augmented_panel(
                spot_base, DELIST_SPOT_SPECS + FALLEN_2018_SPECS,
                apply_delist_halt=True, kraken_zip=kraken_zip,
            ),
            (0.0, 0.5, 1.0),
        ),
    }

    results: dict[str, dict[str, Any]] = {"um": {}, "spot": {}}
    panel_meta: dict[str, Any] = {}

    for pname, (dp, haircuts) in um_variants.items():
        panel_meta[pname] = {
            "n_symbols": len(dp.panel.symbols),
            "injected": list(dp.injected),
            "coin_meta": dp.coin_meta,
        }
        results["um"][pname] = {}
        for hc in haircuts:
            key = f"hc_{int(hc * 100)}"
            results["um"][pname][key] = {
                cid: evaluate_candidate(cid, dp, delist_long_haircut=hc)
                for cid in ("C12-08", "I37-05", "I06-05")
            }

    for pname, (dp, haircuts) in spot_variants.items():
        panel_meta[pname] = {
            "n_symbols": len(dp.panel.symbols),
            "injected": list(dp.injected),
            "coin_meta": dp.coin_meta,
        }
        results["spot"][pname] = {}
        for hc in haircuts:
            key = f"hc_{int(hc * 100)}"
            results["spot"][pname][key] = {
                "C28-06": evaluate_candidate("C28-06", dp, delist_long_haircut=hc),
            }

    return {
        "lane": "H10",
        "scope": "TRAIN_ONLY_NOT_G",
        "diagnostic_only": True,
        "cells_counted_in_denominator": 0,
        "train_cutoff_ms": TRAIN_CUTOFF_MS,
        "last_open_ms": LAST_OPEN_MS,
        "cutoff_sec": CUTOFF_SEC,
        "proxy_caveat": (
            "Local Binance archive has 0 delisted coins. Injected delisted/collapsed coins are "
            "sourced locally from Kraken Spot OHLCVT (<=2023-11-06) with funding=0 for injected coins; "
            "FTT and ANC are absent locally. Native Binance UM/Spot delisted download awaits coordinator."
        ),
        "panel_meta": panel_meta,
        "results": results,
    }


def _print_summary(payload: dict[str, Any]) -> None:
    print("=== H10 DELISTED / COLLAPSED PANEL DIAGNOSTIC (TRAIN <= 2023-11-06, denom +0) ===")
    for cid in ("C12-08", "I37-05", "I06-05"):
        print(f"\n--- {cid} (UM universe) ---")
        base_net = payload["results"]["um"]["UM_BASE_15"]["hc_0"][cid]["base"]["net_return"]
        for pname, hc_map in payload["results"]["um"].items():
            for hkey, cmap in hc_map.items():
                r = cmap[cid]
                b = r["base"]
                c2 = r["cost_2x"]
                dl = r["delay_1bar"]
                net = b["net_return"]
                delta = (net - base_net) if (net is not None and base_net is not None) else None
                br = r["base_injected_breakdown"]
                print(
                    f"  {pname:26s} {hkey:6s} | st={b['status']:8s} net={str(round(net,3) if net is not None else None):>7s} "
                    f"(d={str(round(delta,3) if delta is not None else None):>7s}) mdd={str(round(b['mdd'],3) if b['mdd'] is not None else None):>5s} "
                    f"sh={str(round(b['sharpe'],2) if b['sharpe'] is not None else None):>5s} pf={str(round(b['pf'],2) if b['pf'] is not None else None):>5s} "
                    f"2x={str(round(c2['net_return'],2) if c2['net_return'] is not None else None):>6s} "
                    f"dly={str(round(dl['net_return'],2) if dl['net_return'] is not None else None):>6s} "
                    f"injTr={br['injected_trades']:3d} injPnL={br['injected_episode_pnl']:+7.3f} liq={len(r['base_delist_liquidations'])}"
                )
    print("\n--- C28-06 (Spot universe) ---")
    base_net = payload["results"]["spot"]["SPOT_BASE_8"]["hc_0"]["C28-06"]["base"]["net_return"]
    for pname, hc_map in payload["results"]["spot"].items():
        for hkey, cmap in hc_map.items():
            r = cmap["C28-06"]
            b = r["base"]
            c2 = r["cost_2x"]
            dl = r["delay_1bar"]
            net = b["net_return"]
            delta = (net - base_net) if (net is not None and base_net is not None) else None
            br = r["base_injected_breakdown"]
            print(
                f"  {pname:36s} {hkey:6s} | st={b['status']:8s} net={str(round(net,3) if net is not None else None):>7s} "
                f"(d={str(round(delta,3) if delta is not None else None):>7s}) mdd={str(round(b['mdd'],3) if b['mdd'] is not None else None):>5s} "
                f"sh={str(round(b['sharpe'],2) if b['sharpe'] is not None else None):>5s} pf={str(round(b['pf'],2) if b['pf'] is not None else None):>5s} "
                f"2x={str(round(c2['net_return'],2) if c2['net_return'] is not None else None):>6s} "
                f"dly={str(round(dl['net_return'],2) if dl['net_return'] is not None else None):>6s} "
                f"injTr={br['injected_trades']:3d} injPnL={br['injected_episode_pnl']:+7.3f} liq={len(r['base_delist_liquidations'])}"
            )


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True, help="Output JSON path inside TRADING_DATA_DIR")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args(argv)
    out_path = require_within_trading_data(args.out)
    if out_path.exists() and not args.overwrite:
        raise SystemExit(f"output exists (use --overwrite to replace): {out_path}")
    payload = run_all_diagnostics()
    lane_s.write_output(out_path, json.dumps(payload, allow_nan=False, indent=2) + "\n")
    _print_summary(payload)
    print(f"\nSaved: {out_path} ({out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
