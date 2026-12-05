"""Lint the Lane S preregistration using prereg_lint's fixed-profile validator."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from prereg_lint import lint_fixed_profile, read_contract
from research_paths import require_trading_data_dir, require_within_repository


PLAN_I_CRYPTO_LANE_S = {
    "profile": "plan_i_crypto_lane_s",
    "cutoff_ms": 1699286400000,
    "last_open_ms": 1699228800000,
    "spot_symbols": [
        "ADAUSDT", "BNBUSDT", "BTCUSDT", "ETCUSDT",
        "ETHUSDT", "LTCUSDT", "TRXUSDT", "XRPUSDT",
    ],
    "um_symbols": [
        "AAVEUSDT", "ADAUSDT", "ATOMUSDT", "AVAXUSDT", "BCHUSDT",
        "BNBUSDT", "BTCUSDT", "CRVUSDT", "DOGEUSDT", "DOTUSDT",
        "ETCUSDT", "ETHUSDT", "LINKUSDT", "RUNEUSDT", "UNIUSDT",
    ],
    "newi05_start_month": "2018-07",
    "newi05_sweep_atr": [0.25, 0.5, 1.0],
    "newi05_vol_mult": [1.5, 2.0, 2.5],
    "newi05_swing_days": 20,
    "newi05_atr_days": 14,
    "newi05_vol_window": 20,
    "newi05_hold_days": 10,
    "newi05_max_concurrent": 4,
    "newi05_max_daily_entries": 2,
    "newi06_start_month": "2020-11",
    "newi06_vol_accel_min": [1.1, 1.25, 1.5],
    "newi06_ami_ratio_max": [0.7, 0.85, 1.0],
    "newi06_fast_window": 7,
    "newi06_slow_window": 30,
    "newi06_breakout_days": 20,
    "newi06_exit_days": 10,
    "newi06_atr_window": 20,
    "newi06_k_max": 6,
    "newi06_max_daily_entries": 2,
    "zero_volume_policy": "1m_zero_sum_daily_zero_nan_no_ffill",
    "settings": 18,
    "entry_bp": 6,
    "exit_bp": 6,
    "cost_multiplier": 2,
    "delay_bars": 1,
    "funding_newi05": "none",
    "funding_newi06": "signed",
    "scope": "TRAIN_ONLY_NOT_G",
}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = require_within_repository(
        Path(__file__).absolute().with_name("PREREG_I_CRYPTO_LANE_S_20261206.md")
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
                document, contract, PLAN_I_CRYPTO_LANE_S, "PLAN_I_CRYPTO_LANE_S"
            )
    print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
    for error in errors:
        print(f"  {error}")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
