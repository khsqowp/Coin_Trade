import unittest

from audit_wonyotti_fill_record import _number
from audit_wonyotti_position_state import _decimal, _is_blank, _replay_position_events


class NumberParsingTests(unittest.TestCase):
    def test_nonnegative_decimal_is_parsed(self):
        self.assertEqual(_number("12.5"), 12.5)

    def test_zero_is_preserved_for_later_validation(self):
        self.assertEqual(_number("0"), 0.0)

    def test_negative_and_invalid_values_are_rejected(self):
        self.assertIsNone(_number("-1"))
        self.assertIsNone(_number(""))
        self.assertIsNone(_number("not-a-number"))

    def test_decimal_preserves_exact_fixed_point_values(self):
        self.assertEqual(str(_decimal("123.4500")), "123.4500")
        self.assertIsNone(_decimal(""))
        self.assertIsNone(_decimal("bad"))

    def test_blank_row_detection_ignores_whitespace(self):
        self.assertTrue(_is_blank({"a": "", "b": "  "}))
        self.assertFalse(_is_blank({"a": "0", "b": ""}))

    def test_flat_start_replay_matches_funding_and_settlement(self):
        events = [
            ("01", "a", "Trade", 1, _decimal("5")),
            ("02", "b", "Funding", 0, _decimal("5")),
            ("03", "c", "Trade", -1, _decimal("5")),
            ("04", "d", "Settlement", 0, _decimal("0")),
        ]
        result = _replay_position_events(events)
        self.assertEqual(result["end_position"], _decimal("0"))
        self.assertEqual(result["funding_match"], 1)
        self.assertEqual(result["funding_mismatch"], 0)
        self.assertEqual(result["settlements_zeroed"], 1)

    def test_equal_timestamp_tie_order_is_a_sensitivity_not_a_sequence(self):
        events = [
            ("same", "a", "Trade", 1, _decimal("5")),
            ("same", "b", "Trade", -1, _decimal("5")),
            ("later", "c", "Funding", 0, _decimal("0")),
        ]
        forward = _replay_position_events(events)
        reversed_ties = _replay_position_events(events, reverse_equal_time=True)
        self.assertEqual(forward["end_position"], reversed_ties["end_position"])
        self.assertEqual(forward["funding_match"], 1)
        self.assertEqual(reversed_ties["funding_match"], 1)


if __name__ == "__main__":
    unittest.main()
