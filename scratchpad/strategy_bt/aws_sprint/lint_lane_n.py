"""Lint the Lane N profiles using prereg_lint's fixed-profile validator."""

from pathlib import Path
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from prereg_lint import lint_fixed_profile, read_contract
from research_paths import require_trading_data_dir, require_within_repository


APPROVED = ("DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT")
PROFILES = {
    "24": (("DIA", "EEM", "IEF", "QQQ", "SPY"), (21, 42, 63, 84), (20, 25, 30, 35)),
    "42": (APPROVED, (63, 126, 189), (20, 25, 30, 35)),
}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    failed = False
    for family, (symbols, lookbacks, thresholds) in PROFILES.items():
        path = require_within_repository(Path(__file__).absolute().with_name(
            f"PREREG_US_NEWI{family}_20261205.md"
        ))
        document = path.read_text(encoding="utf-8")
        expected = {
            "profile": f"plan_i_newi{family}", "cutoff": "2018-10-26",
            "symbols": list(symbols), "lookbacks": list(lookbacks), "thresholds": list(thresholds),
            "settings": len(lookbacks) * len(thresholds), "entry_bp": 10, "exit_bp": 10,
            "cost_multiplier": 2, "delay_bars": 1, "scope": "TRAIN_ONLY_NOT_G",
        }
        errors = lint_fixed_profile(document, read_contract(document), expected, f"NEWI-{family}")
        print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
        for error in errors:
            print(error)
        failed |= bool(errors)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
