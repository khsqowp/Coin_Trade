"""Static checks for Lane A preregistrations. No market data is read."""

import argparse
import json
import os
import re
from pathlib import Path

from research_paths import require_trading_data_dir, require_within_repository


POLICIES = {
    "FILL": {
        "signal": "close_t", "fill": "open_t+1", "open_use": "price_only",
        "accounting_only": True, "delay_fill": "open_t+2",
    },
    "SIG_SKIP": {
        "missing": "invalidate_all", "pending": "discard_path",
        "mandatory_exit": "discard_path", "warmup": "exclude",
    },
    "NULL_VALID": {
        "rng": "random.Random", "duplicates": "reject", "identity": "reject",
        "invalid": "reject_and_count_attempt", "shortfall": "unscored",
        "statistic": "net_total_return", "percentile": "linear_p95_strict",
    },
    "NULL_MATCH": {
        "scope": "realized_after_execution", "completed": "exact_by_asset",
        "charged_legs": "exact_by_asset", "holding_days": "exact_by_asset",
        "max_positions": "exact", "boundary": "reject_mismatch",
    },
    "WINNER": {
        "base_unscored": "no_family_winner",
        "metric_unscored": "fail_winner_gate_only",
        "null_unscored": "fail_winner_gate_only",
        "rank": "net_total_return_then_id", "order": "rank_then_gate_no_fallback",
        "edge": "reject", "neighbor_unscored": "fail_neighbor",
    },
    "SAMPLE": {
        "end_fail": "invalidate_path", "trade_sample": "completed_only",
        "wilson_sample": "same_as_break_even", "period": "daily_nav_chain",
    },
    "COUNT": {
        "draft": 0, "rejected": "all_settings", "frozen": "all_settings",
        "runtime_unscored": "all_settings", "dedup": "family_setting_id",
    },
    "INPUT": {
        "cutoff": "2018-10-26", "calendar": "XNYS 4.13.4",
        "schedule": "none_or_as_published", "failure": "invalidate_all",
        "universe_claim": "train_only_not_g",
    },
}


def read_contract(document):
    blocks = re.findall(r"(?ms)^\x60{3}prereg-json\s*\n(.*?)^\x60{3}\s*$", document)
    if len(blocks) != 1:
        raise ValueError("expected exactly one prereg-json block")
    return json.loads(blocks[0], object_pairs_hook=unique_pairs)


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key}")
        result[key] = value
    return result


def validate_contract(contract):
    errors = []
    if not isinstance(contract, dict):
        return ["SCHEMA: expected a JSON object"]
    for section, rules in POLICIES.items():
        fields = contract.get(section)
        if not isinstance(fields, dict):
            errors.append(f"{section}: missing policy object")
            continue
        for key, expected in rules.items():
            actual = fields.get(key)
            if type(actual) is not type(expected) or actual != expected:
                errors.append(f"{section}.{key}: expected {expected!r}")
    for key in ("mechanism", "overlap", "signal_formula", "calendar_evidence",
                "qa_evidence", "scoring", "null_construction", "cost_accounting"):
        if not isinstance(contract.get(key), str) or not contract[key].strip():
            errors.append(f"SPEC.{key}: required")
    errors.extend(validate_numbers(contract))
    return errors


def validate_numbers(contract):
    errors = []
    grid = contract.get("grid")
    if not isinstance(grid, list) or not grid or any(
        not isinstance(item, str) or not item.strip() for item in grid
    ):
        errors.append("COUNT.grid: expected nonempty setting IDs")
    elif len(set(grid)) != len(grid) or type(contract.get("settings")) is not int or contract["settings"] != len(grid):
        errors.append("COUNT.settings: must equal number of distinct grid IDs")
    for key, minimum in (("random_valid", 200), ("circular_valid", 1000)):
        count = contract.get(key)
        cap = contract.get(key.replace("_valid", "_cap"))
        if type(count) is not int or type(cap) is not int or not minimum <= count <= cap:
            errors.append(f"NULL_VALID.{key}: required {minimum} <= valid <= cap")
    if type(contract.get("seed")) is not int:
        errors.append("NULL_VALID.seed: integer required")
    if contract.get("entry_bp") != 10 or contract.get("exit_bp") != 10:
        errors.append("SAMPLE.cost: expected 10 bp per side")
    exposure = contract.get("min_exposure")
    if type(exposure) not in (int, float) or not 0.8 <= exposure <= 1:
        errors.append("SAMPLE.min_exposure: expected 0.8 through 1.0")
    return errors


