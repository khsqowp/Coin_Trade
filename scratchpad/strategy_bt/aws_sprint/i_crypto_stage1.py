"""Frozen PLAN_I crypto stage 1 (NEWI-04 & NEWI-38) TRAIN-only runner."""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from dataclasses import dataclass
from hashlib import file_digest
from itertools import product
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_trading_data


UM_SYMBOLS = (
    "AAVEUSDT", "ADAUSDT", "ATOMUSDT", "AVAXUSDT", "BCHUSDT",
    "BNBUSDT", "BTCUSDT", "CRVUSDT", "DOGEUSDT", "DOTUSDT",
    "ETCUSDT", "ETHUSDT", "LINKUSDT", "RUNEUSDT", "UNIUSDT",
)
SPOT_SYMBOLS = (
    "ADAUSDT", "BNBUSDT", "BTCUSDT", "ETCUSDT",
    "ETHUSDT", "LTCUSDT", "TRXUSDT", "XRPUSDT",
)
GRIDS = {
    "NEWI-04": ((14, 28, 56), ((2, 4), (3, 5), (4, 6))),
    "NEWI-38": ((3, 5, 7), (2.0, 3.0, 4.0)),
}
SCENARIOS = {"base": (0.0006, 1), "cost_2x": (0.0012, 1), "delay_1bar": (0.0006, 2)}
METRICS = ("trades", "pf", "ev_bp", "mdd", "net_return")
MINUTE = 60_000
DAY = 1440 * MINUTE
FUNDING_STEP = DAY // 3
START_04 = 1604188800000  # 2020-11-01T00:00:00Z
START_38 = 1530403200000  # 2018-07-01T00:00:00Z
TRAIN_CUTOFF = 1699286400000  # 2023-11-06T16:00:00Z
LAST_OPEN = TRAIN_CUTOFF // DAY * DAY  # 2023-11-06T00:00:00Z
MONTHS_04 = pd.period_range("2020-11", "2023-11", freq="M")
MONTHS_38 = pd.period_range("2018-07", "2023-11", freq="M")
UM_PRICE = "um_klines_1m"
UM_FUNDING = "um_fundingRate"
SPOT_PRICE = "spot_klines_1m"
OHLC = ["open", "high", "low", "close"]
BETA_WINDOW = 60
REBAL_DAYS = 7
CHANNEL_BARS = 10
ATR_BARS = 14
SPOT_MIN_MONTH_RATIO = 0.95
SPOT_MIN_DAY_BARS = 60
FROZEN = "PREREG_I_CRYPTO_STAGE1_20261205.md"
FROZEN_SHA256 = "925ed11a3d6ce10a18981888a76bf1acd33c810144540d4f71612fdf0cbb76dd"


def data_path(path: Path) -> Path:
    expected = Path("/home/noroot/CODE/Coin_Trade/trading_data")
    if os.environ.get("TRADING_DATA_DIR") != str(expected):
        raise ValueError(f"TRADING_DATA_DIR must equal {expected}")
    if expected.is_symlink():
        require_trading_data_dir(str(expected))
        return require_within_trading_data(path)
    if not expected.is_dir() or expected.resolve(strict=True) != expected:
        raise ValueError("invalid regular trading_data root")
    path = path if path.is_absolute() else expected / path
    current = expected
    for part in path.relative_to(expected).parts:
        if part == "..":
            raise ValueError("parent traversal in data path")
        current = current / part
        if current.is_symlink():
            raise ValueError(f"symlink in data path: {current}")
    return path


