"""Shared exploratory harness for Binance crypto families (TRAIN <= 2023-11-06).

Reuses the frozen loaders, 8h funding settlements, 6bp/12bp/1-bar-delay paths,
and scoring from i_crypto_lane_s.py and i_crypto_lane_p_r2.py (imported, never edited).
A family is a CoinPlugin: two axes + a causal weights/signals function.
EXPLORATORY: every cell counts toward the denominator; results are candidate triage, not proof.

  usage:
    TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data \\
      .venv/bin/python -B scratchpad/strategy_bt/harness/hx_coin.py \\
      --out $TRADING_DATA_DIR/<new>.json [--only NAME,NAME] [--module plugins_coin]
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import importlib
from itertools import product
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Callable

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data
import i_crypto_lane_s as lane_s  # frozen runner; imported, never edited
import i_crypto_lane_p_r2 as lane_p  # frozen runner; imported, never edited

UM_SYMBOLS = lane_s.UM_SYMBOLS
SPOT_SYMBOLS = lane_s.SPOT_SYMBOLS
BTC_SYMBOL = lane_s.BTC_SYMBOL
ALT_INDICES = lane_p.ALT_INDICES
ALT_SYMBOLS = lane_p.ALT_SYMBOLS
UM_IDX = {s: i for i, s in enumerate(UM_SYMBOLS)}
SPOT_IDX = {s: i for i, s in enumerate(SPOT_SYMBOLS)}
SCENARIOS = lane_s.SCENARIOS  # base=(6bp,1), cost_2x=(12bp,1), delay_1bar=(6bp,2)
METRICS = lane_s.METRICS
TRAIN_CUTOFF = lane_s.TRAIN_CUTOFF
LAST_OPEN = lane_s.LAST_OPEN
FUNDING_STEP = lane_s.FUNDING_STEP


def _trading_data_root() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def _default_raw_root() -> Path:
    return require_within_trading_data(_trading_data_root() / "aws_sprint/s/raw")


def _cache_dir() -> Path:
    return require_within_trading_data(_trading_data_root() / "cache/hx_coin")


@dataclass(frozen=True)
class SignalFrame:
    """Strictly complete-day arrays passed to plugins (excludes LAST_OPEN)."""
    universe: str
    symbols: tuple[str, ...]
    dates: pd.DatetimeIndex
    opens: np.ndarray       # (T, N)
    highs: np.ndarray       # (T, N)
    lows: np.ndarray        # (T, N)
    closes: np.ndarray      # (T, N)
    volume: np.ndarray      # (T, N)
    qvol_eff: np.ndarray    # (T, N)
    funding: np.ndarray     # (T, N) daily sum of 00/08/16h funding rates (0 for spot)
    btc_idx: int

    def copy(self) -> "SignalFrame":
        return SignalFrame(
            universe=self.universe,
            symbols=self.symbols,
            dates=self.dates,
            opens=self.opens.copy(),
            highs=self.highs.copy(),
            lows=self.lows.copy(),
            closes=self.closes.copy(),
            volume=self.volume.copy(),
            qvol_eff=self.qvol_eff.copy(),
            funding=self.funding.copy(),
            btc_idx=self.btc_idx,
        )


@dataclass(frozen=True)
class CryptoPanel:
    universe: str
    symbols: tuple[str, ...]
    index_ms: np.ndarray
    dates: pd.DatetimeIndex
    opens: np.ndarray       # (T+1, N) includes LAST_OPEN
    highs: np.ndarray       # (T, N)
    lows: np.ndarray        # (T, N)
    closes: np.ndarray      # (T+1, N) closes[-1] == opens[-1]
    volume: np.ndarray      # (T, N)
    qvol_eff: np.ndarray    # (T, N)
    settlements: np.ndarray # (T+1, 3, N)
    funding: np.ndarray     # (T, N)
    btc_2022: float
    btc_2018: float | None

    @property
    def n_complete(self) -> int:
        return len(self.highs)

    def signal_frame(self) -> SignalFrame:
        return SignalFrame(
            universe=self.universe,
            symbols=self.symbols,
            dates=self.dates[:-1],
            opens=self.opens[:-1],
            highs=self.highs,
            lows=self.lows,
            closes=self.closes[:-1],
            volume=self.volume,
            qvol_eff=self.qvol_eff,
            funding=self.funding,
            btc_idx=self.symbols.index(BTC_SYMBOL),
        )


@dataclass
class CoinPlugin:
    name: str
    prefix: str
    axes: tuple                              # (axis_a_vals, axis_b_vals)
    axis_names: tuple[str, str]
    warmup: int
    step: Callable[[object, object], int]    # (p0, p1) -> rebalance step in days
    fn: Callable                             # weights(sf, days, p0, p1) or signals(sf, p0, p1)
    mode: str = "weights"                    # "weights" | "um_long" | "um_paired"
    universe: str = "um"                     # "um" | "spot"
    long_only: bool = False


def _extract_funding_rates(fund_parts: dict[str, list[pd.DataFrame]], index_ms: np.ndarray) -> np.ndarray:
    """Strictly causal daily funding rate sum (00:00 + 08:00 + 16:00 UTC) per complete day."""
    n_complete = len(index_ms) - 1
    out = np.zeros((n_complete, len(UM_SYMBOLS)), dtype=float)
    complete_idx = index_ms[:-1]
    for s_i, sym in enumerate(UM_SYMBOLS):
        df = pd.concat(fund_parts[sym])
        raw_t = df.index.to_numpy(dtype=np.int64)
        t = raw_t // lane_s.MINUTE * lane_s.MINUTE
        rates = pd.Series(df["last_funding_rate"].to_numpy(dtype=float), index=t)
        day_sum = np.zeros(n_complete, dtype=float)
        for step in range(3):
            day_sum += rates.reindex(complete_idx + step * FUNDING_STEP, fill_value=0.0).to_numpy(dtype=float)
        out[:, s_i] = day_sum
    return out


def _build_panels_from_raw(raw_root: Path) -> tuple[dict[str, CryptoPanel], dict]:
    specs = list(lane_s.input_specs(raw_root))
    lane_s.verify_inputs(raw_root, specs)
    by_key = {(kind, symbol, month): path for kind, symbol, month, _, path in specs}

    spot_parts = {s: [] for s in SPOT_SYMBOLS}
    um_parts = {s: [] for s in UM_SYMBOLS}
    fund_parts = {s: [] for s in UM_SYMBOLS}
    spot_qa = lane_s._init_spot_qa()
    um_qa = lane_s._init_um_qa()

    for sym in SPOT_SYMBOLS:
        for month in lane_s.MONTHS_05:
            frame, st = lane_s.read_spot_price(by_key[(lane_s.SPOT_PRICE, sym, month)], month)
            spot_parts[sym].append(lane_s.reduce_spot_daily(frame))
            spot_qa["total_files"] += 1
            spot_qa["total_rows_read"] += st["rows"]
            spot_qa["zero_volume_1m_rows"] += st["zero_vol"]
            spot_qa["zero_quote_volume_1m_rows"] += st["zero_qvol"]
            spot_qa["by_symbol"][sym] += st["zero_qvol"]
            if st["zero_vol"] > 0 or st["zero_qvol"] > 0:
                spot_qa["affected_files"] += 1
            if st["ratio"] < spot_qa["min_month_coverage_ratio"]:
                spot_qa["min_month_coverage_ratio"] = st["ratio"]

    for sym in UM_SYMBOLS:
        for month in lane_s.MONTHS_06:
            frame, st = lane_s.read_um_price(by_key[(lane_s.UM_PRICE, sym, month)], month)
            um_parts[sym].append(lane_s.reduce_um_daily_and_marks(frame))
            um_qa["total_files"] += 1
            um_qa["total_rows_read"] += st["rows"]
            um_qa["zero_volume_1m_rows"] += st["zero_vol"]
            um_qa["zero_quote_volume_1m_rows"] += st["zero_qvol"]
            um_qa["by_symbol"][sym] += st["zero_qvol"]
            if st["zero_vol"] > 0 or st["zero_qvol"] > 0:
                um_qa["affected_files"] += 1
            fund_parts[sym].append(lane_s.read_um_funding(by_key[(lane_s.UM_FUNDING, sym, month)], month))

    spot_bars = lane_s._assemble_spot(spot_parts, spot_qa)
    um_bars, cashflows = lane_s._assemble_um(um_parts, fund_parts, um_qa)

    # Assemble UM panel
    um_idx = um_bars[UM_SYMBOLS[0]].index.to_numpy(dtype=np.int64)
    um_dates = pd.to_datetime(um_idx, unit="ms", utc=True)
    um_opens = np.column_stack([um_bars[s]["open"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    um_highs = np.column_stack([um_bars[s]["high"].to_numpy(dtype=float)[:-1] for s in UM_SYMBOLS])
    um_lows = np.column_stack([um_bars[s]["low"].to_numpy(dtype=float)[:-1] for s in UM_SYMBOLS])
    um_closes = np.column_stack([um_bars[s]["close"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    um_closes[-1] = um_opens[-1]
    um_vol = np.column_stack([um_bars[s]["volume"].to_numpy(dtype=float)[:-1] for s in UM_SYMBOLS])
    um_qvol = np.column_stack([um_bars[s]["quote_volume_eff"].to_numpy(dtype=float)[:-1] for s in UM_SYMBOLS])
    um_settle = np.stack([
        np.column_stack([
            cashflows[s].reindex(um_idx + step * FUNDING_STEP, fill_value=0.0).to_numpy(dtype=float)
            for s in UM_SYMBOLS
        ])
        for step in range(3)
    ], axis=1)
    um_frates = _extract_funding_rates(fund_parts, um_idx)
    um_btc_2022 = lane_s._year_btc_return(um_bars[BTC_SYMBOL], um_dates, 2022)

    um_panel = CryptoPanel(
        universe="um", symbols=UM_SYMBOLS, index_ms=um_idx, dates=um_dates,
        opens=um_opens, highs=um_highs, lows=um_lows, closes=um_closes,
        volume=um_vol, qvol_eff=um_qvol, settlements=um_settle, funding=um_frates,
        btc_2022=um_btc_2022, btc_2018=None,
    )

    # Assemble Spot panel
    sp_idx = spot_bars[SPOT_SYMBOLS[0]].index.to_numpy(dtype=np.int64)
    sp_dates = pd.to_datetime(sp_idx, unit="ms", utc=True)
    sp_opens = np.column_stack([spot_bars[s]["open"].to_numpy(dtype=float) for s in SPOT_SYMBOLS])
    sp_highs = np.column_stack([spot_bars[s]["high"].to_numpy(dtype=float)[:-1] for s in SPOT_SYMBOLS])
    sp_lows = np.column_stack([spot_bars[s]["low"].to_numpy(dtype=float)[:-1] for s in SPOT_SYMBOLS])
    sp_closes = np.column_stack([spot_bars[s]["close"].to_numpy(dtype=float) for s in SPOT_SYMBOLS])
    sp_closes[-1] = sp_opens[-1]
    sp_vol = np.column_stack([spot_bars[s]["volume"].to_numpy(dtype=float)[:-1] for s in SPOT_SYMBOLS])
    sp_qvol = np.column_stack([spot_bars[s]["quote_volume_eff"].to_numpy(dtype=float)[:-1] for s in SPOT_SYMBOLS])
    sp_settle = np.zeros((len(sp_idx), 3, len(SPOT_SYMBOLS)), dtype=float)
    sp_frates = np.zeros((len(sp_idx) - 1, len(SPOT_SYMBOLS)), dtype=float)
    sp_btc_2018 = lane_s._year_btc_return(spot_bars[BTC_SYMBOL], sp_dates, 2018)
    sp_btc_2022 = lane_s._year_btc_return(spot_bars[BTC_SYMBOL], sp_dates, 2022)

    spot_panel = CryptoPanel(
        universe="spot", symbols=SPOT_SYMBOLS, index_ms=sp_idx, dates=sp_dates,
        opens=sp_opens, highs=sp_highs, lows=sp_lows, closes=sp_closes,
        volume=sp_vol, qvol_eff=sp_qvol, settlements=sp_settle, funding=sp_frates,
        btc_2022=sp_btc_2022, btc_2018=sp_btc_2018,
    )
    qa = {"spot_klines_volume_zero": spot_qa, "um_klines_volume_zero": um_qa}
    return {"um": um_panel, "spot": spot_panel}, qa


def _save_cache(cache_dir: Path, manifest_sha: str, panels: dict[str, CryptoPanel], qa: dict) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    npz_path = require_within_trading_data(cache_dir / "daily_panels_v1.npz")
    meta_path = require_within_trading_data(cache_dir / "daily_panels_v1.meta.json")
    arrays = {}
    meta = {"manifest_sha256": manifest_sha, "train_cutoff_ms": TRAIN_CUTOFF, "last_open_ms": LAST_OPEN, "qa": qa, "panels": {}}
    for key, p in panels.items():
        for field in ("index_ms", "opens", "highs", "lows", "closes", "volume", "qvol_eff", "settlements", "funding"):
            arrays[f"{key}_{field}"] = getattr(p, field)
        meta["panels"][key] = {"btc_2022": p.btc_2022, "btc_2018": p.btc_2018}
    with tempfile.NamedTemporaryFile(dir=cache_dir, suffix=".npz", delete=False) as tf:
        tmp_npz = Path(tf.name)
    try:
        np.savez(tmp_npz, **arrays)
        os.replace(tmp_npz, npz_path)
    finally:
        if tmp_npz.exists():
            tmp_npz.unlink()
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache_dir, suffix=".json", delete=False) as tf:
        tmp_meta = Path(tf.name)
        json.dump(meta, tf, allow_nan=False)
        tf.flush()
        os.fsync(tf.fileno())
    try:
        os.replace(tmp_meta, meta_path)
    finally:
        if tmp_meta.exists():
            tmp_meta.unlink()


def load_panels(raw_root: Path | None = None, use_cache: bool = True) -> tuple[dict[str, CryptoPanel], dict]:
    raw_root = require_within_trading_data(raw_root or _default_raw_root())
    manifest_path = require_within_trading_data(raw_root / "MANIFEST.csv")
    manifest_sha = lane_s.digest(manifest_path)
    cache_dir = _cache_dir()
    npz_path = require_within_trading_data(cache_dir / "daily_panels_v1.npz")
    meta_path = require_within_trading_data(cache_dir / "daily_panels_v1.meta.json")

    if use_cache and npz_path.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if (meta.get("manifest_sha256") == manifest_sha
                and meta.get("train_cutoff_ms") == TRAIN_CUTOFF
                and meta.get("last_open_ms") == LAST_OPEN):
            data = np.load(npz_path)
            panels = {}
            for key, syms in (("um", UM_SYMBOLS), ("spot", SPOT_SYMBOLS)):
                idx = data[f"{key}_index_ms"]
                panels[key] = CryptoPanel(
                    universe=key,
                    symbols=syms,
                    index_ms=idx,
                    dates=pd.to_datetime(idx, unit="ms", utc=True),
                    opens=data[f"{key}_opens"],
                    highs=data[f"{key}_highs"],
                    lows=data[f"{key}_lows"],
                    closes=data[f"{key}_closes"],
                    volume=data[f"{key}_volume"],
                    qvol_eff=data[f"{key}_qvol_eff"],
                    settlements=data[f"{key}_settlements"],
                    funding=data[f"{key}_funding"],
                    btc_2022=meta["panels"][key]["btc_2022"],
                    btc_2018=meta["panels"][key]["btc_2018"],
                )
            return panels, meta["qa"]

    panels, qa = _build_panels_from_raw(raw_root)
    if use_cache:
        _save_cache(cache_dir, manifest_sha, panels, qa)
    return panels, qa


def _rebalance_fixed_point(cur_w: np.ndarray, target_w: np.ndarray, fee: float) -> float:
    rem = 1.0
    for _ in range(32):
        upd = 1.0 - fee * float(np.abs(rem * target_w - cur_w).sum())
        if abs(upd - rem) <= 1e-13:
            return upd
        rem = upd
    raise ValueError("weight rebalance fixed-point did not converge")


def simulate_weights(
    panel: CryptoPanel,
    days: np.ndarray,
    targets: np.ndarray,
    fee: float,
    lag: int,
    long_only: bool = False,
) -> tuple[lane_s.PathResult, float, float]:
    """Unlevered (sum|w|<=1) daily next-open weight simulator with exact 8h UM funding."""
    opens, closes, settlements = panel.opens, panel.closes, panel.settlements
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

    # Per-symbol episode tracking for closed-trade metrics (trades, PF, EV, top3_excl)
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
        # 00:00 UTC funding settlement on held positions before day open
        if np.any(qty != 0.0):
            pay0 = qty * settlements[day, 0]
            realized_equity -= float(pay0.sum())
            for i in range(n_syms):
                if ep_active[i]:
                    ep_fund[i] += float(pay0[i])

        opening = opens[day]
        if day == final:
            liq_notional = float(np.abs(qty * opening).sum())
            nav_open_pre = realized_equity + float(np.dot(qty, opening))
            if nav_open_pre > 0:
                turnover += liq_notional / nav_open_pre
            nav_final = nav_open_pre - liq_notional * fee
            for i in range(n_syms):
                if ep_active[i]:
                    _close_ep(i, float(qty[i]), float(opening[i]))
            result.nav.append(float(nav_final))
            if nav_final <= 0 or not np.isfinite(nav_final):
                result.failed = True
            break

        nav_open = realized_equity + float(np.dot(qty, opening))
        if nav_open <= 0 or not np.isfinite(nav_open):
            result.failed = True
            return result, 0.0, 0.0

        if day in orders:
            target_w = orders[day]
            cur_notional = qty * opening
            cur_w = cur_notional / nav_open
            rem = _rebalance_fixed_point(cur_w, target_w, fee)
            if rem <= 0 or not np.isfinite(rem):
                result.failed = True
                return result, 0.0, 0.0
            desired_notional = (rem * nav_open) * target_w
            delta_notional = desired_notional - cur_notional
            traded = float(np.abs(delta_notional).sum())
            turnover += traded / nav_open
            new_qty = desired_notional / opening

            entries_now = 0
            for i in range(n_syms):
                oq, nq, px = float(qty[i]), float(new_qty[i]), float(opening[i])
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
            realized_equity = nav_after - float(np.dot(qty, opening))
            if entries_now > result.max_bar_entries:
                result.max_bar_entries = entries_now
            conc = int(np.count_nonzero(np.abs(qty) > 1e-12))
            if conc > result.max_concurrent:
                result.max_concurrent = conc

        # 08:00 and 16:00 UTC funding settlements during the day
        if np.any(qty != 0.0):
            active_days += 1
            pay12 = qty * (settlements[day, 1] + settlements[day, 2])
            realized_equity -= float(pay12.sum())
            for i in range(n_syms):
                if ep_active[i]:
                    ep_fund[i] += float(pay12[i])

        closing = realized_equity + float(np.dot(qty, closes[day]))
        result.nav.append(float(closing))
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result, 0.0, 0.0

    first_day = min(orders) if orders else 0
    span = max(1, final - first_day)
    ann_turn = float(turnover / 2.0 * 365.0 / span)
    active_frac = float(active_days / max(1, final))
    return result, ann_turn, active_frac


def nav_series(path: lane_s.PathResult | lane_p.PathResult, dates: pd.DatetimeIndex) -> pd.Series | None:
    if path.failed or len(path.nav) != len(dates):
        return None
    return pd.Series(path.nav, index=dates, dtype=float)


def daily_returns(nav: pd.Series) -> pd.Series:
    full = nav.iloc[:-1]
    consecutive = full.index.to_series().diff().eq(pd.Timedelta(days=1))
    return full.pct_change(fill_method=None).loc[consecutive]


def nav_correlation(left: pd.Series | None, right: pd.Series | None) -> float | None:
    if left is None or right is None:
        return None
    pairs = pd.concat([daily_returns(left), daily_returns(right)], axis=1, join="inner").dropna()
    if len(pairs) < 100 or (pairs.nunique() <= 1).any():
        return None
    rho = float(pairs.iloc[:, 0].corr(pairs.iloc[:, 1]))
    return rho if np.isfinite(rho) else None


def daily_sharpe(nav: pd.Series | None) -> float | None:
    if nav is None:
        return None
    r = daily_returns(nav).dropna()
    if len(r) < 30:
        return None
    sd = float(r.std(ddof=1))
    if not np.isfinite(sd) or sd <= 0:
        return None
    return float(r.mean() / sd * np.sqrt(365.0))


def build_references(panels: dict[str, CryptoPanel]) -> dict[str, pd.Series | None]:
    um = panels["um"]
    sf = um.signal_frame()
    sig37 = lane_p.signals_newi37(sf.highs, sf.lows, sf.closes, 25, 10)
    path37 = lane_p.simulate_newi37(um.opens, um.closes, *sig37, um.settlements, *SCENARIOS["base"])
    sig06 = lane_s.signals_newi06(sf.highs, sf.lows, sf.closes, sf.qvol_eff, 1.25, 0.85)
    path06 = lane_s.simulate_newi06(um.opens, um.closes, *sig06, um.settlements, *SCENARIOS["base"])
    btc_idx = UM_IDX[BTC_SYMBOL]
    btc_nav = pd.Series(um.closes[:, btc_idx] / um.opens[0, btc_idx], index=um.dates, dtype=float)
    return {
        "i37_05": nav_series(path37, um.dates),
        "i06_05": nav_series(path06, um.dates),
        "btc": btc_nav,
    }


def _grid_flatness_and_summary(cells: list[dict], nx: int, ny: int) -> dict:
    for row in cells:
        val = row["base"]["net_return"]
        neighbors = [
            o for o in cells
            if o is not row and max(abs(row["x"] - o["x"]), abs(row["y"] - o["y"])) == 1
        ]
        frac = None
        if val is not None and val > 0 and neighbors:
            frac = sum(
                o["base"]["net_return"] is not None and o["base"]["net_return"] >= 0.5 * val
                for o in neighbors
            ) / len(neighbors)
        is_edge = (row["x"] in (0, nx - 1)) or (row["y"] in (0, ny - 1))
        row.update(
            neighbors=len(neighbors),
            flatness=frac,
            flatness_pass=bool(frac is not None and frac >= 0.7),
            edge=is_edge,
        )
    ranked = sorted(
        (r for r in cells if r["base"]["net_return"] is not None),
        key=lambda r: (-r["base"]["net_return"], r["id"]),
    )
    winner = ranked[0] if ranked else None
    promotable = bool(
        winner and not winner["edge"]
        and winner["base"]["net_return"] > 0
        and winner["flatness_pass"]
    )
    stats = {}
    for scenario, metric in product(SCENARIOS, METRICS):
        vals = [r[scenario][metric] for r in cells if r[scenario][metric] is not None]
        stats[f"{scenario}_{metric}"] = {
            "n": len(vals),
            "median": float(np.median(vals)) if vals else None,
            "q25": float(np.quantile(vals, 0.25)) if vals else None,
        }
    return {
        "settings": len(cells),
        "winner": winner["id"] if winner else None,
        "winner_promotable": promotable,
        "stats": stats,
    }


def evaluate_plugin(
    plugin: CoinPlugin,
    panels: dict[str, CryptoPanel],
    refs: dict[str, pd.Series | None],
) -> dict:
    panel = panels[plugin.universe]
    sf = panel.signal_frame()
    ax0, ax1 = plugin.axes
    nx, ny = len(ax0), len(ax1)
    cells = []
    for x, a in enumerate(ax0):
        for y, b in enumerate(ax1):
            cid = f"{plugin.prefix}-{ny * x + y + 1:02d}"
            if plugin.mode == "um_paired":
                sig = plugin.fn(sf, a, b)
                scenarios = {}
                base_nav = None
                for name, (fee, lag) in SCENARIOS.items():
                    path = lane_p.simulate_newi37(panel.opens, panel.closes, *sig, panel.settlements, fee, lag)
                    sc = lane_p.score(path, panel.dates, ALT_SYMBOLS, panel.btc_2022)
                    ns = nav_series(path, panel.dates)
                    sc["sharpe"] = daily_sharpe(ns)
                    if name == "base":
                        base_nav = ns
                    scenarios[name] = sc
            elif plugin.mode == "um_long":
                sig = plugin.fn(sf, a, b)
                scenarios = {}
                base_nav = None
                for name, (fee, lag) in SCENARIOS.items():
                    path = lane_s.simulate_newi06(panel.opens, panel.closes, *sig, panel.settlements, fee, lag)
                    sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
                    ns = nav_series(path, panel.dates)
                    sc["sharpe"] = daily_sharpe(ns)
                    if name == "base":
                        base_nav = ns
                    scenarios[name] = sc
            elif plugin.mode == "weights":
                step = int(plugin.step(a, b))
                days = np.arange(plugin.warmup, panel.n_complete, step, dtype=int)
                targets = plugin.fn(sf, days, a, b)
                scenarios = {}
                base_nav = None
                for name, (fee, lag) in SCENARIOS.items():
                    path, ann_turn, active_frac = simulate_weights(
                        panel, days, targets, fee, lag, long_only=plugin.long_only,
                    )
                    sc = lane_s.score(path, panel.dates, panel.symbols, panel.btc_2022, panel.btc_2018)
                    ns = nav_series(path, panel.dates)
                    sc["sharpe"] = daily_sharpe(ns)
                    sc["annualized_turnover"] = ann_turn
                    sc["active_days_frac"] = active_frac
                    if name == "base":
                        base_nav = ns
                    scenarios[name] = sc
            else:
                raise ValueError(f"unknown plugin mode: {plugin.mode}")

            cells.append({
                "id": cid,
                "family": plugin.name,
                "universe": plugin.universe,
                "mode": plugin.mode,
                "axis_a": a,
                "axis_b": b,
                "x": x,
                "y": y,
                "corr_i37": nav_correlation(base_nav, refs["i37_05"]),
                "corr_i06": nav_correlation(base_nav, refs["i06_05"]),
                "corr_btc": nav_correlation(base_nav, refs["btc"]),
                **scenarios,
            })

    summary = _grid_flatness_and_summary(cells, nx, ny)
    return {
        "prefix": plugin.prefix,
        "universe": plugin.universe,
        "mode": plugin.mode,
        "axis_names": list(plugin.axis_names),
        **summary,
        "cells": cells,
    }


def run_plugins(plugins: list[CoinPlugin], panels: dict[str, CryptoPanel]) -> dict[str, dict]:
    refs = build_references(panels)
    return {p.name: evaluate_plugin(p, panels, refs) for p in plugins}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--module", default="plugins_coin")
    ap.add_argument("--attr", default="PLUGINS")
    ap.add_argument("--raw-root", type=Path, default=None)
    ap.add_argument("--no-cache", action="store_true")
    a = ap.parse_args(argv)

    out_path = require_within_trading_data(a.out)
    if out_path.exists():
        raise SystemExit(f"output exists: {out_path}")
    mod = importlib.import_module(a.module)
    plugins = list(getattr(mod, a.attr))
    if a.only:
        wanted = set(a.only.split(","))
        plugins = [p for p in plugins if p.name in wanted or p.prefix in wanted]
    if not plugins:
        raise SystemExit("no plugins selected")

    panels, qa = load_panels(raw_root=a.raw_root, use_cache=not a.no_cache)
    fams = run_plugins(plugins, panels)
    cells = sum(f["settings"] for f in fams.values())
    payload = {
        "harness": "hx_coin",
        "scope": "TRAIN_ONLY_NOT_G",
        "exploratory": True,
        "train_cutoff_ms": TRAIN_CUTOFF,
        "last_open_ms": LAST_OPEN,
        "cells_counted_in_denominator": cells,
        "benchmarks": {
            "um_btc_2022": panels["um"].btc_2022,
            "spot_btc_2018_partial": panels["spot"].btc_2018,
            "spot_btc_2022": panels["spot"].btc_2022,
        },
        "data_quality": qa,
        "families": fams,
    }
    lane_s.write_output(out_path, json.dumps(payload, allow_nan=False) + "\n")
    print(f"families={len(fams)} cells={cells} out={out_path}")


if __name__ == "__main__":
    main()
