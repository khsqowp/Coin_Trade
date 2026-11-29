"""국장·미장 상대모멘텀 로테이션 순수 가상매매.

토스 현재가와 일봉으로 계획과 가상 체결을 계산하고 로컬 상태에 저장한다.
장 마감 뒤 계획을 세우고 지정된 다음 장중 구간에 매도부터 처리한다.
"""
from __future__ import annotations

import datetime as dt
from math import isfinite
import os
import time
from zoneinfo import ZoneInfo

import pandas as pd

from app.toss_price import CandleLookupError, get_daily_closes, get_prices
from app.stock_rotation_universe import KR_UNIVERSE, US_UNIVERSE
from app.stock_rotation_state import load_state, log_event, now_iso, save_state
from app.trading_control import read_command

MARKET = os.environ.get("ROTATION_MARKET", "KR").upper()
BOT_ID = "kr-rotation" if MARKET == "KR" else "us-rotation"
TOP_K = int(os.environ.get("ROTATION_TOP_K", "8"))
REGIME = os.environ.get("ROTATION_REGIME", "ew_sma200")
LOOP_SLEEP_SECONDS = int(os.environ.get("ROTATION_LOOP_SLEEP_SECONDS", "10"))
MARKET_CURRENCY = "KRW" if MARKET == "KR" else "USD"
BACKOFF_MIN_SECONDS = 15
BACKOFF_MAX_SECONDS = 300
# equity_history 표본 개수 상한 — 10초 사이클마다 무조건 찍으면 20000개 상한으론 최대 2.3일치밖에
# 못 담아 momentum_rotation_loop.py와 같은 "일간/주간/월간/전체 다 똑같다" 문제가 그대로
# 재현됨(2026-09-26 발견). momentum_rotation_loop.py의 표본 게이트를 재사용해 사이클 주기와
# 분리하고, 상한도 5분 간격 기준 90일치(25920개)로 맞춘다.
EQUITY_HISTORY_MAX_POINTS = int(os.environ.get("ROTATION_EQUITY_HISTORY_MAX_POINTS", "25920"))

if MARKET == "KR":
    LOOKBACK = int(os.environ.get("ROTATION_LOOKBACK", "20"))
    REBAL_DAYS = int(os.environ.get("ROTATION_REBAL_DAYS", "10"))
    TZ = ZoneInfo("Asia/Seoul")
    ORDER_WINDOW = (dt.time(9, 5), dt.time(15, 15))
    PLAN_AFTER = dt.time(15, 40)
else:
    LOOKBACK = int(os.environ.get("ROTATION_LOOKBACK", "120"))
    REBAL_DAYS = int(os.environ.get("ROTATION_REBAL_DAYS", "20"))
    TZ = ZoneInfo("America/New_York")
    ORDER_WINDOW = (dt.time(9, 40), dt.time(15, 50))
    PLAN_AFTER = dt.time(16, 5)


# ----- 시장별 어댑터 -------------------------------------------------------------

_NAMES = dict(KR_UNIVERSE) if MARKET == "KR" else {s: name for s, _, name in US_UNIVERSE}
BUDGET = float(os.environ.get("ROTATION_BUDGET", "0")) or (
    5_000_000 if MARKET == "KR" else 5_000_000 / 1400
)


def _initialize_paper_ledger(state: dict) -> None:
    if "paper_cash" in state or "paper_positions" in state:
        if ("paper_cash" not in state or "paper_positions" not in state
                or state.get("paper_currency") != MARKET_CURRENCY):
            raise ValueError("PAPER_LEDGER_INVALID")
        return
    if (state.get("held_symbols") or state.get("broker", {}).get("positions")
            or state.get("entry_cost") or state.get("pending_sells") or state.get("pending_buys")):
        raise ValueError("LEGACY_STATE_NOT_FLAT")
    cash = BUDGET + state.get("realized_pnl", 0.0)
    if not isfinite(cash) or cash < 0:
        raise ValueError("PAPER_CASH_INVALID")
    state.update(paper_cash=cash, paper_positions={}, paper_currency=MARKET_CURRENCY)


def _quotes(symbols) -> dict[str, float]:
    requested = sorted(set(symbols))
    if not requested:
        return {}
    quotes = get_prices(requested)
    if any(symbol not in quotes or not isfinite(quotes[symbol]) or quotes[symbol] <= 0
           for symbol in requested):
        raise ValueError("PRICE_INCOMPLETE")
    return quotes