def input_specs(root: Path):
    for kind, symbol, month in product((UM_PRICE, UM_FUNDING), UM_SYMBOLS, MONTHS_04):
        key = f"crypto/binance/{kind}/{symbol}/{month}.parquet"
        yield kind, symbol, month, key, data_path(root / key)
    for symbol, month in product(SPOT_SYMBOLS, MONTHS_38):
        key = f"crypto/binance/{SPOT_PRICE}/{symbol}/{month}.parquet"
        yield SPOT_PRICE, symbol, month, key, data_path(root / key)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify_inputs(root: Path, specs):
    manifest = data_path(root / "MANIFEST.csv")
    expected = {f"raw/{key}": path for _, _, _, key, path in specs}
    selected = {}
    with manifest.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            key = row["key"]
            if key not in expected:
                continue
            if key in selected:
                raise ValueError(f"duplicate manifest key: {key}")
            path = expected[key]
            metadata = path.stat(follow_symlinks=False)
            if (not stat.S_ISREG(metadata.st_mode)
                    or metadata.st_size != int(row["size_bytes"])
                    or digest(path) != row["sha256"]):
                raise ValueError(f"size/checksum mismatch: {key}")
            selected[key] = {"bytes": metadata.st_size, "sha256": row["sha256"]}
    if set(selected) != set(expected):
        raise ValueError(f"missing manifest entries: {sorted(expected.keys() - selected.keys())}")
    return selected


def month_range(month):
    return month.start_time.value // 1_000_000, (month + 1).start_time.value // 1_000_000


def _validate_ohlc(frame: pd.DataFrame, path: Path) -> None:
    if any(not pd.api.types.is_numeric_dtype(frame[col].dtype) for col in OHLC):
        raise ValueError(f"non-numeric OHLC dtype: {path}")
    prices = frame[OHLC].to_numpy(dtype=float)
    op, high, low, close = prices.T
    if (not np.isfinite(prices).all() or (low <= 0).any()
            or (low > np.minimum(op, close)).any()
            or (high < np.maximum(op, close)).any()):
        raise ValueError(f"invalid OHLC values: {path}")


def read_month(path: Path, month, kind: str) -> pd.DataFrame:
    start, end = month_range(month)
    min_start = START_38 if kind == SPOT_PRICE else START_04
    if start < min_start or start > LAST_OPEN:
        raise ValueError("month outside TRAIN")
    if kind in (UM_PRICE, SPOT_PRICE):
        time_col, columns = "open_time", ["open_time", *OHLC]
        stop = min(end, LAST_OPEN + MINUTE, TRAIN_CUTOFF)
    elif kind == UM_FUNDING:
        time_col = "calc_time"
        columns = [time_col, "funding_interval_hours", "last_funding_rate"]
        stop = min(end, LAST_OPEN + 1001, TRAIN_CUTOFF)
    else:
        raise ValueError(f"unsupported input kind: {kind}")
    frame = pq.read_table(
        path, columns=columns,
        filters=[(time_col, ">=", start), (time_col, "<", stop)],
        partitioning=None,
    ).to_pandas()
    times = frame.pop(time_col)
    if (not pd.api.types.is_integer_dtype(times.dtype) or times.isna().any()
            or (times < start).any() or (times >= stop).any()):
        raise ValueError(f"invalid {time_col} in {path.name}")
    idx = times.to_numpy(dtype=np.int64)
    frame.index = idx
    if kind == UM_PRICE:
        if not np.array_equal(idx, np.arange(start, stop, MINUTE)):
            raise ValueError(f"missing or disordered UM minutes: {path}")
        _validate_ohlc(frame, path)
    elif kind == SPOT_PRICE:
        expected_mins = (stop - start) // MINUTE
        if (len(idx) < SPOT_MIN_MONTH_RATIO * expected_mins
                or (idx % MINUTE != 0).any() or (np.diff(idx) <= 0).any()):
            raise ValueError(f"spot QA failed (alignment/order/coverage): {path}")
        _validate_ohlc(frame, path)
    return frame


def reduce_um_prices(minutes: pd.DataFrame):
    full = minutes.loc[minutes.index < LAST_OPEN]
    days = full.groupby(full.index // DAY * DAY).agg(
        open=("open", "first"), high=("high", "max"),
        low=("low", "min"), close=("close", "last"),
    )
    mark_mask = (full.index + MINUTE) % FUNDING_STEP == 0
    marks = full.loc[mark_mask, "close"].copy()
    marks.index += MINUTE
    return days, marks, minutes.loc[minutes.index == LAST_OPEN, "open"]


