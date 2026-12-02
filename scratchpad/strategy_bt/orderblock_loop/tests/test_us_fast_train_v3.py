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