def _paper_snapshot(state: dict, quotes: dict | None = None) -> dict:
    held = state["paper_positions"]
    quotes = _quotes(held) if quotes is None else quotes
    positions = {}
    for symbol, qty in held.items():
        price = quotes[symbol]
        cost = state["entry_cost"][symbol]
        value = qty * price
        positions[symbol] = {"qty": qty, "price": price, "eval_amt": value,
                             "purchase_amt": cost, "pnl": value - cost,
                             "pnl_pct": (value / cost - 1) * 100}
    return {"positions": positions, "held": held,
            "unrealized": sum(p["pnl"] for p in positions.values()),
            "pos_eval": sum(p["eval_amt"] for p in positions.values()),
            "queried_ts": now_iso()}


def _load_closes() -> pd.DataFrame:
    series = {}
    today = _market_today()
    since = (today - dt.timedelta(days=max(LOOKBACK + 1, 200) * 2)).isoformat()
    cutoff = today if dt.datetime.now(TZ).time() >= PLAN_AFTER else today - dt.timedelta(days=1)
    for symbol in _NAMES:
        time.sleep(0.25)
        try:
            closes = get_daily_closes(symbol, since, max_pages=3)
        except CandleLookupError as exc:
            if exc.status != 404:
                raise
            continue
        valid = {day: price for day, price in closes.items()
                 if day <= cutoff.isoformat() and isfinite(price) and price > 0}
        if valid:
            series[symbol] = pd.Series(valid)
    frame = pd.DataFrame(series).reindex(columns=list(_NAMES)).sort_index()
    return frame[frame.notna().mean(axis=1) >= 0.6]


def _target_basket(closes: pd.DataFrame) -> tuple[list[str], bool]:
    """반환: (상위 K 종목, 레짐이 전액현금인지)."""
    if len(closes) < max(LOOKBACK + 1, 200):
        return [], False
    rets = closes.pct_change(fill_method=None)
    ew_index = (1 + rets.mean(axis=1).fillna(0.0)).cumprod()
    cash = REGIME == "ew_sma200" and ew_index.iloc[-1] < ew_index.rolling(200).mean().iloc[-1]
    if cash:
        return [], True
    mom = closes.iloc[-1] / closes.iloc[-1 - LOOKBACK] - 1
    mom = mom.dropna()
    mom = mom[closes.iloc[-1].notna()]
    if len(mom) < TOP_K:
        return [], False
    return list(mom.sort_values(ascending=False).index[:TOP_K]), False


def _market_today() -> dt.date:
    return dt.datetime.now(TZ).date()


def plan_rebalance(state: dict, force: bool = False) -> None:
    today = _market_today().isoformat()
    if not force and state.get("last_plan_date") == today:
        return

    last_rb = state.get("last_rebalance_date")
    if not force and last_rb:
        gap = (_market_today() - dt.date.fromisoformat(last_rb)).days
        if gap < REBAL_DAYS:
            state["last_plan_date"] = today
            save_state(state)
            return

    log_event(state, f"[{MARKET}] 리밸런스 계획{' (수동)' if force else ''} — 룩백 {LOOKBACK}일, top {TOP_K}, 레짐 {REGIME}")
    closes = _load_closes()
    if closes.empty:
        log_event(state, f"[{MARKET}] 시세 자료가 비어 계획 보류")
        return
    target, regime_cash = _target_basket(closes)
    if not target and not regime_cash:
        log_event(state, f"[{MARKET}] 데이터 부족 — 계획 보류 ({closes.shape})")
        return

    held = set(state["paper_positions"])
    tgt = set(target)
    state["pending_sells"] = sorted(held - tgt)
    state["pending_buys"] = [s for s in target if s not in held]
    state["target_basket"] = target
    state["regime_cash"] = regime_cash
    state["last_plan_date"] = today
    state["symbol_names"] = _NAMES
    # 새 계획이 섰으면 수동 정지 해제 — 큐 소비하며 재진입한다.
    state["manual_flat"] = False
    state["manual_flat_pending"] = False
    state["manual_flat_ts"] = None
    log_event(state, f"[{MARKET}] 계획 완료 — 목표 {target or '전액현금'} / "
                     f"매도 {state['pending_sells']} / 매수 {state['pending_buys']}")
    save_state(state)


