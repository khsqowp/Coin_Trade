"""TRAIN-only ETF input and benchmark-relative performance calculations."""

from datetime import date, datetime, time, timezone
from math import isfinite, prod
import os
from pathlib import Path

from research_paths import require_trading_data_dir, require_within_trading_data

TRAIN_END = date(2018, 10, 26)
TRAIN_END_MS = int(datetime.combine(TRAIN_END, time.max, timezone.utc).timestamp() * 1000)
ROUND_TRIP_BPS = {"US": 20, "KR": 31}


def load_train_panel(path: Path, *, end_ms: int):
    """Scan a daily Parquet panel with an inclusive TRAIN predicate and no cache."""
    if type(end_ms) is not int or end_ms > TRAIN_END_MS:
        raise ValueError("end_ms must be an integer at or before the common TRAIN cutoff")
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if not Path(path).is_absolute():
        raise ValueError("an absolute ETF panel path is required")
    source = require_within_trading_data(path)
    if not source.is_file():
        raise ValueError("ETF panel must be a single Parquet file")

    import pyarrow as pa
    import pyarrow.dataset as ds

    panel = ds.dataset(source, format="parquet")
    field = panel.schema.field("date")
    cutoff = datetime.fromtimestamp(end_ms / 1000, timezone.utc)
    if pa.types.is_date(field.type):
        bound = cutoff.date()
    elif pa.types.is_timestamp(field.type):
        bound = cutoff if field.type.tz else cutoff.replace(tzinfo=None)
    else:
        raise ValueError("ETF panel date must be an Arrow date or timestamp")
    return panel.to_table(filter=ds.field("date") <= pa.scalar(bound, type=field.type))


def signal_history(sessions, closes, *, signal_day: date) -> tuple:
    """Return closes observed by a signal evaluated at the named session close."""
    sessions, closes = tuple(sessions), tuple(closes)
    if len(sessions) != len(closes):
        raise ValueError("sessions and closes must have equal length")
    _validate_sessions(sessions)
    if signal_day not in sessions:
        raise ValueError("signal_day must identify a session")
    return closes[:sessions.index(signal_day) + 1]


def evaluate(sessions, gross_returns, benchmark_returns, round_trip_turnover, *, market: str):
    """Compare aligned daily returns; turnover is completed round trips in NAV units.

    Charge each leg on its execution day by passing half the traded NAV fraction
    per leg. The benchmark series is used as supplied. Values are decimal returns.
    """
    days = tuple(sessions)
    gross, benchmark, turnover = map(tuple, (gross_returns, benchmark_returns, round_trip_turnover))
    if not days or not len(days) == len(gross) == len(benchmark) == len(turnover):
        raise ValueError("evaluation requires nonempty, aligned sessions and returns")
    _validate_sessions(days)
    if market not in ROUND_TRIP_BPS:
        raise ValueError("market must be US or KR")
    if any(not isfinite(value) or value < 0 for value in turnover):
        raise ValueError("turnover must be finite and nonnegative")

    rate = ROUND_TRIP_BPS[market] / 10_000
    net = tuple(r - rate * traded for r, traded in zip(gross, turnover))
    strategy_nav, benchmark_nav = _nav(net), _nav(benchmark)
    annual = _period_returns(days, net, benchmark, lambda day: day.year)
    half_year = _period_returns(days, net, benchmark, lambda day: (day.year, (day.month - 1) // 6 + 1))
    return {
        **_compare(strategy_nav[-1] - 1, benchmark_nav[-1] - 1),
        "max_drawdown": _compare(_mdd(strategy_nav), _mdd(benchmark_nav)),
        "benchmark_declines": _declines(days, strategy_nav, benchmark_nav),
        "annual": annual,
        "half_year": half_year,
        "profit_concentration": {
            "largest_year_share": _largest_profit_share(strategy_nav, days, lambda day: day.year),
            "largest_half_year_share": _largest_profit_share(
                strategy_nav, days, lambda day: (day.year, (day.month - 1) // 6 + 1)
            ),
        },
    }


def _validate_sessions(sessions):
    if any(type(day) is not date for day in sessions):
        raise ValueError("sessions must be calendar dates")
    if any(left >= right for left, right in zip(sessions, sessions[1:])):
        raise ValueError("sessions must be unique and strictly increasing")


def _nav(returns):
    nav = [1.0]
    for value in returns:
        if not isfinite(value) or value <= -1:
            raise ValueError("returns must be finite and greater than -100%")
        nav.append(nav[-1] * (1 + value))
        if not isfinite(nav[-1]) or nav[-1] <= 0:
            raise ValueError("compounded equity is outside the supported range")
    return nav


def _compare(strategy, benchmark):
    return {"strategy": strategy, "benchmark": benchmark, "excess": strategy - benchmark}


def _mdd(nav):
    peak, drawdown = 1.0, 0.0
    for value in nav:
        peak = max(peak, value)
        drawdown = min(drawdown, value / peak - 1)
    return drawdown


def _declines(days, strategy, benchmark):
    """Compare returns during contiguous spells below each benchmark threshold."""
    output = {}
    for threshold in (-0.10, -0.20):
        spells = []
        peak, start = 1.0, None
        for index, value in enumerate(benchmark[1:], 1):
            peak = max(peak, value)
            below = value <= peak * (1 + threshold)
            if below and start is None:
                start = index
            if start is not None and (not below or index == len(days)):
                end = index if below else index - 1
                spells.append({
                    "start": days[start - 1], "end": days[end - 1],
                    **_compare(strategy[end] / strategy[start - 1] - 1,
                               benchmark[end] / benchmark[start - 1] - 1),
                })
                start = None
        output[threshold] = spells
    return output


def _period_returns(days, strategy, benchmark, key):
    buckets = {}
    for day, left, right in zip(days, strategy, benchmark):
        strategy_factors, benchmark_factors = buckets.setdefault(key(day), ([], []))
        strategy_factors.append(1 + left)
        benchmark_factors.append(1 + right)
    return {period: _compare(prod(left) - 1, prod(right) - 1)
            for period, (left, right) in buckets.items()}


def _largest_profit_share(nav, days, key):
    """Largest period equity gain as a share of total net gain, if positive."""
    total = nav[-1] - 1
    if total <= 0:
        return None
    gains = {}
    for day, before, after in zip(days, nav, nav[1:]):
        period = key(day)
        gains[period] = gains.get(period, 0.0) + (after - before)
    return max(gains.values()) / total
