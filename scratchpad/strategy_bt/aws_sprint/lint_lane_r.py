"""Lint the Lane R (NEWI-37R) preregistration using prereg_lint's fixed-profile validator."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from prereg_lint import lint_fixed_profile, read_contract
from research_paths import require_trading_data_dir, require_within_repository


PLAN_I_CRYPTO_LANE_R_NEWI37R = {
    "profile": "plan_i_crypto_lane_r_newi37r",
    "followup_of_prereg_sha256": "0ddba730e2e703508388cf93e1c97a45958595a840c82a6f2676d8daa0bd7c1d",
    "followup_of_registry_id": 274,
    "cutoff_ms": 1699286400000,
    "last_open_ms": 1699228800000,
    "um_symbols": [
        "AAVEUSDT", "ADAUSDT", "ATOMUSDT", "AVAXUSDT", "BCHUSDT",
        "BNBUSDT", "BTCUSDT", "CRVUSDT", "DOGEUSDT", "DOTUSDT",
        "ETCUSDT", "ETHUSDT", "LINKUSDT", "RUNEUSDT", "UNIUSDT",
    ],
    "newi37r_start_month": "2020-11",
    "newi37r_breakout_days": [8, 10, 15, 20, 25, 40, 60],
    "newi37r_exit_days": [3, 5, 10, 14, 21],
    "newi37r_beta_window": 60,
    "newi37r_atr_window": 20,
    "newi37r_beta_clip": 2.0,
    "newi37r_k_max": 6,
    "newi37r_max_daily_entries": 2,
    "settings": 35,
    "additional_denominator": 35,
    "entry_bp": 6,
    "exit_bp": 6,
    "cost_multiplier": 2,
    "delay_bars": 1,
    "funding": "signed",
    "null_tests": [
        "random_symbol_sign",
        "circular_shift",
        "joint_circular_symbol_sign",
    ],
    "null_draws": 1000,
    "null_seeds": {
        "random_symbol_sign": 202612061,
        "circular_shift": 202612062,
        "joint_circular_symbol_sign": 202612063,
    },
    "null_statistic": "base_net_return",
    "null_nav_fail_value": -1.0,
    "null_threshold": "linear_p95_strict",
    "survivorship_delisted_um_count": 0,
    "scope": "TRAIN_ONLY_NOT_G",
}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = require_within_repository(
        Path(__file__).absolute().with_name("PREREG_R_NEWI37R_20261206.md")
    )
    document = path.read_text(encoding="utf-8")
    errors = lint_fixed_profile(
        document, read_contract(document), PLAN_I_CRYPTO_LANE_R_NEWI37R, "PLAN_I_CRYPTO_LANE_R_NEWI37R"
    )
    print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
    for error in errors:
        print(f"  {error}")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