def _record_equity(state: dict, snap: dict | None = None) -> None:
    """가상 장부의 평가액을 기존 대시보드 형식으로 저장한다."""
    if snap is None:
        snap = _paper_snapshot(state)

    unrealized = snap["unrealized"]              # 가상 평가손익 합
    realized = state.get("realized_pnl", 0.0)    # 가상 체결 원장
    total = realized + unrealized
    strategy_equity = state["paper_cash"] + snap["pos_eval"]
    deployed = snap["pos_eval"]                  # 가상 보유의 평가금액 합
    entry_value = sum(p["purchase_amt"] for p in snap["positions"].values())  # 매입금액(진입금액) 합

    state["broker"] = {
        "queried_ts": snap["queried_ts"],
        "source": "paper",
        "currency": MARKET_CURRENCY,
        "cash": state["paper_cash"],
        "positions": snap["positions"],
        "positions_eval": deployed,
        "positions_entry": entry_value,
        "positions_unrealized_pnl": unrealized,
        "account_cash_krw": state["paper_cash"] if MARKET == "KR" else None,
        "account_total_krw": state["paper_cash"] + deployed if MARKET == "KR" else None,
    }
    state["broker"]["manual_flat"] = bool(state.get("manual_flat", False))
    state["broker"]["manual_flat_pending"] = bool(state.get("manual_flat_pending", False))
    state["broker"]["manual_flat_ts"] = state.get("manual_flat_ts")
    state["held_symbols"] = sorted(snap["held"])
    state["unrealized_pnl"] = unrealized
    state["equity"] = strategy_equity
    state["budget"] = BUDGET
    state["entry_value"] = entry_value
    state["deployed_value"] = deployed
    state["return_pct"] = (total / BUDGET * 100) if BUDGET > 0 else 0.0

    history = state.get("equity_history") or []
    try:
        previous = dt.datetime.fromisoformat(history[-1]["ts"])
        sample_now = (dt.datetime.now(dt.timezone.utc) - previous).total_seconds() >= 300
    except (IndexError, KeyError, TypeError, ValueError):
        sample_now = True
    if sample_now:
        hist = state.setdefault("position_history", {})
        for symbol, p in snap["positions"].items():
            hist.setdefault(symbol, []).append({"ts": now_iso(), "price": p["price"], "unrealized_pnl": p["pnl"]})
            hist[symbol] = hist[symbol][-EQUITY_HISTORY_MAX_POINTS:]
        state["equity_history"] = (state.get("equity_history", []) + [
            {"ts": now_iso(), "total_pnl": total, "equity": strategy_equity, "deployed": deployed}
        ])[-EQUITY_HISTORY_MAX_POINTS:]
        daily = state.setdefault("equity_history_daily", [])
        today = dt.datetime.now(dt.timezone.utc).date().isoformat()
        point = {"ts": today, "value": total}
        if daily and daily[-1]["ts"] == today:
            daily[-1] = point
        else:
            daily.append(point)
            state["equity_history_daily"] = daily[-3650:]


