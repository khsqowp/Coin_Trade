"""Market benchmark contract and paired, cost-after-NAV metrics."""
from __future__ import annotations

import numpy as np
import pandas as pd

WINDOWS = {
    "coin": ("2020-11-01", "2023-10-31"),
    "us": ("2004-11-01", "2018-10-26"),
    "kr": ("1900-01-01", "2018-10-26"),
}
ANNUAL = {"coin": 365, "us": 252, "kr": 252}
BENCHMARKS = {
    "coin": ("BTC", "ALT_EW", "BTC_CASH_50_50"),
    "us": ("SPY", "QQQ", "SPY_IEF_60_40", "ETF_EW"),
    "kr": ("KOSPI200_TR",),
}
COIN_FEE = .0006


def validate_nav(nav: pd.Series, market: str) -> None:
    idx = nav.index
    if (not isinstance(idx, pd.DatetimeIndex) or idx.tz is not None or idx.hasnans
            or not idx.is_unique or not idx.is_monotonic_increasing
            or not idx.equals(idx.normalize()) or nav.empty):
        raise ValueError("NAV requires unique, ordered, timezone-naive daily dates")
    if idx[-1] > pd.Timestamp(WINDOWS[market][1]):
        raise ValueError("NAV exceeds RM1 TRAIN boundary")
    if not np.isfinite(nav).all() or (nav <= 0).any():
        raise ValueError("NAV must be finite and positive")


def _metrics(returns: pd.Series, annual: int) -> dict:
    log_returns = np.log1p(returns)
    path = np.r_[0., log_returns.cumsum()]
    volatility = returns.std(ddof=1)
    return {
        "total_return": float(np.expm1(path[-1])),
        "cagr": float(np.expm1(log_returns.mean() * annual)),
        "sharpe": float(returns.mean() / volatility * np.sqrt(annual)) if volatility > 0 else None,
        "mdd": float(-np.expm1((path - np.maximum.accumulate(path)).min())),
    }


def _relative(paired: pd.DataFrame, annual: int) -> dict:
    if paired.empty:
        return {"status": "DATA_INSUFFICIENT", "days": 0}
    s, b = (_metrics(paired[col], annual) for col in ("strategy", "benchmark"))
    return {
        "status": "SCORED", "days": len(paired), "strategy": s, "benchmark": b,
        "excess_cagr": s["cagr"] - b["cagr"],
        "excess_sharpe": (s["sharpe"] - b["sharpe"]
                          if s["sharpe"] is not None and b["sharpe"] is not None else None),
        "mdd_difference": s["mdd"] - b["mdd"],
        "relative_return": (1 + s["total_return"]) / (1 + b["total_return"]) - 1,
    }


def _btc_paths(raw: pd.Series) -> dict[str, pd.Series]:
    # The source is a gross spot buy-and-hold path. Treat the first close as
    # the common valuation anchor and book both sides of 6 bp trading costs.
    net = raw / raw.iloc[0] / (1 + COIN_FEE)
    net.iloc[0] = 1.
    net.iloc[-1] *= 1 - COIN_FEE
    return {"BTC": net, "BTC_CASH_50_50": .5 * net + .5}


def simulate_static_reference(market: str, name: str, panel, warmup: int, **kwargs):
    """Optional BA2 adapter for in-memory TRAIN panels. RM1 replay never calls it."""
    from ba2_eval import simulate_coin_static_ew, simulate_us_60_40, simulate_us_static_ew

    simulator = {
        ("coin", "ALT_EW"): simulate_coin_static_ew,
        ("us", "SPY_IEF_60_40"): simulate_us_60_40,
        ("us", "ETF_EW"): simulate_us_static_ew,
    }[market, name]
    if panel.dates[-1] > pd.Timestamp(WINDOWS[market][1], tz=panel.dates.tz):
        raise ValueError("static panel exceeds RM1 TRAIN boundary")
    if market == "coin" and "BTCUSDT" in panel.symbols:
        raise ValueError("ALT_EW requires an alt-only point-in-time panel")
    return simulator(panel, warmup, **kwargs)


class BenchmarkSuite:
    """Compare a saved strategy NAV with saved benchmark NAVs on matched sessions."""

    def __init__(self, market: str, saved: dict[str, pd.Series], *, gross_btc=None):
        self.market = market
        self.saved = dict(saved)
        invalid = set(self.saved) - set(BENCHMARKS[market])
        if invalid or (gross_btc is not None and (market != "coin" or
                       {"BTC", "BTC_CASH_50_50"} & self.saved.keys())):
            raise ValueError("invalid or ambiguous benchmark selection")
        self.gross_btc = gross_btc
        for nav in self.saved.values():
            validate_nav(nav, market)
        if gross_btc is not None:
            validate_nav(gross_btc, market)

    def score(self, strategy: pd.Series, labels: pd.Series) -> dict:
        validate_nav(strategy, self.market)
        return {name: self._score_one(name, strategy, labels)
                for name in BENCHMARKS[self.market]}

    def _score_one(self, name, strategy, labels):
        benchmark = self.saved.get(name)
        gross = name in ("BTC", "BTC_CASH_50_50") and self.gross_btc is not None
        if gross:
            benchmark = self.gross_btc
        if benchmark is None or len(benchmark) < 2:
            return {"status": "DATA_INSUFFICIENT", "reason": "saved benchmark NAV unavailable"}
        start = max(strategy.index[0], benchmark.index[0], pd.Timestamp(WINDOWS[self.market][0]))
        end = min(strategy.index[-1], benchmark.index[-1])
        strategy, benchmark = strategy.loc[start:end], benchmark.loc[start:end]
        if len(strategy) < 2 or not strategy.index.equals(benchmark.index):
            return {"status": "DATA_INSUFFICIENT", "reason": "insufficient matching sessions or internal gap"}
        if gross:
            benchmark = _btc_paths(benchmark)[name]
        paired = pd.DataFrame({"strategy": strategy, "benchmark": benchmark}).pct_change().iloc[1:]
        if not np.isfinite(paired).all().all() or (paired <= -1).any().any():
            raise ValueError("invalid paired NAV returns")
        state = labels.reindex(paired.index)
        groups = {"all": paired}
        for label in ("bull", "bear", "sideways", "warmup"):
            groups[label] = paired[state.eq(label)]
        intervals = []
        for label, chunk in paired.groupby(state.ne(state.shift()).cumsum()):
            if pd.notna(state.loc[chunk.index[0]]):
                intervals.append({"start": str(chunk.index[0].date()), "end": str(chunk.index[-1].date()),
                                  "label": state.loc[chunk.index[0]], **_relative(chunk, ANNUAL[self.market])})
        return {"status": "SCORED", "anchor": str(start.date()), "end": str(end.date()),
                "groups": {key: _relative(group, ANNUAL[self.market]) for key, group in groups.items()},
                "unlabeled_days": int(state.isna().sum()), "intervals": intervals}
