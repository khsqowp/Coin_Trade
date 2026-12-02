import csv
from datetime import date, timedelta
import io

import pytest

import us_fast_train as fast
from us_fast_v3_prices import RawBar, total_return_prices


def panel(family, size=58, final_bad=False):
    end = date(2018, 10, 26)
    days = tuple(end - timedelta(days=size-1-i) for i in range(size))
    raw = {ticker: {day: RawBar(100, 100, 0, 0) for day in days}
           for ticker in fast.required_symbols(family)}
    if final_bad:
        raw["SPY"][days[-1]] = RawBar(150, 150, 0, 0)
    series = {ticker: total_return_prices(days, daily, end_ms=fast.TRAIN_END_MS,
                                           split_basis="already_adjusted")
              for ticker, daily in raw.items()}
    return days, raw, series


@pytest.mark.parametrize("final_bad", [False, True])
def test_next_open_and_terminal_accounting(final_bad):
    days, raw, series = panel(fast.ONID, final_bad=final_bad)
    signal = [[True] * len(days) for _ in range(3)]
    result = fast._simulate(fast.ONID, days, raw, series, signal, (10, 1))
    assert [(t.symbol, t.entry, t.exit, t.status) for t in result[0]] == [
        ("SPY", 1, len(days)-1, "END_FAIL" if final_bad else "FILLED"),
        ("QQQ", 1, len(days)-1, "FILLED"),
        ("IWM", 1, len(days)-1, "FILLED"),
    ]
    assert fast._totals(result) == pytest.approx(-.002)


def test_nulls_recompute_fills_and_stop_at_valid_target():
    days, raw, series = panel(fast.ONID)
    streams = [[i % 4 == 0 for i in range(len(days))], [False] * len(days), [False] * len(days)]
    setting = (10, 1)
    # Use one observed fill to make the matched random constraint feasible.
    observed_streams = [[i == 0 for i in range(len(days))], *streams[1:]]
    observed = fast._simulate(fast.ONID, days, raw, series, observed_streams, setting)
    nulls = fast._nulls(fast.ONID, days, raw, series, streams, setting, observed)
    assert nulls["random"]["valid"] == 200
    assert nulls["circular"]["valid"] == 1000
    assert nulls["random"]["p95"] == pytest.approx(-.002 / 3)


def test_pair_cluster_uses_transitive_overlap_but_excludes_touching_intervals():
    rows = [fast.Trade(i, "SPY", a, b, pnl, "FILLED")
            for i, (a, b, pnl) in enumerate([(1, 4, .03), (3, 6, .03), (5, 8, -.02), (8, 9, -.02)])]
    assert fast._cluster(rows, 6)["count"] == 2


@pytest.mark.parametrize("family", [fast.PAIR, fast.ONID])
def test_twelve_ledger_rows_and_frozen_documents(family):
    assert len(fast._documents(family)) == 2
    result = {"family": family, "discard": "X1",
              "rows": [{"setting": setting} for setting in fast.GRIDS[family]]}
    rows = list(csv.reader(io.StringIO(fast.encode_ledger(result, "synthetic").decode())))
    assert len(rows) == 12
    assert all(len(row) == 11 and row[10] == "TRAIN_ONLY" for row in rows)


def test_unapproved_call_fails_before_loading_inputs(monkeypatch):
    def never(*args, **kwargs):
        pytest.fail("unapproved call reached input")
    monkeypatch.setattr(fast, "load_inputs", never)
    with pytest.raises(ValueError, match="review approval"):
        fast.execute_approved(fast.ONID, code_sha="", static_approved=True,
                              code_approved=False, qa_symbols=[])


@pytest.mark.parametrize("family", [fast.PAIR, fast.ONID])
def test_full_grid_flat_synthetic_is_discarded(family):
    days, raw, _ = panel(family)
    result = fast.run_family(family, days, raw, end_ms=fast.TRAIN_END_MS)
    assert result["discard"] == "X1"
    assert result["freeze_candidate"] is None
    assert len(result["rows"]) == 12
    assert all(row["trades"] == 0 for row in result["rows"])


@pytest.mark.parametrize("next_signal", [None, True])
def test_onid_skips_pending_entry_but_retries_confirmed_exit(next_signal):
    days, raw, _ = panel(fast.ONID, size=9)
    for i in (1, 5):
        raw["SPY"][days[i]] = RawBar(150, 100, 0, 0)
    series = {symbol: total_return_prices(days, bars, end_ms=fast.TRAIN_END_MS,
                                            split_basis="already_adjusted")
              for symbol, bars in raw.items()}
    signal = [True, None, True, True, False, next_signal, False, False, False]
    run = fast._simulate(fast.ONID, days, raw, series,
                         [signal, [False]*9, [False]*9], (10, 1))
    assert [(t.entry, t.exit) for t in run[0]] == [(3, 6)]