def consume_queue(state: dict) -> None:
    held = state["paper_positions"]
    sells = [symbol for symbol in state["pending_sells"] if symbol in held]
    buys = [symbol for symbol in state["pending_buys"] if symbol not in held]
    quotes = _quotes(set(held) | set(buys))
    for symbol in sells:
        qty = held.pop(symbol)
        proceeds = qty * quotes[symbol]
        realized = proceeds - state["entry_cost"].pop(symbol)
        state["paper_cash"] += proceeds
        state["realized_pnl"] += realized
        log_event(state, f"[{MARKET} 가상매도] {symbol} {qty}주 실현 {realized:+,.2f}")

    per_name = BUDGET / max(len(state["target_basket"]), 1)
    for symbol in buys:
        price = quotes[symbol]
        qty = int(min(per_name, state["paper_cash"]) // price)
        if qty > 0:
            cost = qty * price
            state["paper_cash"] -= cost
            held[symbol] = qty
            state["entry_cost"][symbol] = cost
            log_event(state, f"[{MARKET} 가상매수] {symbol} {qty}주 @ {price:,.2f}")

    state["pending_sells"] = []
    state["pending_buys"] = []
    if state.get("last_plan_date"):
        state["last_rebalance_date"] = state["last_plan_date"]
    _record_equity(state, _paper_snapshot(state, quotes))
    save_state(state)


def _in_order_window(now: dt.datetime) -> bool:
    return now.weekday() < 5 and ORDER_WINDOW[0] <= now.time() <= ORDER_WINDOW[1]


def _flatten_now(state: dict) -> None:
    """보유 전량을 매도 큐에 넣고 즉시 소비한다(장중 전제)."""
    held = state["paper_positions"]
    state["pending_buys"] = []
    state["target_basket"] = []
    if not held:
        state["pending_sells"] = []
        return
    state["pending_sells"] = sorted(held)
    log_event(state, f"[{MARKET}] 수동 즉시 매도 — {sorted(held)} 처분")
    consume_queue(state)


def _handle_control(state: dict, cmd: dict, now: dt.datetime) -> None:
    if state.get("consumed_control_nonce") == cmd["nonce"]:
        return
    if cmd["cmd"] == "flatten":
        state["manual_flat"] = True
        state["manual_flat_ts"] = now_iso()
        if _in_order_window(now):
            _flatten_now(state)
            state["manual_flat_pending"] = bool(state.get("pending_sells"))
        else:
            state["manual_flat_pending"] = True
            log_event(state, f"[{MARKET}] 수동 청산 명령 — 장 마감 중, 다음 개장 시 실행 대기")
    elif cmd["cmd"] == "enter":
        plan_rebalance(state, force=True)  # state 를 제자리 변경
        state["manual_flat"] = False
        state["manual_flat_pending"] = False
        state["manual_flat_ts"] = None
        log_event(state, f"[{MARKET}] 수동 즉시 진입 — 현 시점 랭킹으로 목표 재계산, 매수 큐 적재 "
                         f"(장중이면 이번 사이클, 장외면 개장 시 체결)")
    state["consumed_control_nonce"] = cmd["nonce"]
    save_state(state)


def _cycle_delay(failures: int) -> int:
    if not failures:
        return LOOP_SLEEP_SECONDS
    return min(BACKOFF_MAX_SECONDS, BACKOFF_MIN_SECONDS * 2 ** min(failures - 1, 5))


def main() -> None:
    state = load_state()
    _initialize_paper_ledger(state)
    log_event(state, f"[{MARKET}] 로테이션 페이퍼봇 시작 — 룩백 {LOOKBACK}/리밸 {REBAL_DAYS}일/"
                     f"top {TOP_K}/레짐 {REGIME}, 예산 {BUDGET:,.0f}")
    save_state(state)

    local_failures = 0
    last_snapshot = 0.0

    while True:
        try:
            now = dt.datetime.now(TZ)

            # 수동 제어 명령 (즉시 매도 / 즉시 진입)
            cmd = read_command(BOT_ID)
            if cmd:
                state = load_state()
                if state.get("consumed_control_nonce") != cmd["nonce"]:
                    _handle_control(state, cmd, now)

            # 장 마감 중 접수한 청산 명령 — 개장하면 실행
            state = load_state()
            if state.get("manual_flat_pending") and _in_order_window(now):
                _flatten_now(state)
                if not state.get("pending_sells"):
                    state["manual_flat_pending"] = False
                _record_equity(state)
                save_state(state)
                last_snapshot = time.monotonic()

            if now.weekday() < 5:
                if ORDER_WINDOW[0] <= now.time() <= ORDER_WINDOW[1]:
                    state = load_state()
                    if state.get("pending_sells") or state.get("pending_buys"):
                        consume_queue(state)
                    else:
                        _record_equity(state)
                        save_state(state)
                    last_snapshot = time.monotonic()
                elif now.time() >= PLAN_AFTER:
                    state = load_state()
                    plan_rebalance(state)
                    state = load_state()
                    _record_equity(state)
                    save_state(state)
                    last_snapshot = time.monotonic()

            # 장 시간 밖에는 15분마다 가상 평가액을 갱신한다.
            if time.monotonic() - last_snapshot > 900:
                state = load_state()
                _record_equity(state)
                save_state(state)
                last_snapshot = time.monotonic()

            if state.get("consecutive_cycle_failures"):
                state["consecutive_cycle_failures"] = 0
                save_state(state)
            local_failures = 0
        except Exception:  # API 응답 본문은 상태와 로그에 남기지 않는다.
            local_failures += 1
            state = load_state()
            failures = state.get("consecutive_cycle_failures", 0) + 1
            state["consecutive_cycle_failures"] = failures
            state["last_cycle_error"] = "PAPER_CYCLE_FAILED"
            state["last_cycle_error_ts"] = now_iso()
            # 연결 문제가 오래 이어져도 매번 로그를 남기는 대신
            # 처음 발생 시점과 이후 30회 단위로만 남긴다 — 대시보드 배지가 실시간 카운트를 보여준다.
            if failures == 1 or failures % 30 == 0:
                log_event(state, f"[{MARKET}] 루프 사이클 실패(연속 {failures}회): PAPER_CYCLE_FAILED")
            save_state(state)

        time.sleep(_cycle_delay(local_failures))


if __name__ == "__main__":
    main()
