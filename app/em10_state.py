"""Atomic local ledger for the observation-only EM10 paper portfolio."""

import json
from pathlib import Path

from app.em10_signal import ASSETS
from app.state_io import atomic_write_json

STATE_PATH = Path("/app/data/em10_state.json")
SEED_CASH_USD = 100_000.0
LABELS = {
    "strategy_id": "EM10",
    "observation_only": True,
    "g_gate_passed": False,
    "evidence_status": "ETF50_EXPLORATION_CONTAMINATED",
    "signal_price_basis": "TOSS_ADJUSTED_CLOSE",
    "yahoo_adj_close_match": "UNVERIFIED",
    "fill_price_basis": "TOSS_FIRST_REGULAR_MINUTE_ADJUSTED_OPEN",
}


def new_state() -> dict:
    return {
        **LABELS,
        "nav_usd": SEED_CASH_USD,
        "cash_usd": SEED_CASH_USD,
        "spy_nav": SEED_CASH_USD,
        "spy_shares": None,
        "holdings": dict.fromkeys(ASSETS, 0.0),
        "executed_weights": dict.fromkeys(ASSETS, 0.0),
        "equity_history": [],
        "trade_log": [],
        "last_signal_date": None,
        "last_rebalance_date": None,
        "last_mark_date": None,
        "pending_target_state": None,
        "momentum": {},
        "selected": [],
    }


def load_state() -> dict:
    if not STATE_PATH.exists():
        return new_state()
    state = json.loads(STATE_PATH.read_text())
    if any(state.get(key) != value for key, value in LABELS.items()) or new_state().keys() - state.keys():
        raise ValueError("INVALID_EM10_STATE")
    return state


def save_state(state: dict) -> None:
    atomic_write_json(STATE_PATH, state)