def reduce_spot_prices(minutes: pd.DataFrame):
    full = minutes.loc[minutes.index < LAST_OPEN]
    days = full.groupby(full.index // DAY * DAY).agg(
        open=("open", "first"), high=("high", "max"),
        low=("low", "min"), close=("close", "last"),
        count=("open", "size"),
    )
    return days, minutes.loc[minutes.index == LAST_OPEN, "open"]


def funding_cashflow(frame: pd.DataFrame, marks: pd.Series) -> pd.Series:
    raw_time = frame.index.to_numpy(dtype=np.int64)
    time = raw_time // MINUTE * MINUTE
    rates = frame["last_funding_rate"].to_numpy(dtype=float)
    expected = np.arange(START_04 + FUNDING_STEP, LAST_OPEN + 1, FUNDING_STEP)
    mask = time != START_04
    if ((raw_time < time).any() or (raw_time - time > 1000).any()
            or (np.diff(time) <= 0).any() or not np.array_equal(time[mask], expected)
            or not (frame["funding_interval_hours"] == 8).all()
            or not np.isfinite(rates).all() or (np.abs(rates) >= 1).any()):
        raise ValueError("missing or invalid 8-hour funding settlement")
    aligned = marks.reindex(expected).to_numpy(dtype=float)
    if not np.isfinite(aligned).all():
        raise ValueError("missing pre-settlement trade close")
    return pd.Series(aligned * rates[mask], index=expected)


def load_inputs(specs):
    um_parts = {s: [] for s in UM_SYMBOLS}
    um_fund = {s: [] for s in UM_SYMBOLS}
    spot_parts = {s: [] for s in SPOT_SYMBOLS}
    for kind, symbol, month, _, path in specs:
        frame = read_month(path, month, kind)
        if kind == UM_PRICE:
            um_parts[symbol].append(reduce_um_prices(frame))
        elif kind == UM_FUNDING:
            um_fund[symbol].append(frame)
        else:
            spot_parts[symbol].append(reduce_spot_prices(frame))
    um_bars, um_cashflows = _assemble_um(um_parts, um_fund)
    spot_bars = _assemble_spot(spot_parts)
    return um_bars, um_cashflows, spot_bars


def _assemble_um(um_parts, um_fund):
    expected_days = np.arange(START_04, LAST_OPEN, DAY)
    bars, cashflows = {}, {}
    for symbol in UM_SYMBOLS:
        daily, marks, final = (pd.concat(parts) for parts in zip(*um_parts[symbol]))
        if (not np.array_equal(daily.index.to_numpy(dtype=np.int64), expected_days)
                or LAST_OPEN not in final.index or len(final) != 1):
            raise ValueError(f"incomplete UM daily grid: {symbol}")
        daily.loc[LAST_OPEN, "open"] = float(final.loc[LAST_OPEN])
        bars[symbol] = daily
        cashflows[symbol] = funding_cashflow(pd.concat(um_fund[symbol]), marks)
    return bars, cashflows


def _assemble_spot(spot_parts):
    expected_days = np.arange(START_38, LAST_OPEN, DAY)
    bars = {}
    for symbol in SPOT_SYMBOLS:
        daily, final = (pd.concat(parts) for parts in zip(*spot_parts[symbol]))
        if (not np.array_equal(daily.index.to_numpy(dtype=np.int64), expected_days)
                or (daily["count"] < SPOT_MIN_DAY_BARS).any()
                or LAST_OPEN not in final.index or len(final) != 1):
            raise ValueError(f"incomplete spot daily grid or low bar count: {symbol}")
        daily = daily[OHLC].copy()
        daily.loc[LAST_OPEN, "open"] = float(final.loc[LAST_OPEN])
        bars[symbol] = daily
    return bars


def _average_ranks(values: np.ndarray) -> np.ndarray:
    return pd.Series(values).rank(method="average").to_numpy(dtype=float)


