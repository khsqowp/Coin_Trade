"""Lint the Lane V cross-market preregistration using prereg_lint's fixed-profile validator."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from prereg_lint import lint_fixed_profile, read_contract
from research_paths import require_trading_data_dir, require_within_repository


PLAN_I_LANE_V_CROSS_MKT = {
    "profile": "plan_i_lane_v_cross_mkt",
    "crypto_cutoff_ms": 1699286400000,
    "crypto_last_open_ms": 1699228800000,
    "crypto_start_month": "2018-07",
    "crypto_symbols": [
        "ADAUSDT", "BNBUSDT", "BTCUSDT", "ETCUSDT",
        "ETHUSDT", "LTCUSDT", "TRXUSDT", "XRPUSDT",
    ],
    "us_cutoff": "2018-10-26",
    "us_start": "2004-11-18",
    "us_etf_symbols": [
        "DIA", "EEM", "EFA", "GLD", "IWM", "LQD", "MDY", "QQQ", "SPY",
    ],
    "us_treasury_symbols": ["IEF", "TLT"],
    "newi39_lookbacks": [20, 60, 120],
    "newi39_vol_targets": [0.1, 0.15, 0.2],
    "newi39_rebal_days": 5,
    "newi39_warmup": 120,
    "newi40_compress_q": [0.25, 0.35, 0.45],
    "newi40_atr_mults": [2.0, 2.5, 3.0, 3.5],
    "newi40_rv_short": 10,
    "newi40_rv_long": 60,
    "newi40_pct_window": 120,
    "newi40_channel_bars": 20,
    "newi40_atr_bars": 14,
    "newi40_warmup": 180,
    "settings": 21,
    "crypto_entry_bp": 6,
    "crypto_exit_bp": 6,
    "us_entry_bp": 10,
    "us_exit_bp": 10,
    "cost_multiplier": 2,
    "delay_bars": 1,
    "funding": "none",
    "scope": "TRAIN_ONLY_NOT_G",
}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = require_within_repository(
        Path(__file__).absolute().with_name("PREREG_V_CROSS_MKT_20261206.md")
    )
    document = path.read_text(encoding="utf-8")
    try:
        contract = read_contract(document)
    except ValueError as exc:
        errors = [f"SCHEMA: {exc}"]
    else:
        if not isinstance(contract, dict):
            errors = ["SCHEMA: expected a JSON object"]
        else:
            errors = lint_fixed_profile(
                document, contract, PLAN_I_LANE_V_CROSS_MKT, "PLAN_I_LANE_V_CROSS_MKT"
            )
    print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
    for error in errors:
        print(f"  {error}")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
