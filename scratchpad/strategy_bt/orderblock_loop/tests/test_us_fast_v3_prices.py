from datetime import date

import pytest

from kr_slot_train import TRAIN_END_MS
from us_fast_v3_prices import RawBar, null_distribution, plateau, total_return_prices


def test_forward_split_dividend_and_future_independence():
    days = [date(2018, 10, day) for day in (22, 23, 24, 25)]
    bars = {days[0]: RawBar(100, 100), days[1]: RawBar(50, 55, stock_splits=2),
            days[2]: RawBar(54, 55, dividends=1), days[3]: RawBar(56, 57)}
    marks = total_return_prices(days, bars, end_ms=TRAIN_END_MS, split_basis='raw')
    assert marks[days[1]].total_open == pytest.approx(1)
    assert marks[days[1]].total_close == pytest.approx(1.1)
    assert marks[days[2]].overnight == pytest.approx(1)
    bars[days[3]] = RawBar(500, 500)
    revised = total_return_prices(days, bars, end_ms=TRAIN_END_MS, split_basis='raw')
    assert revised[days[2]] == marks[days[2]]


def test_gaps_and_conflicts_are_flagged_not_bridged():
    days = [date(2018, 10, day) for day in (22, 23, 24, 25, 26)]
    bars = {days[0]: RawBar(100, 100), days[1]: RawBar(50, 55, 1, 2),
            days[3]: RawBar(54, 55), days[4]: RawBar(56, 57, capital_gains=1)}
    marks = total_return_prices(days, bars, end_ms=TRAIN_END_MS)
    assert [marks[d].status for d in days] == [
        "SEED", "CA_CONFLICT", "SIG_SKIP", "SIG_SKIP", "CA_UNHANDLED"]
    assert marks[days[3]].overnight is None
    assert marks[days[3]].segment != marks[days[0]].segment
    with pytest.raises(ValueError, match="TRAIN"):
        total_return_prices([date(2018, 10, 29)], {}, end_ms=TRAIN_END_MS)


def test_null_callbacks_use_exact_counts_and_plateau_excludes_diagonal():
    calls = []
    result = null_distribution(lambda rng: 1, lambda rng: 2,
                               lambda value: calls.append(value) or value)
    assert result == {"random_entry": 1, "circular_shift": 2}
    assert (calls.count(1), calls.count(2)) == (200, 1000)
    grid = [(1, 1), (2, 1), (2, 2), (3, 1)]
    assert plateau((2, 1), grid, {(1, 1): .6, (2, 1): 1, (2, 2): .4, (3, 1): .3},
                   numeric_axes=(0,)) == .5


def test_split_already_scaled_or_unverified_is_never_multiplied_again():
    days = [date(2018, 10, 22), date(2018, 10, 23)]
    bars = {days[0]: RawBar(100, 100), days[1]: RawBar(101, 102, stock_splits=3)}
    default = total_return_prices(days, bars, end_ms=TRAIN_END_MS)
    assert default[days[1]].status == "SPLIT_BASIS_UNVERIFIED"
    verified = total_return_prices(days, bars, end_ms=TRAIN_END_MS, split_basis="already_adjusted")
    assert verified[days[1]].overnight == pytest.approx(1.01)