def _hysteresis_update(prev_target: np.ndarray, order: list[int], k_in: int, k_out: int) -> np.ndarray:
    n_syms = len(order)
    rank_desc = {sym_idx: pos + 1 for pos, sym_idx in enumerate(order)}
    kept_long = [i for i in order if prev_target[i] == 1 and rank_desc[i] <= k_out]
    add_long = [i for i in order if prev_target[i] != 1][: k_in - len(kept_long)]
    new_long = set(kept_long + add_long)
    kept_short = [i for i in reversed(order) if prev_target[i] == -1 and rank_desc[i] >= n_syms + 1 - k_out]
    add_short = [i for i in reversed(order) if prev_target[i] != -1][: k_in - len(kept_short)]
    new_short = set(kept_short + add_short)
    if len(new_long) != k_in or len(new_short) != k_in or not new_long.isdisjoint(new_short):
        raise RuntimeError("hysteresis invariant violated")
    target = np.zeros(n_syms, dtype=int)
    for i in new_long:
        target[i] = 1
    for i in new_short:
        target[i] = -1
    return target


def signals_newi04(closes: np.ndarray, lookback: int, band: tuple[int, int]):
    """Compute causal weekly hysteresis target matrix on complete daily closes."""
    n_days, n_syms = closes.shape
    btc_idx = UM_SYMBOLS.index("BTCUSDT")
    k_in, k_out = band
    ret = np.empty_like(closes, dtype=float)
    ret[0] = np.nan
    ret[1:] = closes[1:] / closes[:-1] - 1.0
    targets = np.zeros((n_days, n_syms), dtype=int)
    is_rebal = np.zeros(n_days, dtype=bool)
    prev_target = np.zeros(n_syms, dtype=int)
    for t in range(BETA_WINDOW, n_days, REBAL_DAYS):
        r_l = closes[t] / closes[t - lookback] - 1.0
        rv_l = np.std(ret[t - lookback + 1 : t + 1], axis=0, ddof=1)
        if not (np.isfinite(r_l).all() and np.isfinite(rv_l).all() and (rv_l > 0).all()):
            continue
        win = ret[t - BETA_WINDOW + 1 : t + 1]
        btc_win = win[:, btc_idx]
        down_mask = btc_win < 0
        if int(down_mask.sum()) < 5:
            continue
        x = btc_win[down_mask]
        var_x = float(np.var(x, ddof=1))
        if not np.isfinite(var_x) or var_x <= 0:
            continue
        y = win[down_mask]
        xc = x - x.mean()
        yc = y - y.mean(axis=0)
        beta_down = (xc[:, None] * yc).sum(axis=0) / ((len(x) - 1) * var_x)
        if not np.isfinite(beta_down).all():
            continue
        mom_vol = r_l / rv_l
        if not np.isfinite(mom_vol).all():
            continue
        score = _average_ranks(mom_vol) + _average_ranks(-beta_down)
        order = sorted(range(n_syms), key=lambda i: (-score[i], UM_SYMBOLS[i]))
        prev_target = _hysteresis_update(prev_target, order, k_in, k_out)
        targets[t] = prev_target
        is_rebal[t] = True
    return targets, is_rebal


