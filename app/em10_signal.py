"""EM10 Toss market data and fixed monthly signal.

Bootstrap solely from paginated recent Toss adjusted candles. The local
research Parquet ending 2026-05-31 cannot supply a live 253-close window.
Toss adjustment equivalence to Yahoo adj_close is unverified.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from math import isfinite
import time
from zoneinfo import ZoneInfo

import requests

from app.toss_price import BASE_URL, issue_token

ET = ZoneInfo("America/New_York")
SECTORS = ("XLE", "XLF", "XLK", "XLV", "XLY", "XLP")
ASSETS = (*SECTORS, "SHY")
BENCHMARK = "SPY"
LOOKBACK = 252


@dataclass(frozen=True)
class Session:
    day: date
    opens: datetime
    closes: datetime


def _get(path: str, params: dict):
    response = requests.get(f"{BASE_URL}{path}",
                            headers={"Authorization": f"Bearer {issue_token()}"},
                            params=params, timeout=10, allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError("TOSS_MARKET_DATA_FAILED")
    return response.json()["result"]


def _session(row):
    regular = row["regularMarket"]
    if regular is None:
        return None
    day = date.fromisoformat(row["date"])
    opens = datetime.fromisoformat(regular["startTime"])
    closes = datetime.fromisoformat(regular["endTime"])
    if (opens.tzinfo is None or closes.tzinfo is None or opens >= closes
            or opens.astimezone(ET).date() != day or closes.astimezone(ET).date() != day):
        raise ValueError("INVALID_MARKET_SESSION")
    return Session(day, opens, closes)


def market_sessions(day: date) -> tuple[Session | None, Session]:
    result = _get("/api/v1/market-calendar/US", {"date": day.isoformat()})
    today = _session(result["today"])
    following = _session(result["nextBusinessDay"])
    if (date.fromisoformat(result["today"]["date"]) != day or following is None
            or following.day <= day):
        raise ValueError("INVALID_MARKET_CALENDAR")
    return today, following


def _usd_price(row, field: str) -> float:
    if row["currency"] != "USD":
        raise ValueError("INVALID_CANDLE_CURRENCY")
    price = float(row[field])
    if not isfinite(price) or price <= 0:
        raise ValueError("INVALID_CANDLE_PRICE")
    return price


def daily_closes(symbol: str, session: Session, *, history: bool) -> dict[date, float]:
    """Use Toss-adjusted OHLC to bootstrap all 253 common-session observations."""
    params = {"symbol": symbol, "interval": "1d", "adjusted": "true",
              "count": 200 if history else 5,
              "before": datetime.combine(session.day, datetime.max.time(), ET).isoformat()}
    result = {}
    visited = set()
    for _ in range(3 if history else 1):
        payload = _get("/api/v1/candles", params)
        for row in payload["candles"]:
            # Toss labels daily candles by their date component, as in the existing adapter.
            day = date.fromisoformat(row["timestamp"].split("T", 1)[0])
            if day <= session.day:
                price = _usd_price(row, "closePrice")
                if day in result and result[day] != price:
                    raise ValueError("INCONSISTENT_DAILY_CANDLE")
                result[day] = price
        cursor = payload.get("nextBefore")
        if len(result) >= 350 or not cursor or cursor in visited:
            break
        visited.add(cursor)
        params = {**params, "before": cursor}
    if session.day not in result:
        raise RuntimeError("SESSION_CLOSE_UNAVAILABLE")
    return result


def opening_price(symbol: str, session: Session) -> float:
    """Approximate the regular open with the first regular minute candle open."""
    before = session.opens + timedelta(minutes=1) - timedelta(microseconds=1)
    payload = _get("/api/v1/candles", {
        "symbol": symbol, "interval": "1m", "adjusted": "true",
        "count": 1, "before": before.isoformat(timespec="milliseconds"),
    })
    for row in payload["candles"]:
        stamp = datetime.fromisoformat(row["timestamp"])
        if stamp.tzinfo is not None and stamp == session.opens:
            return _usd_price(row, "openPrice")
    raise RuntimeError("REGULAR_OPEN_UNAVAILABLE")


@lru_cache(maxsize=600)
def _previous_session(day: date) -> date:
    # Cache confirmed links so subsequent months fetch only new calendar dates.
    time.sleep(0.25)
    result = _get("/api/v1/market-calendar/US", {"date": day.isoformat()})
    today = _session(result["today"])
    previous = _session(result["previousBusinessDay"])
    if today is None or today.day != day or previous is None or previous.day >= day:
        raise ValueError("INVALID_MARKET_CALENDAR_CHAIN")
    return previous.day


def required_sessions(day: date) -> tuple[date, ...]:
    days = [day]
    for _ in range(LOOKBACK):
        days.append(_previous_session(days[-1]))
    return tuple(reversed(days))


def monthly_signal(day: date, closes: dict[str, dict[date, float]],
                   expected_sessions: tuple[date, ...]) -> tuple[dict, list, dict]:
    """Use exactly 253 exchange sessions, including the signal day."""
    if (len(expected_sessions) != LOOKBACK + 1 or expected_sessions[-1] != day
            or any(a >= b for a, b in zip(expected_sessions, expected_sessions[1:]))):
        raise ValueError("INVALID_SIGNAL_CALENDAR")
    for symbol in ASSETS:
        series = closes.get(symbol, {})
        for required_day in expected_sessions:
            price = series.get(required_day)
            if price is None or not isfinite(price) or price <= 0:
                raise ValueError("INSUFFICIENT_COMMON_CLOSES")
    start = expected_sessions[0]
    momentum = {symbol: closes[symbol][day] / closes[symbol][start] - 1 for symbol in SECTORS}
    selected = sorted(SECTORS, key=momentum.__getitem__, reverse=True)[:2]
    weights = dict.fromkeys(ASSETS, 0.0)
    for symbol in selected:
        weights[symbol if momentum[symbol] > 0 else "SHY"] += 0.5
    return momentum, selected, weights
