"""KR-X01 fixed 4B TRAIN execution and independent daily/trade accounting."""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import os
from pathlib import Path

from kr_slot_train import BUY_RATE, SELL_RATE, TRAIN_END, _cutoff_day, _price
from kr_volreg_v4_train import splice, valid_open
from metrics import curve_metrics, trade_metrics
from research_paths import require_trading_data_dir, require_within_trading_data

GRID = tuple((k / 1000, h) for k in (5, 10, 15) for h in (2, 5, 10))
ROOT = Path("cache/orderblock/train_split/2018-10-26")
INPUTS = (
    ("us_design_etf.parquet", "ticker", "SPY", ("adj_close",), 51226,
     "3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2"),
    ("kr_ks200_index.parquet", "code", "KS200", ("open", "close"), 2176,
     "c28c4ac04c9302d44bb58430e844338319559b167924cf1705c0122ec14330fa"),
    ("kr_design_etf.parquet", "code", "069500", ("open", "close"), 10200,
     "36d19d1edd090f35243bc46f86e9b1d43c8832a043877324d4ac2fd3645b9ef5"),
)


def load_inputs(*, end_ms, approved_symbols):
    cutoff = _cutoff_day(end_ms)
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if not {"SPY", "KS200", "069500"} <= set(approved_symbols):
        raise ValueError("QA approval required for SPY, KS200 and 069500")
    import pyarrow.parquet as pq

    data = {}
    for name, column, symbol, fields, count, digest in INPUTS:
        path = require_within_trading_data(root / ROOT / name)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("TRAIN input checksum mismatch")
            stream.seek(0)
            reader = pq.ParquetFile(stream)
            if reader.metadata.num_rows != count:
                raise ValueError("TRAIN row count mismatch")
            rows = reader.read(columns=["date", column, *fields]).to_pylist()
        selected = {}
        for row in rows:
            day = row["date"]
            day = day.date() if isinstance(day, datetime) else day
            if type(day) is not date or day > TRAIN_END:
                raise ValueError("invalid derived TRAIN date")
            if day <= cutoff and row[column] == symbol:
                if day in selected:
                    raise ValueError("duplicate TRAIN session")
                selected[day] = {**row, "date": day}
        data[symbol] = selected
    return data


def _signals(days, spy, threshold, hold):
    """Only the newest strictly earlier US session may release a fresh shock."""
    dates = sorted(spy)
    previous_us = None
    last_shock = None
    start = None
    targets, shocks = [], []
    for i, day in enumerate(days):
        j = bisect_left(dates, day) - 1
        us = dates[j] if j >= 1 else None
        shock = False
        if us is not None and us != previous_us:
            previous_us = us
            close, previous = _price(spy[us]), _price(spy[dates[j - 1]])
            if close is not None and previous is not None:
                if start is None:
                    start = i
                if close / previous <= 1 - threshold:
                    last_shock = i
                    shock = True
        shocks.append(shock)
        targets.append(last_shock is None or i - last_shock >= hold)
    if start is None:
        raise ValueError("no observable SPY return")
    return start, targets, shocks


def build_targets(days, spy, threshold, hold):
    start, targets, _ = _signals(days, spy, threshold, hold)
    return start, targets


def absorption_test(bars, shocks, hold, start):
    """Preregistered one-sided Welch comparison on open-to-open windows."""
    from statistics import mean
    from scipy.stats import ttest_ind

    sample, control = [], []
    for i in range(start, len(bars) - hold):
        before = any(shocks[max(start, i-hold):i])
        if before:
            continue
        first, last = bars[i], bars[i+hold]
        if not valid_open(first) or not valid_open(last):
            continue
        level = _ratio(first.close, first.open)
        for bar in bars[i+1:i+hold]:
            level *= _ratio(bar.close, bar.prev_close)
        result = level * _ratio(last.open, last.prev_close) - 1
        (sample if shocks[i] else control).append(result)
    difference = mean(sample) - mean(control) if sample and control else None
    pvalue = None
    if len(sample) >= 2 and len(control) >= 2:
        from math import isfinite
        estimate = float(ttest_ind(sample, control, equal_var=False, alternative="less").pvalue)
        pvalue = estimate if isfinite(estimate) else None
    return {"shock_count": len(sample), "control_count": len(control),
            "mean_difference": difference, "pvalue": pvalue,
            "rejected": pvalue is not None and pvalue < .05 and difference < -.0051}