def prose_checks(document, legacy):
    errors = []
    for number, line in enumerate(document.splitlines(), 1):
        if re.search(r"(?:시가/전일|시가 조건이 실패).*(?:유지|다음날|실패)", line):
            errors.append(f"FILL.open_use:{number}: same-open conditional execution")
        if re.search(r"조정 시가\s*=.*조정 종가\s*/\s*원시 종가", line):
            errors.append(f"FILL.accounting_only:{number}: same-day closing factor requires timing evidence")
    if not legacy:
        return errors

    def missing(code, pattern, description):
        if not re.search(pattern, document):
            errors.append(f"{code}: {description}")

    missing("NULL_VALID.seed", r"(?:시드|random\.Random\(\d+)", "RNG seed unspecified")
    missing("NULL_VALID.duplicates", r"이미 채택|중복.{0,12}(?:거부|제외)", "duplicate null paths unspecified")
    missing("NULL_MATCH.boundary", r"(?:순환이동|절단점)[^\n]*(?:거래 수|완료 건수)[^\n]*(?:불일치|정확히)", "circular cut has no realized count/cost check")
    missing("WINNER.metric_unscored", r"(?:기본 경로|기본 수익)[^\n]*미판정[^\n]*(?:개별 지표|귀무)[^\n]*미판정", "base, metric and null validity need distinct winner rules")
    missing("SIG_SKIP.pending", r"SIG_SKIP", "missing-signal order priority unspecified")
    missing("COUNT.rejected", r"반려[^\n]*(?:설정\s*\d+건|\+\d+)[^\n]*분모", "rejected setting charge unspecified")
    return errors