def signals_newi38(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, bar_days: int, atr_mult: float):
    """Compute causal multi-day channel breakout + ATR trailing stop actions."""
    n_days, n_syms = closes.shape
    n_bars = n_days // bar_days
    usable = n_bars * bar_days
    b_high = highs[:usable].reshape(n_bars, bar_days, n_syms).max(axis=1)
    b_low = lows[:usable].reshape(n_bars, bar_days, n_syms).min(axis=1)
    b_close = closes[:usable].reshape(n_bars, bar_days, n_syms)[:, -1, :]
    tr = np.empty_like(b_close, dtype=float)
    tr[0] = b_high[0] - b_low[0]
    tr[1:] = np.maximum.reduce([
        b_high[1:] - b_low[1:],
        np.abs(b_high[1:] - b_close[:-1]),
        np.abs(b_low[1:] - b_close[:-1]),
    ])
    actions = np.zeros((n_days, n_syms), dtype=int)
    in_sig = np.zeros(n_syms, dtype=bool)
    peak = np.full(n_syms, np.nan, dtype=float)
    for k in range(ATR_BARS, n_bars):
        sig_day = (k + 1) * bar_days - 1
        atr = tr[k - ATR_BARS + 1 : k + 1].mean(axis=0)
        chan_high = b_high[k - CHANNEL_BARS : k].max(axis=0)
        for i in range(n_syms):
            if not in_sig[i]:
                if b_close[k, i] > chan_high[i] and np.isfinite(atr[i]) and atr[i] > 0:
                    actions[sig_day, i] = 1
                    in_sig[i] = True
                    peak[i] = b_close[k, i]
            else:
                if b_close[k, i] > peak[i]:
                    peak[i] = b_close[k, i]
                if np.isfinite(atr[i]) and b_close[k, i] < peak[i] - atr_mult * atr[i]:
                    actions[sig_day, i] = -1
                    in_sig[i] = False
                    peak[i] = np.nan
    return actions


@dataclass
class Position:
    quantity: float
    margin: float
    entry: float
    fee: float
    funding: float = 0.0

    def value(self, price: float) -> float:
        return self.margin + self.quantity * (price - self.entry)


@dataclass
class PathResult:
    nav: list
    trades: list
    fills: list
    failed: bool = False


def _close_leg(positions, index: int, price: float, fee: float, day: int, result: PathResult) -> float:
    pos = positions.pop(index)
    exit_fee = abs(pos.quantity) * price * fee
    cash_delta = pos.value(price) - exit_fee
    pnl = pos.quantity * (price - pos.entry) - pos.funding - pos.fee - exit_fee
    result.trades.append((pnl, pos.margin, index))
    result.fills.append((day, index, "exit", price, pos.quantity))
    return cash_delta


def _allocate_entries(entries, target_margin: float, cash: float, fee: float):
    if not entries or target_margin <= 0:
        return []
    total_target = len(entries) * target_margin
    available = max(0.0, cash / (1.0 + fee))
    scale = min(1.0, available / total_target) if total_target > 0 else 0.0
    margin = target_margin * scale
    if margin <= 1e-12:
        return []
    return [(idx, direction, margin) for idx, direction in entries]


def simulate_newi04(opens, closes, targets, is_rebal, settlements, k_in: int, fee: float, lag: int) -> PathResult:
    """00Z funding -> liquidation/rebal exits -> NAV check -> entries -> 08/16Z funding -> close NAV."""
    cash = 1.0
    positions: dict[int, Position] = {}
    result = PathResult([], [], [])
    final = len(opens) - 1
    for day, opening in enumerate(opens):
        for idx, pos in positions.items():
            pay = pos.quantity * settlements[day, 0, idx]
            pos.funding += pay
            cash -= pay
        if day == final:
            for idx in sorted(list(positions)):
                cash += _close_leg(positions, idx, opening[idx], fee, day, result)
            result.nav.append(cash)
            if cash <= 0 or not np.isfinite(cash):
                result.failed = True
            return result
        sig_day = day - lag
        rebal_now = sig_day >= 0 and bool(is_rebal[sig_day])
        if rebal_now:
            target = targets[sig_day]
            for idx in sorted(list(positions)):
                if int(np.sign(positions[idx].quantity)) != int(target[idx]):
                    cash += _close_leg(positions, idx, opening[idx], fee, day, result)
        nav = cash + sum(pos.value(opening[idx]) for idx, pos in positions.items())
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            return result
        if rebal_now:
            target = targets[sig_day]
            entries = [(i, int(target[i])) for i in range(len(opening))
                       if target[i] != 0 and i not in positions]
            for idx, direction, margin in _allocate_entries(entries, nav / (2 * k_in), cash, fee):
                qty = direction * margin / opening[idx]
                positions[idx] = Position(qty, margin, opening[idx], margin * fee)
                cash -= margin * (1.0 + fee)
                result.fills.append((day, idx, "entry", opening[idx], qty))
        for idx, pos in positions.items():
            pay = pos.quantity * settlements[day, 1:, idx].sum()
            pos.funding += pay
            cash -= pay
        closing = cash + sum(pos.value(closes[day, idx]) for idx, pos in positions.items())
        result.nav.append(closing)
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result
    return result


