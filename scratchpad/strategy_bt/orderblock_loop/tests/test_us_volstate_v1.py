from random import Random

import pytest

import us_fast_train as fast
import us_volstate_v1 as vol
from test_us_fast_train_v3 import panel
from us_fast_v3_prices import RawBar, total_return_prices


def test_first_percentile_ties_and_future_change():
    days, raw, series = panel(fast.VOL, size=270)
    actual = list(vol.percentiles(days, series["SPY"], 10))
    assert actual[:261] == [None] * 261
    assert actual[261:] == [1.] * 9
    raw["SPY"][days[265]] = RawBar(100, 101)
    changed = total_return_prices(days, raw["SPY"], end_ms=fast.TRAIN_END_MS)
    assert list(vol.percentiles(days, changed, 10))[:265] == actual[:265]
    assert list(vol.desired([.6, .7, None, .7001, .65, .6], .7)) == [
        True, True, None, False, False, True,
    ]


def test_circular_raw_p_does_not_move_warmup_or_terminal():
    stream = [None] * 3 + list(range(40)) + [999]
    assert vol.shift(Random(0), [stream]) == [stream[:3] + stream[23:-1] + stream[3:23] + [999]]
    stream[30] = None
    assert vol.shift(Random(0), [stream]) is None


@pytest.mark.parametrize("entry_delay, exit_delay, expected", [
    (0, 0, (2, 4)), (1, 0, (3, 4)), (1, 1, (3, 5)),
])
def test_independent_stress_clocks(entry_delay, exit_delay, expected):
    days, raw, series = panel(fast.VOL, size=8)
    streams = [[.9, .5, .65, .8, .8, .8, .8, .8]] + [[.9] * 8] * 8
    run = fast._simulate(fast.VOL, days, raw, series, streams, (20, .7),
                         delay=entry_delay, exit_delay=exit_delay)
    assert [(t.entry, t.exit) for t in run[0]] == [expected]


def test_failed_exit_suspends_on_skip_and_cancels_on_low_p():
    days, raw, _ = panel(fast.VOL, size=8)
    raw["SPY"][days[3]] = RawBar(150, 100)
    series = {s: total_return_prices(days, bars, end_ms=fast.TRAIN_END_MS,
                                     split_basis="already_adjusted") for s, bars in raw.items()}
    active = [.5, .65, .8, None, .5, .65, None, None]
    run = fast._simulate(fast.VOL, days, raw, series, [active] + [[.9] * 8] * 8, (20, .7))
    assert [(t.entry, t.exit) for t in run[0]] == [(1, 7)]
    assert vol.exit_dates(active, [True, True, True, False, True, True, True, True], .7)[1] == 7


def test_fixed_period_is_reporting_only_and_exact_duration():
    values = [None] + [.65] * 49
    valid = [True] * 50
    valid[10] = False
    plans = vol.place_slot(Random(2), values, valid, [49] * 50, durations=[6, 3])
    assert sorted(e - b for b, e in plans.items()) == [3, 6]
    assert all(valid[b] and valid[e] for b, e in plans.items())


def test_frozen_documents_and_full_grid():
    assert len(fast._documents(fast.VOL)) == 2
    days, raw, _ = panel(fast.VOL, size=315)
    result = fast.run_family(fast.VOL, days, raw, end_ms=fast.TRAIN_END_MS)
    assert result["discard"] == "X1"
    assert len(fast.encode_ledger(result, "synthetic").splitlines()) == 12
    assert [row["setting"] for row in result["rows"] if not row["edge"]] == [(20, .7), (40, .7)]


def test_full_null_targets_with_exact_concurrency_and_no_extra_entries():
    days, raw, series = panel(fast.VOL, size=55)
    stream = [.8] * 55
    stream[1:4] = [.5, .65, .65]
    streams = [stream] + [[.8] * 55 for _ in range(8)]
    setting = (20, .7)
    observed = fast._simulate(fast.VOL, days, raw, series, streams, setting)
    results = fast._vol_nulls(fast.VOL, days, raw, series, streams, setting, observed)
    assert [results[key]["valid"] for key in ("random", "circular", "fixed_period")] == [200, 1000, 200]
    assert results["random"]["p95"] == pytest.approx(-.002 / 9)


def test_post_gap_rewarm_counts_new_segment_seed():
    days, raw, _ = panel(fast.VOL, size=575)
    del raw["SPY"][days[275]]
    series = total_return_prices(days, raw["SPY"], end_ms=fast.TRAIN_END_MS)
    actual = list(vol.percentiles(days, series, 10))
    assert actual[275:537] == [None] * 262
    assert actual[537] == 1.


class EarliestDraw:
    def randrange(self, start, stop):
        assert start < stop
        return start


@pytest.mark.parametrize("duration", [None, 2])
def test_null_open_does_not_require_same_day_close(duration):
    values = [None, None, .5, None, .65, .65]
    valid = [True] * 6
    kwargs = {"count": 1} if duration is None else {"durations": [duration]}
    assert vol.place_slot(EarliestDraw(), values, valid, [5] * 6, **kwargs) == {3: 5}
    values[3] = .65
    assert vol.place_slot(EarliestDraw(), values, valid, [5] * 6, **kwargs) == {3: 5}


def test_random_open_defers_through_invalid_open_and_previous_skip_without_entering_on_l():
    values = [None, .5, None, .65, .65, .65]
    valid = [True, True, False, True, True, True]
    assert vol.place_slot(EarliestDraw(), values, valid, [5] * 6, count=1) == {4: 5}
    assert vol.place_slot(EarliestDraw(), values, valid, [5] * 6, durations=[1]) is None
    valid[4] = False
    assert vol.place_slot(EarliestDraw(), values, valid, [5] * 6, count=1) is None


def test_primary_null_rejects_same_entry_counts_with_lower_maximum_overlap(monkeypatch):
    days, raw, series = panel(fast.VOL, size=8)
    streams = [[.65] * 8 for _ in range(9)]
    setting = (20, .7)
    original = [{1: 4}, {1: 4}] + [{} for _ in range(7)]
    observed = fast._simulate(fast.VOL, days, raw, series, streams, setting, plans=original)
    assert fast._concurrency(observed[0]) == 2
    placements = iter([{1: 3}, {4: 6}] + [{} for _ in range(7)])

    from itertools import cycle
    repeated = cycle(placements)
    monkeypatch.setattr(vol, "place_slot", lambda *args, **kwargs: next(repeated))
    monkeypatch.setattr(vol, "shift", lambda *args: None)
    result = fast._vol_nulls(fast.VOL, days, raw, series, streams, setting, observed)
    assert result["random"] == {"valid": 0, "attempts": 400, "invalid": 400, "p95": None}