def cross_checks(document, contract):
    errors = []
    skip = contract.get("SIG_SKIP")
    if isinstance(skip, dict) and skip.get("missing") == "invalidate_all":
        if re.search(r"SIG_SKIP[^\n]*(?:해당 셀만|나머지 셀 유지)", document):
            errors.append("SIG_SKIP.scope: prose and contract disagree")
    declaration = contract.get("integer_score_grid")
    if declaration is None:
        return errors
    if not isinstance(declaration, list):
        return errors + ["COUNT.integer_score_grid: expected [id, scale, divisor, threshold] rows"]
    keys = set()
    ids = []
    for row in declaration:
        if (not isinstance(row, list) or len(row) != 4
                or not isinstance(row[0], str)
                or any(type(value) is not int for value in row[1:])
                or min(row[1:3]) <= 0):
            return errors + ["COUNT.integer_score_grid: invalid integer score row"]
        setting, scale, divisor, threshold = row
        effective = (scale, divisor, threshold * divisor // scale + 1)
        if effective in keys:
            errors.append(f"COUNT.integer_score_grid: duplicate effective rule for {setting}")
        keys.add(effective)
        ids.append(setting)
    if ids != contract.get("grid"):
        errors.append("COUNT.integer_score_grid: rows must match grid IDs in order")
    return errors


PLAN_F_STAGE1 = {
    "profile": "plan_f_stage1", "cutoff_ms": 1699286400000,
    "symbols": ["BTCUSDT", "ETHUSDT"], "donchian": [63, 70, 77],
    "sma": [180, 200, 220], "btc_sma": 200,
    "dual_k": [0.45, 0.5, 0.55], "dual_window": [3, 4, 5],
    "settings": 18, "entry_bp": 6, "exit_bp": 6, "cost_multiplier": 2,
    "delay_bars": 1, "funding": "signed", "scope": "TRAIN_ONLY_NOT_G",
}


PLAN_I_NEWI35 = {
    "profile": "plan_i_newi35", "cutoff": "2018-10-26",
    "symbols": ["DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT"],
    "bands": [0.05, 0.1, 0.15], "intervals": [10, 13, 17, 20],
    "settings": 12, "entry_bp": 6, "exit_bp": 6, "cost_multiplier": 2,
    "delay_bars": 1, "scope": "TRAIN_ONLY_NOT_G",
}


PLAN_I_CRYPTO_STAGE1 = {
    "profile": "plan_i_crypto_stage1", "cutoff_ms": 1699286400000,
    "last_open_ms": 1699228800000,
    "newi04_symbols": [
        "AAVEUSDT", "ADAUSDT", "ATOMUSDT", "AVAXUSDT", "BCHUSDT",
        "BNBUSDT", "BTCUSDT", "CRVUSDT", "DOGEUSDT", "DOTUSDT",
        "ETCUSDT", "ETHUSDT", "LINKUSDT", "RUNEUSDT", "UNIUSDT",
    ],
    "newi04_start_month": "2020-11", "newi04_lookbacks": [14, 28, 56],
    "newi04_bands": [[2, 4], [3, 5], [4, 6]], "newi04_beta_window": 60,
    "newi04_rebal_days": 7,
    "newi38_symbols": [
        "ADAUSDT", "BNBUSDT", "BTCUSDT", "ETCUSDT",
        "ETHUSDT", "LTCUSDT", "TRXUSDT", "XRPUSDT",
    ],
    "newi38_start_month": "2018-07", "newi38_bar_days": [3, 5, 7],
    "newi38_atr_mults": [2.0, 3.0, 4.0], "newi38_channel_bars": 10,
    "newi38_atr_bars": 14, "settings": 18, "entry_bp": 6, "exit_bp": 6,
    "cost_multiplier": 2, "delay_bars": 1, "funding_newi04": "signed",
    "funding_newi38": "none", "scope": "TRAIN_ONLY_NOT_G",
}


PLAN_I_CRYPTO_LANE_P = {
    "profile": "plan_i_crypto_lane_p", "cutoff_ms": 1699286400000,
    "last_open_ms": 1699228800000,
    "um_symbols": [
        "AAVEUSDT", "ADAUSDT", "ATOMUSDT", "AVAXUSDT", "BCHUSDT",
        "BNBUSDT", "BTCUSDT", "CRVUSDT", "DOGEUSDT", "DOTUSDT",
        "ETCUSDT", "ETHUSDT", "LINKUSDT", "RUNEUSDT", "UNIUSDT",
    ],
    "newi37_start_month": "2020-11", "newi37_breakout_days": [15, 25, 40],
    "newi37_exit_days": [5, 10, 14], "newi37_beta_window": 60,
    "newi37_atr_window": 20, "newi37_k_max": 6, "newi37_max_daily_entries": 2,
    "newi03_start_month": "2021-12", "newi03_oi_drop_thresh": [0.03, 0.04, 0.05],
    "newi03_disloc_thresh": [0.001, 0.002, 0.003], "newi03_bar_hours": 4,
    "newi03_hold_bars": 6, "newi03_atr_bars": 14, "newi03_stop_atr_mult": 2.0,
    "newi03_max_concurrent": 4, "newi03_max_bar_entries": 2,
    "settings": 18, "entry_bp": 6, "exit_bp": 6, "cost_multiplier": 2,
    "delay_bars": 1, "funding": "signed", "scope": "TRAIN_ONLY_NOT_G",
}


def lint_fixed_profile(document, contract, expected_map, label):
    errors = [
        f"{label}.{key}: expected {expected!r}"
        for key, expected in expected_map.items()
        if json.dumps(contract.get(key)) != json.dumps(expected)
    ]
    if contract.keys() - expected_map.keys():
        errors.append(f"{label}: unrecognized contract fields")
    return errors + prose_checks(document, legacy=False)


def lint_plan_f(document, contract):
    return lint_fixed_profile(document, contract, PLAN_F_STAGE1, "PLAN_F")


def lint_plan_i_crypto(document, contract):
    return lint_fixed_profile(document, contract, PLAN_I_CRYPTO_STAGE1, "PLAN_I_CRYPTO")


def lint_plan_i_crypto_lane_p(document, contract):
    return lint_fixed_profile(document, contract, PLAN_I_CRYPTO_LANE_P, "PLAN_I_CRYPTO_LANE_P")


def lint(document):
    try:
        contract = read_contract(document)
    except ValueError as exc:
        return [f"SCHEMA: {exc}", *prose_checks(document, legacy=True)]
    if isinstance(contract, dict) and contract.get("profile") == "plan_f_stage1":
        return lint_plan_f(document, contract)
    if isinstance(contract, dict) and contract.get("profile") == "plan_i_crypto_stage1":
        return lint_plan_i_crypto(document, contract)
    if isinstance(contract, dict) and contract.get("profile") == "plan_i_crypto_lane_p":
        return lint_plan_i_crypto_lane_p(document, contract)
    if isinstance(contract, dict) and contract.get("profile") in ("plan_i_newi35", "plan_i_newi35_r2"):
        expected = PLAN_I_NEWI35
        if contract["profile"] == "plan_i_newi35_r2":
            expected = dict(expected, profile="plan_i_newi35_r2", entry_bp=10, exit_bp=10)
        if json.dumps(contract, sort_keys=True) != json.dumps(expected, sort_keys=True):
            return ["PLAN_I_NEWI35: contract mismatch"]
        return prose_checks(document, legacy=False)
    errors = validate_contract(contract) + prose_checks(document, legacy=False)
    if isinstance(contract, dict):
        errors.extend(cross_checks(document, contract))
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("drafts", nargs="+", type=Path)
    args = parser.parse_args()
    failed = False
    try:
        require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        for draft in args.drafts:
            path = require_within_repository(draft.absolute())
            if path.name in (
                "PREREG_F_STAGE1_20261205.md",
                "PREREG_I_CRYPTO_STAGE1_20261205.md",
                "PREREG_I_CRYPTO_LANE_P_20261205.md",
            ):
                document = path.read_text(encoding="utf-8")
                try:
                    contract = read_contract(document)
                except ValueError as exc:
                    errors = [f"SCHEMA: {exc}"]
                else:
                    if not isinstance(contract, dict):
                        errors = ["SCHEMA: expected an object"]
                    elif path.name == "PREREG_F_STAGE1_20261205.md":
                        errors = lint_plan_f(document, contract)
                    elif path.name == "PREREG_I_CRYPTO_STAGE1_20261205.md":
                        errors = lint_plan_i_crypto(document, contract)
                    else:
                        errors = lint_plan_i_crypto_lane_p(document, contract)
            elif re.fullmatch(r"PREREG_US_[A-Z0-9_]+\.md", path.name):
                errors = lint(path.read_text(encoding="utf-8"))
            else:
                raise ValueError("expected a supported preregistration Markdown file")
            print(f"{path.name}: {'FAIL' if errors else 'PASS'}")
            for error in errors:
                print(f"  {error}")
            failed |= bool(errors)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
