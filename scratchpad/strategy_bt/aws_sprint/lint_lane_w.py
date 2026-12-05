"""Lint the Lane W preregistration using prereg_lint's fixed-profile validator."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from prereg_lint import lint_fixed_profile, read_contract
from research_paths import require_trading_data_dir, require_within_repository


PLAN_G_CRYPTO_LANE_W = {
    "profile": "plan_g_crypto_lane_w",
    "cutoff_ms": 1699286400000,
    "last_open_ms": 1699228800000,
    "start_month": "2020-11",
    "end_month": "2023-11",
    "um_symbols": [
        "AAVEUSDT", "ADAUSDT", "ATOMUSDT", "AVAXUSDT", "BCHUSDT",
        "BNBUSDT", "BTCUSDT", "CRVUSDT", "DOGEUSDT", "DOTUSDT",
        "ETCUSDT", "ETHUSDT", "LINKUSDT", "RUNEUSDT", "UNIUSDT",
    ],
    "warmup_days": 60,
    "k_per_side": 3,
    "newg03_short_win": 3,
    "newg03_long_wins": [14, 28, 56],
    "newg03_rebal_days": [3, 7, 14],
    "newg03_min_matched_mins": 720,
    "newg09_lookbacks": [7, 14, 28],
    "newg09_rebal_days": [3, 7, 14],
    "spot_min_month_ratio_full": 0.9,
    "spot_min_month_ratio_trunc": 0.75,
    "zero_qv_policy": "keep_zero_min_nan_invalid_day_no_ffill",
    "zero_rv_policy": "nan_day_no_ffill",
    "settings": 18,
    "entry_bp": 6,
    "exit_bp": 6,
    "cost_multiplier": 2,
    "delay_bars": 1,
    "funding": "signed",
    "scope": "TRAIN_ONLY_NOT_G",
}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = require_within_repository(
        Path(__file__).absolute().with_name("PREREG_G_CRYPTO_LANE_W_20261206.md")
    )
    document = path.read_text(encoding="utf-8")
    errors = lint_fixed_profile(
        document, read_contract(document), PLAN_G_CRYPTO_LANE_W, "PLAN_G_CRYPTO_LANE_W"
    )
    print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
    for error in errors:
        print(f"  {error}")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
