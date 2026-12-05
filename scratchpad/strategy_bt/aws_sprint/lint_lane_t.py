"""Lint the Lane T preregistration using prereg_lint's fixed-profile validator."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from prereg_lint import lint_fixed_profile, read_contract
from research_paths import require_trading_data_dir, require_within_repository


PLAN_I_US_LANE_T = {
    "profile": "plan_i_us_lane_t",
    "cutoff": "2018-10-26",
    "start": "2004-11-18",
    "symbols": ["DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT"],
    "newi36_buckets": {
        "growth": ["SPY", "QQQ"],
        "deflation": ["TLT"],
        "inflation": ["GLD"],
        "stability": ["IEF", "LQD"],
    },
    "newi36_trend_lookbacks": [63, 126, 252],
    "newi36_bucket_caps": [0.35, 0.4, 0.45, 0.5],
    "newi36_vol_window": 63,
    "newi36_rebal_step": 10,
    "newi09_vol_windows": [10, 20, 40, 60],
    "newi09_taus": [1.0, 2.0, 4.0, 8.0],
    "newi09_pct_window": 252,
    "newi09_rebal_step": 10,
    "newi12_lookbacks": [20, 30, 45, 60],
    "newi12_rebal_steps": [10, 15, 21, 30],
    "newi12_top_k": 3,
    "settings": 44,
    "entry_bp": 10,
    "exit_bp": 10,
    "cost_multiplier": 2,
    "delay_bars": 1,
    "bear_years": [2008, 2018],
    "scope": "TRAIN_ONLY_NOT_G",
}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    path = require_within_repository(
        Path(__file__).absolute().with_name("PREREG_US_LANE_T_20261206.md")
    )
    document = path.read_text(encoding="utf-8")
    errors = lint_fixed_profile(
        document, read_contract(document), PLAN_I_US_LANE_T, "PLAN_I_US_LANE_T"
    )
    print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
    for error in errors:
        print(f"  {error}")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