def simulate_newi38(opens, closes, actions, fee: float, lag: int) -> PathResult:
    """Spot long-only 8-slot simulator: exits -> NAV check -> entries -> close NAV."""
    cash = 1.0
    positions: dict[int, Position] = {}
    result = PathResult([], [], [])
    final = len(opens) - 1
    n_syms = opens.shape[1]
    for day, opening in enumerate(opens):
        if day == final:
            for idx in sorted(list(positions)):
                cash += _close_leg(positions, idx, opening[idx], fee, day, result)
            result.nav.append(cash)
            if cash <= 0 or not np.isfinite(cash):
                result.failed = True
            return result
        sig_day = day - lag
        if sig_day >= 0:
            act = actions[sig_day]
            for idx in sorted(list(positions)):
                if act[idx] == -1:
                    cash += _close_leg(positions, idx, opening[idx], fee, day, result)
        nav = cash + sum(pos.value(opening[idx]) for idx, pos in positions.items())
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            return result
        if sig_day >= 0:
            act = actions[sig_day]
            entries = [(i, 1) for i in range(n_syms) if act[i] == 1 and i not in positions]
            for idx, direction, margin in _allocate_entries(entries, nav / n_syms, cash, fee):
                qty = direction * margin / opening[idx]
                positions[idx] = Position(qty, margin, opening[idx], margin * fee)
                cash -= margin * (1.0 + fee)
                result.fills.append((day, idx, "entry", opening[idx], qty))
        closing = cash + sum(pos.value(closes[day, idx]) for idx, pos in positions.items())
        result.nav.append(closing)
        if closing <= 0 or not np.isfinite(closing):
            result.failed = True
            return result
    return result


def _top3_excluded_metrics(trades, symbols):
    by_sym = defaultdict(float)
    for pnl, _, idx in trades:
        by_sym[idx] += pnl
    if not by_sym:
        return None, None
    ranked = sorted(by_sym, key=lambda idx: (-by_sym[idx], symbols[idx]))
    excluded = set(ranked[:3])
    rem = [(pnl, margin) for pnl, margin, idx in trades if idx not in excluded]
    if not rem:
        return None, None
    rem_pnl = np.asarray([p for p, _ in rem], dtype=float)
    rem_loss = -rem_pnl[rem_pnl < 0].sum()
    ev_bp = float(np.mean([p / m for p, m in rem]) * 10_000)
    pf = float(rem_pnl[rem_pnl > 0].sum() / rem_loss) if rem_loss > 0 else None
    return ev_bp, pf


def score(path: PathResult, dates, symbols, btc_2022: float, btc_2018: float | None):
    if path.failed:
        return dict.fromkeys(METRICS) | {
            "status": "NAV_FAIL", "annual_returns": None, "positive_pnl_share": None,
            "top3_excl_ev_bp": None, "top3_excl_pf": None,
            "2018_relative": None, "2022_btc_relative": None,
        }
    pnl = np.asarray([p for p, _, _ in path.trades], dtype=float)
    loss = -pnl[pnl < 0].sum() if len(pnl) else 0.0
    nav = np.r_[1.0, path.nav]
    annual = pd.Series(path.nav, index=dates.year).groupby(level=0).last()
    previous = annual.shift(fill_value=1.0)
    gains = (annual - previous).clip(lower=0.0)
    returns = annual / previous - 1.0
    top3_ev, top3_pf = _top3_excluded_metrics(path.trades, symbols)
    rel_2018 = float(returns.loc[2018] - btc_2018) if (btc_2018 is not None and 2018 in returns.index) else None
    rel_2022 = float(returns.loc[2022] - btc_2022) if 2022 in returns.index else None
    return {
        "status": "OK",
        "trades": int(len(pnl)),
        "pf": float(pnl[pnl > 0].sum() / loss) if loss > 0 else None,
        "ev_bp": float(np.mean([p / m for p, m, _ in path.trades]) * 10_000) if len(pnl) else None,
        "mdd": float((1.0 - nav / np.maximum.accumulate(nav)).max()),
        "net_return": float(nav[-1] - 1.0),
        "annual_returns": {str(year): float(val) for year, val in returns.items()},
        "positive_pnl_share": (
            {str(year): float(val / gains.sum()) for year, val in gains.items()}
            if gains.sum() > 0 else None
        ),
        "top3_excl_ev_bp": top3_ev,
        "top3_excl_pf": top3_pf,
        "2018_relative": rel_2018,
        "2022_btc_relative": rel_2022,
    }


