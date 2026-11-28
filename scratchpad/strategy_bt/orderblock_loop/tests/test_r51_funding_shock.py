import unittest

from r51_funding_shock import (
    funding_change_direction,
    funding_history_window,
    funding_shock_direction,
)


class FundingShockSignalTests(unittest.TestCase):
    def test_large_positive_funding_change_fades_to_short(self):
        rates = [index * 0.0001 for index in range(32)]
        rates[-1] = rates[-2] + 0.01
        self.assertEqual(funding_shock_direction(rates), -1)

    def test_large_negative_funding_change_fades_to_long(self):
        rates = [index * 0.0001 for index in range(32)]
        rates[-1] = rates[-2] - 0.01
        self.assertEqual(funding_shock_direction(rates), 1)

    def test_insufficient_history_has_no_signal(self):
        self.assertEqual(funding_shock_direction([0.0] * 31), 0)

    def test_zero_mad_has_no_signal(self):
        self.assertEqual(funding_shock_direction([0.0] * 32), 0)

    def test_nonfinite_input_has_no_signal(self):
        rates = [index * 0.0001 for index in range(31)] + [float("nan")]
        self.assertEqual(funding_shock_direction(rates), 0)

    def test_future_rates_cannot_change_prefix_signal(self):
        rates = [index * 0.0001 for index in range(32)]
        rates[-1] = rates[-2] + 0.01
        extended_rates = rates + [0.5, -0.5]
        prefix_signal = funding_shock_direction(extended_rates, event_index=31)
        extended_signal = funding_shock_direction(extended_rates[:32], event_index=31)
        self.assertEqual(prefix_signal, -1)
        self.assertEqual(extended_signal, -1)

    def test_threshold_is_frozen(self):
        rates = [index * 0.0001 for index in range(32)]
        rates[-1] = rates[-2] + 0.01
        self.assertEqual(funding_shock_direction(rates, threshold=2.0), 0)

    def test_invalid_event_resets_history_without_bridging(self):
        rates = [index * 0.0001 for index in range(70)]
        timestamps = list(range(70))
        rates[40] = float("nan")
        self.assertEqual(funding_history_window(rates, timestamps, 69), rates[41:70])
        self.assertEqual(funding_shock_direction(funding_history_window(rates, timestamps, 69)), 0)

    def test_none_rate_resets_history_without_raising(self):
        rates = [index * 0.0001 for index in range(70)]
        timestamps = list(range(70))
        rates[40] = None
        self.assertEqual(funding_history_window(rates, timestamps, 69), rates[41:70])

    def test_duplicate_or_reversed_timestamp_resets_history(self):
        rates = [index * 0.0001 for index in range(70)]
        timestamps = list(range(70))
        timestamps[40] = timestamps[39]
        self.assertEqual(funding_history_window(rates, timestamps, 69), rates[41:70])

    def test_both_rows_with_duplicate_timestamp_are_invalid(self):
        rates = [index * 0.0001 for index in range(70)]
        timestamps = list(range(70))
        timestamps[41] = timestamps[40]
        self.assertEqual(
            funding_history_window(rates, timestamps, 40, known_through_index=41), []
        )
        self.assertEqual(
            funding_history_window(rates, timestamps, 41, known_through_index=41), []
        )

    def test_fractional_timestamp_resets_history(self):
        rates = [index * 0.0001 for index in range(70)]
        timestamps = list(range(70))
        timestamps[40] = 39.5
        self.assertEqual(funding_history_window(rates, timestamps, 69), rates[41:70])

    def test_direction_following_control_uses_same_shock_sign(self):
        rates = [index * 0.0001 for index in range(32)]
        rates[-1] = rates[-2] + 0.01
        self.assertEqual(funding_change_direction(rates, 31), 1)
        self.assertEqual(funding_shock_direction(rates), -1)


if __name__ == "__main__":
    unittest.main()
