"""Lint the Lane P R2 preregistration using prereg_lint's fixed-profile validator."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from prereg_lint import lint_fixed_profile, read_contract
from research_paths import require_trading_data_dir, require_within_repository


PLAN_I_CRYPTO_LANE_P_R2 = {
    "profile": "plan_i_crypto_lane_p_r2",
    "supersedes_prereg_sha256": "42a35c220d578893cad346a22b9d9f6e3cb47102d579c4160111f401dfe5018c",
    "cutoff_ms": 1699286400000,
    "last_open_ms": 1699228800000,
    "um_symbols": [
        "AAVEUSDT", "ADAUSDT", "ATOMUSDT", "AVAXUSDT", "BCHUSDT",
        "BNBUSDT", "BTCUSDT", "CRVUSDT", "DOGEUSDT", "DOTUSDT",
        "ETCUSDT", "ETHUSDT", "LINKUSDT", "RUNEUSDT", "UNIUSDT",
    ],
    "newi37_start_month": "2020-11",
    "newi37_breakout_days": [15, 25, 40],
    "newi37_exit_days": [5, 10, 14],
    "newi37_beta_window": 60,
    "newi37_atr_window": 20,
    "newi37_k_max": 6,
    "newi37_max_daily_entries": 2,
    "newi03_start_month": "2021-12",
    "newi03_oi_drop_thresh": [0.03, 0.04, 0.05],
    "newi03_disloc_thresh": [0.001, 0.002, 0.003],
    "newi03_bar_hours": 4,
    "newi03_hold_bars": 6,
    "newi03_atr_bars": 14,
    "newi03_stop_atr_mult": 2.0,
    "newi03_max_concurrent": 4,
    "newi03_max_bar_entries": 2,
    "oi_nonpositive_policy": "treat_as_missing_no_ffill",
    "settings": 18,
    "additional_denominator": 0,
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
        Path(__file__).absolute().with_name("PREREG_I_CRYPTO_LANE_P_R2_20261206.md")
    )
    document = path.read_text(encoding="utf-8")
    errors = lint_fixed_profile(
        document, read_contract(document), PLAN_I_CRYPTO_LANE_P_R2, "PLAN_I_CRYPTO_LANE_P_R2"
    )
    print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
    for error in errors:
        print(f"  {error}")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