def _slippage(bar):
    ratio = bar.open / bar.prev_close
    if 0.98 < ratio < 1.02:
        return .001
    if .95 < ratio < 1.05:
        return .003
    return .005


def _ratio(end, base):
    if _price(end) is None or _price(base) is None:
        raise ValueError("ACCT_FAIL")
    return end / base


@dataclass(frozen=True)
class Trade:
    entry: date
    exit: date
    status: str
    gross_return: float
    entry_cost: float
    exit_cost: float

    @property
    def net_return(self):
        return self.gross_return - self.entry_cost - self.exit_cost

    def row(self):
        return {"entry": self.entry.isoformat(), "exit": self.exit.isoformat(),
                "status": self.status, "gross_return": self.gross_return,
                "entry_cost": self.entry_cost, "exit_cost": self.exit_cost,
                "net_return": self.net_return}


def _simulate(bars, targets, start, cost_multiplier):
    entry = None
    value = 1.0
    mismatch = 0
    fills, daily = [], []
    for i in range(start, len(bars)):
        bar = bars[i]
        last = i == len(bars) - 1
        wanted = targets[i] and not last
        tradable = valid_open(bar)
        pnl = 0.0
        if entry is not None and (last or (not wanted and tradable)):
            exit_cost = (SELL_RATE + (_slippage(bar) if tradable else .005)) * cost_multiplier
            final = value * _ratio(bar.open, bar.prev_close) if tradable else value
            fills.append(Trade(entry[0], bar.day, "FILLED" if tradable else "END_FAIL",
                               final - 1, entry[1], exit_cost))
            pnl = final - value - exit_cost
            entry = None
        elif entry is not None:
            marked = value * _ratio(bar.close, bar.prev_close)
            pnl, value = marked - value, marked
        elif wanted and tradable:
            entry = (bar.day, (BUY_RATE + _slippage(bar)) * cost_multiplier)
            value = _ratio(bar.close, bar.open)
            pnl = value - 1 - entry[1]
        mismatch = mismatch + 1 if wanted != (entry is not None) else 0
        if mismatch > 5:
            raise ValueError("EXEC_FAIL")
        daily.append((bar.day, pnl))
    return {"label": "TRAIN_ONLY_NOT_G", "trades": tuple(fills), "daily": tuple(daily),
            "trade_metrics": trade_metrics([trade.net_return for trade in fills]),
            "curve": curve_metrics([pnl for _, pnl in daily], 252)}


def run_x01(index_rows, etf_rows, spy, *, end_ms, threshold, hold,
            cost_multiplier=1, delay=0):
    cutoff = _cutoff_day(end_ms)
    if (threshold, hold) not in GRID or cost_multiplier not in (1, 2) or delay not in (0, 1):
        raise ValueError("outside fixed KR-X01 settings")
    for dates in ([r["date"] for r in index_rows], [r["date"] for r in etf_rows], list(spy)):
        if len(set(dates)) != len(dates) or any(type(day) is not date or day > cutoff for day in dates):
            raise ValueError("invalid or out-of-TRAIN session")
    bars, _ = splice(index_rows, etf_rows)
    days = [bar.day for bar in bars]
    start, targets, shocks = _signals(days, spy, threshold, hold)
    if delay:
        targets = [False, *targets[:-1]]
        targets[start] = False
    return {
        "strategy": _simulate(bars, targets, start, cost_multiplier),
        "benchmark": _simulate(bars, [True] * len(bars), start, cost_multiplier),
        "absorption": absorption_test(bars, shocks, hold, start),
    }