def _year_btc_return(btc_frame: pd.DataFrame, dates, year: int) -> float:
    sub = btc_frame.loc[dates.year == year]
    return float(sub.close.iloc[-1] / sub.open.iloc[0] - 1.0)


def evaluate_newi04(um_bars, um_cashflows):
    index = um_bars[UM_SYMBOLS[0]].index
    dates = pd.to_datetime(index, unit="ms", utc=True)
    opens = np.column_stack([um_bars[s]["open"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    closes = np.column_stack([um_bars[s]["close"].to_numpy(dtype=float) for s in UM_SYMBOLS])
    closes[-1] = opens[-1]
    settlements = np.stack([
        np.column_stack([
            um_cashflows[s].reindex(index + step * FUNDING_STEP, fill_value=0.0).to_numpy(dtype=float)
            for s in UM_SYMBOLS
        ])
        for step in range(3)
    ], axis=1)
    btc_2022 = _year_btc_return(um_bars["BTCUSDT"], dates, 2022)
    axes = GRIDS["NEWI-04"]
    cells = []
    for x, y in product(range(3), repeat=2):
        lookback, band = axes[0][x], axes[1][y]
        targets, is_rebal = signals_newi04(closes[:-1], lookback, band)
        scenarios = {}
        for name, (fee, lag) in SCENARIOS.items():
            path = simulate_newi04(opens, closes, targets, is_rebal, settlements, band[0], fee, lag)
            scenarios[name] = score(path, dates, UM_SYMBOLS, btc_2022, None)
        cells.append({
            "id": f"I04-{3 * x + y + 1:02}", "family": "NEWI-04",
            "axis_a": lookback, "axis_b": list(band), "x": x, "y": y, **scenarios,
        })
    return cells, btc_2022


def evaluate_newi38(spot_bars):
    index = spot_bars[SPOT_SYMBOLS[0]].index
    dates = pd.to_datetime(index, unit="ms", utc=True)
    opens = np.column_stack([spot_bars[s]["open"].to_numpy(dtype=float) for s in SPOT_SYMBOLS])
    highs = np.column_stack([spot_bars[s]["high"].to_numpy(dtype=float) for s in SPOT_SYMBOLS])
    lows = np.column_stack([spot_bars[s]["low"].to_numpy(dtype=float) for s in SPOT_SYMBOLS])
    closes = np.column_stack([spot_bars[s]["close"].to_numpy(dtype=float) for s in SPOT_SYMBOLS])
    closes[-1] = opens[-1]
    btc_2018 = _year_btc_return(spot_bars["BTCUSDT"], dates, 2018)
    btc_2022 = _year_btc_return(spot_bars["BTCUSDT"], dates, 2022)
    axes = GRIDS["NEWI-38"]
    cells = []
    for x, y in product(range(3), repeat=2):
        bar_days, atr_mult = axes[0][x], axes[1][y]
        actions = signals_newi38(highs[:-1], lows[:-1], closes[:-1], bar_days, atr_mult)
        scenarios = {}
        for name, (fee, lag) in SCENARIOS.items():
            path = simulate_newi38(opens, closes, actions, fee, lag)
            scenarios[name] = score(path, dates, SPOT_SYMBOLS, btc_2022, btc_2018)
        cells.append({
            "id": f"I38-{3 * x + y + 1:02}", "family": "NEWI-38",
            "axis_a": bar_days, "axis_b": atr_mult, "x": x, "y": y, **scenarios,
        })
    return cells, btc_2018, btc_2022


def summaries(cells):
    output = {}
    for family in GRIDS:
        rows = [cell for cell in cells if cell["family"] == family]
        for row in rows:
            value = row["base"]["net_return"]
            neighbors = [other for other in rows if other is not row
                         and max(abs(row["x"] - other["x"]), abs(row["y"] - other["y"])) == 1]
            fraction = None
            if value is not None and value > 0:
                fraction = sum(
                    other["base"]["net_return"] is not None
                    and other["base"]["net_return"] >= 0.5 * value
                    for other in neighbors
                ) / len(neighbors)
            row.update(
                neighbors=len(neighbors), flatness=fraction,
                flatness_pass=fraction is not None and fraction >= 0.7,
                edge=(row["x"], row["y"]) != (1, 1),
            )
        ranked = sorted(
            (row for row in rows if row["base"]["net_return"] is not None),
            key=lambda row: (-row["base"]["net_return"], row["id"]),
        )
        winner = ranked[0] if ranked else None
        promotable = bool(
            winner and not winner["edge"]
            and winner["base"]["net_return"] > 0
            and winner["flatness_pass"]
        )
        stats = {}
        for scenario, metric in product(SCENARIOS, METRICS):
            values = [row[scenario][metric] for row in rows if row[scenario][metric] is not None]
            stats[f"{scenario}_{metric}"] = {
                "n": len(values),
                "median": float(np.median(values)) if values else None,
                "q25": float(np.quantile(values, 0.25)) if values else None,
            }
        output[family] = {
            "winner": winner["id"] if winner else None,
            "winner_promotable": promotable,
            "stats": stats,
        }
    return output


def write_output(path: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent) as stream:
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
        os.link(stream.name, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path, help="local raw/ directory containing MANIFEST.csv")
    parser.add_argument("--out", required=True, type=Path, help="new .json output path under trading_data")
    args = parser.parse_args()
    try:
        raw, out = data_path(args.data_root), data_path(args.out)
        if (out.suffix != ".json" or out.exists() or not out.parent.is_dir()
                or not raw.is_dir() or out.is_relative_to(raw)):
            raise ValueError("require existing raw/ and a new .json outside raw/ in an existing output directory")
        prereg_sha = digest(Path(__file__).with_name(FROZEN))
        if prereg_sha != FROZEN_SHA256:
            raise ValueError(f"frozen prereg SHA-256 mismatch: {prereg_sha}")
        specs = list(input_specs(raw))
        manifest = verify_inputs(raw, specs)
        um_bars, um_cashflows, spot_bars = load_inputs(specs)
        cells_04, btc_2022_um = evaluate_newi04(um_bars, um_cashflows)
        cells_38, btc_2018_spot, btc_2022_spot = evaluate_newi38(spot_bars)
        cells = cells_04 + cells_38
        report = {
            "scope": "TRAIN_ONLY_NOT_G",
            "train_cutoff_ms": TRAIN_CUTOFF,
            "last_open_ms": LAST_OPEN,
            "prereg_sha256": prereg_sha,
            "code_sha256": digest(Path(__file__)),
            "input_manifest": manifest,
            "benchmarks": {
                "newi04_btc_um_2022": btc_2022_um,
                "newi38_btc_spot_2018_partial": btc_2018_spot,
                "newi38_btc_spot_2018_note": "partial_2018-07-01_to_2018-12-31_includes_warmup_days_45_75_105_cash",
                "newi38_btc_spot_2022": btc_2022_spot,
            },
            "cells": cells,
            "families": summaries(cells),
        }
        write_output(out, json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"PLAN_I crypto stage 1: {exc}\n")


if __name__ == "__main__":
    main()
