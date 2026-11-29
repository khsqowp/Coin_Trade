"""국장·미장 로테이션 가상 장부와 대시보드 상태 저장소."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from app.state_io import atomic_write_json

STATE_PATH = Path(os.environ.get("ROTATION_STATE_PATH", "/app/data/stock_rotation_state.json"))
CURRENCY = os.environ.get("ROTATION_CURRENCY", "KRW")

_DEFAULT_STATE = {
    "entry_cost": {},            # {symbol: 매수원가}
    "symbol_names": {},          # {symbol: 표시명}
    "realized_pnl": 0.0,         # 누적 실현손익
    "target_basket": [],         # 최근 리밸런스가 정한 목표 보유 종목
    "pending_sells": [],         # 다음 장중에 처분할 종목
    "pending_buys": [],          # 다음 장중에 매수할 종목
    "last_plan_date": None,      # 리밸런스 계획을 세운 마지막 시장일 "YYYY-MM-DD"
    "last_rebalance_date": None, # 큐를 다 소비해 실제 리밸런스가 끝난 마지막 시장일
    "regime_cash": False,        # 최근 계획에서 레짐필터가 전액현금을 지시했는지
    "trade_log": [],
    "equity_history": [],        # [{ts, total_pnl, equity}]
    "position_history": {},      # {symbol: [{ts, price, unrealized_pnl}]}
    # --- 수동 제어 (즉시 매도 / 즉시 진입) ---
    "manual_flat": False,        # True면 전량 매도 상태로 정지, 자동 재진입 안 함
    "manual_flat_ts": None,
    "manual_flat_pending": False,  # 장 마감 중 청산 명령 — 다음 개장 때 실행 대기
    "consumed_control_nonce": None,
    # --- 봇 헬스 (시세 조회·가상 장부 처리 상태) ---
    "consecutive_cycle_failures": 0,  # 연속으로 실패한 루프 사이클 수, 한 번이라도 성공하면 0으로 리셋
    "last_cycle_error": None,         # 마지막 실패 사유 문자열
    "last_cycle_error_ts": None,      # 마지막 실패 시각
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_state() -> dict:
    if not STATE_PATH.exists():
        return json.loads(json.dumps(_DEFAULT_STATE))
    state = json.loads(STATE_PATH.read_text())
    for key, default in _DEFAULT_STATE.items():
        state.setdefault(key, json.loads(json.dumps(default)))
    return state


def save_state(state: dict) -> None:
    atomic_write_json(STATE_PATH, state)


def log_event(state: dict, message: str) -> None:
    entry = {"ts": now_iso(), "message": message}
    state.setdefault("trade_log", []).append(entry)
    state["trade_log"] = state["trade_log"][-2000:]
    print(f"[{entry['ts']}] {message}", flush=True)