@pytest.mark.parametrize("bad_bar", [
    None, RawBar(None, 100), RawBar(100, None), RawBar(0, 100),
    RawBar(100, -1), RawBar(float("nan"), 0),
])
def test_unheld_post_warmup_gap_counts_unique_symbol_days(bad_bar):
    days, raw, _ = panel(fast.ONID, size=310)
    if bad_bar is None:
        del raw["QQQ"][days[290]]
    else:
        raw["QQQ"][days[290]] = bad_bar
    result = fast.run_family(fast.ONID, days, raw, end_ms=fast.TRAIN_END_MS)
    assert result["discard"] == "X5"
    assert result["rows"][0]["invalid"] == "RUN_INVALID"
    assert result["rows"][0]["missing_symbol_days"] == {
        "numerator": 1, "denominator": (310-257)*3,
    }
    assert result["rows"][-1]["missing_symbol_days"]["denominator"] == 0


def test_pair_expiry_reserves_slot_until_actual_delayed_open():
    days, raw, _ = panel(fast.PAIR)
    raw["SPY"][days[11]] = RawBar(150, 100, 0, 0)
    series = {symbol: total_return_prices(days, bars, end_ms=fast.TRAIN_END_MS,
                                            split_basis="already_adjusted")
              for symbol, bars in raw.items()}
    streams = [[-2.5] * len(days)] + [[0] * len(days) for _ in range(5)]
    exits = fast._exit_grid(fast.PAIR, days, raw, series, streams)
    assert exits[0, "SPY", 1] == 12
    run = fast._simulate(fast.PAIR, days, raw, series, streams, (40, 2.))
    assert (run[0][0].entry, run[0][0].exit) == (1, 12)


def test_pair_nulls_rebuild_overlap_clusters():
    days, raw, series = panel(fast.PAIR)
    active = [-3.] + [-.5] * 4 + [1.] * (len(days)-5)
    inactive = [0.] * len(days)
    streams = [active, active, inactive, inactive, inactive, inactive]
    setting = (40, 2.)
    run = fast._simulate(fast.PAIR, days, raw, series, streams, setting)
    nulls = fast._nulls(fast.PAIR, days, raw, series, streams, setting, run)
    assert nulls["random"]["valid"] == 200
    assert nulls["circular"]["valid"] == 1000
    assert nulls["circular"]["cluster_count_range"] == (1, 1)


def test_cross_family_selection_checks_daily_correlation_before_selecting():
    def candidate(family, setting, net, curve):
        return {"family": family, "setting": setting, "net": net, "daily_net": curve}

    days, _, _ = panel(fast.PAIR, size=4)
    pair = candidate(fast.PAIR, (40, 2.), .10, [1, 2, 3, 4])
    onid_same = candidate(fast.ONID, (10, 1), .09, [2, 4, 6, 8])
    onid_inverse = candidate(fast.ONID, (20, 2), .08, [4, 3, 2, 1])
    result = fast.select_candidates({
        fast.PAIR: {"sessions": days, "candidates": [pair]},
        fast.ONID: {"sessions": days, "candidates": [onid_same, onid_inverse]},
    })
    assert result["selected"] == {fast.PAIR: (40, 2.), fast.ONID: (20, 2)}
    assert [item["correlation"] for item in result["comparisons"]] == pytest.approx([1., -1.])


def test_approval_digest_includes_metric_path_lock_and_erratum():
    from hashlib import sha256
    from pathlib import Path
    here = Path(fast.__file__).parent
    names = [
        "us_fast_train.py", "us_fast_v3_prices.py", "us_volstate_v1.py", "etf_train_evaluation.py",
        "kr_slot_train.py", "metrics.py", "research_paths.py", "ledger_writer_lock.py",
        "PREREG_US_FAST_V3_ERRATUM_20261202.md",
    ]
    assert fast.code_sha256() == sha256(
        b"".join(sha256((here / name).read_bytes()).digest() for name in names)
    ).hexdigest()



def test_pair_expiry_executes_and_reserves_at_h10_despite_skipped_signal():
    days, raw, series = panel(fast.PAIR)
    streams = [[-2.5] * len(days)] + [[0] * len(days) for _ in range(5)]
    streams[0][10] = None
    exits = fast._exit_grid(fast.PAIR, days, raw, series, streams)
    assert exits[0, "SPY", 1] == 11
    observed = fast._simulate(fast.PAIR, days, raw, series, streams, (40, 2.))
    plans = [{1: "SPY"}] + [{} for _ in range(5)]
    randomized = fast._simulate(fast.PAIR, days, raw, series, streams, (40, 2.), plans=plans)
    assert [(run[0][0].entry, run[0][0].exit) for run in (observed, randomized)] == [(1, 11)] * 2
