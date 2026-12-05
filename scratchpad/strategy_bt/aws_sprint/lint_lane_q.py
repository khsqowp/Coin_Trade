"""Lint the Lane Q profiles using prereg_lint's fixed-profile validator."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from prereg_lint import lint_fixed_profile, read_contract
from research_paths import require_trading_data_dir, require_within_repository


PROFILES = {
    "23": {
        "profile": "plan_i_newi23",
        "cutoff": "2018-10-26",
        "symbols": ["GLD", "IEF", "QQQ", "SPY", "TLT"],
        "front_thresholds": [0.95, 1.0, 1.05, 1.1],
        "back_thresholds": [0.92, 0.96, 1.0, 1.04],
        "settings": 16,
        "entry_bp": 10,
        "exit_bp": 10,
        "cost_multiplier": 2,
        "delay_bars": 1,
        "scope": "TRAIN_ONLY_NOT_G",
    },
    "43": {
        "profile": "plan_i_newi43",
        "cutoff": "2018-10-26",
        "symbols": ["GLD", "QQQ", "SPY", "TLT"],
        "lookbacks": [63, 126, 252],
        "steepness": [0.5, 1.0, 1.5, 2.0],
        "settings": 12,
        "entry_bp": 10,
        "exit_bp": 10,
        "cost_multiplier": 2,
        "delay_bars": 1,
        "scope": "TRAIN_ONLY_NOT_G",
    },
}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    failed = False
    for family, expected in PROFILES.items():
        path = require_within_repository(
            Path(__file__).absolute().with_name(f"PREREG_US_NEWI{family}_20261205.md")
        )
        document = path.read_text(encoding="utf-8")
        errors = lint_fixed_profile(document, read_contract(document), expected, f"NEWI-{family}")
        print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
        for error in errors:
            print(error)
        failed |= bool(errors)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
