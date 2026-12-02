"""Observation-only EM10 loop. All fills are simulated in the local JSON ledger."""

from datetime import datetime, timedelta, timezone
from functools import lru_cache
from math import fsum, isfinite
import time

from app.em10_signal import (ASSETS, BENCHMARK, ET, daily_closes, market_sessions,
                             monthly_signal, opening_price, required_sessions)
from app.em10_state import SEED_CASH_USD, load_state, save_state

FEE = 0.0006
CLOSE_DELAY = timedelta(minutes=10)
OPEN_WINDOW = timedelta(minutes=15)
POLL = 30


def _events(state, entries):
    state["trade_log"] = (state["trade_log"] + entries)[-2000:]


def _open_rebalance(state, session, now):
    pending = state["pending_target_state"]
    weights = pending["weights"]
    if (set(weights) != set(ASSETS) or any(w not in (0, .5, 1) for w in weights.values())
            or fsum(weights.values()) != 1 or any(weights[s] > .5 for s in ASSETS if s != "SHY")):
        raise ValueError("INVALID_EM10_WEIGHTS")
    active = [s for s in ASSETS if state["holdings"][s] or weights[s]]
    prices = {s: opening_price(s, session) for s in active}
    spy = opening_price(BENCHMARK, session) if state["spy_shares"] is None else None
    before = {s: state["holdings"][s] * prices[s] for s in active}
    nav = state["cash_usd"] + fsum(before.values())
    if not isfinite(nav) or nav <= 0:
        raise ValueError("INVALID_PAPER_NAV")

    # Solve net NAV = pre-cost NAV minus 6bp per dollar actually traded.
    after = nav
    for _ in range(10):
        after = nav - FEE * fsum(abs(after * weights[s] - before[s]) for s in active)
    target = {s: after * weights[s] / prices[s] for s in active}
    trades = []
    for symbol in sorted(active, key=lambda s: target[s] - state["holdings"][s]):
        delta = target[symbol] - state["holdings"][symbol]
        if abs(delta) > 1e-12:
            trades.append({
                "ts": now.isoformat(), "session": session.day.isoformat(), "symbol": symbol,
                "side": "buy" if delta > 0 else "sell", "qty": abs(delta),
                "price": prices[symbol], "cost_usd": abs(delta) * prices[symbol] * FEE,
                "message": f"EM10 가상 체결 {symbol}",
            })
    if spy is not None:
        state["spy_shares"] = SEED_CASH_USD / (spy * (1 + FEE))
        state["spy_nav"] = state["spy_shares"] * spy
    state.update(
        holdings={s: target.get(s, 0.0) for s in ASSETS},
        cash_usd=0.0,
        nav_usd=after,
        executed_weights=dict(weights),
        pending_target_state=None,
        last_rebalance_date=session.day.isoformat(),
    )
    _events(state, trades)


def _mark_close(state, session, now):
    prices = {s: daily_closes(s, session, history=False)[session.day]
              for s in ASSETS if state["holdings"][s]}
    spy = (daily_closes(BENCHMARK, session, history=False)[session.day]
           if state["spy_shares"] is not None else None)
    state["nav_usd"] = state["cash_usd"] + fsum(
        state["holdings"][s] * price for s, price in prices.items()
    )
    if spy is not None:
        state["spy_nav"] = state["spy_shares"] * spy
    state["last_mark_date"] = session.day.isoformat()
    point = {"ts": now.isoformat(), "nav": state["nav_usd"], "spy_nav": state["spy_nav"]}
    state["equity_history"] = (state["equity_history"] + [point])[-3650:]


def cycle(state, now, today, following):
    """Execute only the saved next-session target, then process confirmed closes."""
    changed = False
    pending = state["pending_target_state"]
    day = now.astimezone(ET).date().isoformat()
    if pending is not None:
        expected = pending["execution_date"]
        if day > expected or (day == expected and today and now >= today.opens + OPEN_WINDOW):
            state["pending_target_state"] = None
            _events(state, [{"ts": now.isoformat(), "message": "EM10 시가 체결 기한 초과",
                             "session": expected, "code": "MISSED_OPEN"}])
            changed = True
        elif day == expected and today and today.opens + timedelta(minutes=1) <= now < today.closes:
            _open_rebalance(state, today, now)
            changed = True

    if today is None or now < today.closes + CLOSE_DELAY:
        return changed
    if (today.day.year, today.day.month) != (following.day.year, following.day.month) and (
            state["last_signal_date"] != day):
        closes = {symbol: daily_closes(symbol, today, history=True) for symbol in ASSETS}
        momentum, selected, weights = monthly_signal(today.day, closes, required_sessions(today.day))
        state.update(momentum=momentum, selected=selected, last_signal_date=day,
                     pending_target_state={"signal_date": day,
                                           "execution_date": following.day.isoformat(),
                                           "weights": weights})
        changed = True
    if state["last_mark_date"] != day:
        _mark_close(state, today, now)
        changed = True
    return changed


@lru_cache(maxsize=2)
def _calendar(day, quarter_hour):
    return market_sessions(day)


def _delay(failures):
    return POLL if not failures else min(300, POLL * 2 ** min(failures, 4))


def main():
    state = load_state()
    if not state["equity_history"]:
        save_state(state)
    failures = 0
    while True:
        try:
            now = datetime.now(timezone.utc)
            state = load_state()
            today, following = _calendar(now.astimezone(ET).date(), int(now.timestamp()) // 900)
            if cycle(state, now, today, following):
                save_state(state)
            failures = 0
        except Exception:
            failures += 1
            print("EM10_CYCLE_FAILED", flush=True)
        time.sleep(_delay(failures))


if __name__ == "__main__":
    main()
