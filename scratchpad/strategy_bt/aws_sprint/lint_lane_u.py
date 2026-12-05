"""Lint the Lane U profiles using prereg_lint's fixed-profile validator."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from prereg_lint import lint_fixed_profile, read_contract
from research_paths import require_trading_data_dir, require_within_repository


PROFILES = {
    "PREREG_U_NEWI28_20261206.md": (
        "NEWI-28",
        {
            "profile": "plan_i_u_newi28",
            "cutoff": "2018-10-26",
            "symbols": ["GLD", "IEF", "QQQ", "SPY", "TLT"],
            "velocity_windows": [20, 40, 60],
            "shock_thresholds": [0.75, 1.0, 1.25, 1.5],
            "vol_window": 252,
            "settings": 12,
            "entry_bp": 10,
            "exit_bp": 10,
            "cost_multiplier": 2,
            "delay_bars": 1,
            "scope": "TRAIN_ONLY_NOT_G",
        },
    ),
    "PREREG_U_NEWG_US03_20261206.md": (
        "NEWG-US-03",
        {
            "profile": "plan_g_u_us03",
            "cutoff": "2018-10-26",
            "start_anchor": "2006-09-01",
            "symbols": ["GLD", "IEF", "IWM", "QQQ", "SPY", "TLT"],
            "cboe_indices": ["COR1M", "COR3M", "SKEW", "VVIX"],
            "lookbacks": [63, 126, 252],
            "stress_thresholds": [0.25, 0.5, 0.75, 1.0],
            "settings": 12,
            "entry_bp": 10,
            "exit_bp": 10,
            "cost_multiplier": 2,
            "delay_bars": 1,
            "scope": "TRAIN_ONLY_NOT_G",
        },
    ),
    "PREREG_U_NEWG_US04_20261206.md": (
        "NEWG-US-04",
        {
            "profile": "plan_g_u_us04",
            "cutoff": "2018-10-26",
            "symbols": ["GLD", "IEF", "LQD", "QQQ", "SPY", "TLT"],
            "lookbacks": [20, 60, 126],
            "credit_thresholds": [0.25, 0.5, 0.75, 1.0],
            "vol_window": 63,
            "settings": 12,
            "entry_bp": 10,
            "exit_bp": 10,
            "cost_multiplier": 2,
            "delay_bars": 1,
            "scope": "TRAIN_ONLY_NOT_G",
        },
    ),
}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    failed = False
    for filename, (label, expected) in PROFILES.items():
        path = require_within_repository(Path(__file__).absolute().with_name(filename))
        document = path.read_text(encoding="utf-8")
        errors = lint_fixed_profile(document, read_contract(document), expected, label)
        print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
        for error in errors:
            print(error)
        failed |= bool(errors)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
