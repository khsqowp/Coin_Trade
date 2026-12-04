import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prereg_lint import lint, read_contract


def contract_document(contract):
    fence = chr(96) * 3
    return f"{fence}prereg-json\n{json.dumps(contract)}\n{fence}\n"


class PreregLintTest(unittest.TestCase):
    def setUp(self):
        template = (ROOT / "PREREG_TEMPLATE_US_20261204.md").read_text()
        self.contract = read_contract(template)
        for key, value in self.contract.items():
            if value == "":
                self.contract[key] = "synthetic evidence"
        self.contract.update(settings=1, grid=["01"])

    def test_complete(self):
        self.assertEqual(lint(contract_document(self.contract)), [])

    def test_required_and_contradictory_policies(self):
        cases = (
            ("FILL", "fill", "open_t"),
            ("FILL", "delay_fill", "open_t+1"),
            ("SIG_SKIP", "pending", "fill_as_normal"),
            ("NULL_VALID", "duplicates", "accept"),
            ("NULL_VALID", "invalid", "drop_without_count"),
            ("NULL_MATCH", "completed", "ignore"),
            ("NULL_MATCH", "charged_legs", "allow_one_more"),
            ("WINNER", "null_unscored", "no_family_winner"),
            ("COUNT", "rejected", "one_family"),
            ("SAMPLE", "wilson_sample", "all_rows"),
            ("INPUT", "cutoff", "2026-05-31"),
        )
        for section, key, alternative in cases:
            for remove in (False, True):
                with self.subTest(section=section, key=key, remove=remove):
                    candidate = copy.deepcopy(self.contract)
                    if remove:
                        del candidate[section][key]
                    else:
                        candidate[section][key] = alternative
                    self.assertTrue(any(error.startswith(f"{section}.{key}:")
                                        for error in lint(contract_document(candidate))))

    def test_counts_and_caps(self):
        self.contract.update(grid=["01", "01"], settings=2, circular_cap=999)
        errors = lint(contract_document(self.contract))
        self.assertTrue(any(e.startswith("COUNT.settings:") for e in errors))
        self.assertTrue(any(e.startswith("NULL_VALID.circular_valid:") for e in errors))

    def test_integer_threshold_aliases_and_skip_conflict(self):
        self.contract.update(
            settings=2, grid=["02", "03"],
            integer_score_grid=[["02", 100, 25, 4], ["03", 100, 25, 6]],
        )
        document = contract_document(self.contract) + "SIG_SKIP은 해당 셀만 미판정\n"
        diagnostics = lint(document)
        self.assertTrue(any(e.startswith("COUNT.integer_score_grid:") for e in diagnostics))
        self.assertTrue(any(e.startswith("SIG_SKIP.scope:") for e in diagnostics))

    def test_duplicate_json_field(self):
        document = contract_document(self.contract).replace(
            '"settings": 1', '"settings": 1, "settings": 2'
        )
        self.assertIn("SCHEMA: duplicate key settings", lint(document))

    def test_old_drafts_specific_diagnostics(self):
        expected = {
            "HEDGECONVEX": ["FILL.open_use", "FILL.accounting_only",
                           "NULL_VALID.seed", "NULL_VALID.duplicates",
                           "WINNER.metric_unscored", "COUNT.rejected"],
            "GOLDVOLUME": ["NULL_MATCH.boundary", "WINNER.metric_unscored"],
        }
        for family, codes in expected.items():
            document = (ROOT / f"PREREG_US_{family}_V1_20261204.md").read_text()
            errors = lint(document)
            with self.subTest(family=family):
                for code in codes:
                    self.assertTrue(any(e.startswith(code + ":") for e in errors), code)


if __name__ == "__main__":
    unittest.main()
