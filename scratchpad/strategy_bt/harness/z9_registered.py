"""Sparse long-only registered BA3 replay through K1."""
import numpy as np

import ba3_run as ba3
from k1_kernel import AccountingKernel
from k1_view import Panel
from rm4_position import PositionTarget
from z3_cli import with_binding
from z3_route import check_nav, hash_arrays


def kernel_tape(panel, tape, fee, lag):
    tape = np.asarray(tape)
    scheduled = np.isfinite(tape).all(axis=1)
    if (~scheduled & ~np.isnan(tape).all(axis=1)).any():
        raise ValueError("partially defined BA3 row")
    orders = {}
    for day in np.flatnonzero(scheduled):
        orders[int(day)] = PositionTarget({symbol: float(value)
                                           for symbol, value in zip(panel.symbols, tape[day])
                                           if value != 0.})
    return AccountingKernel(Panel.from_ba3(panel), (fee, fee), delay_bars=lag).run([orders])


def registered_cell(panel, source, cell, trials):
    payload = {key: value for key, value in cell.items() if key not in ("cell_id", "pair_key")}
    snapshot = hash_arrays(panel.dates, panel.symbols, panel.opens, panel.closes,
                           panel.settlements, panel.eligible, panel.tradable, panel.retire,
                           panel.survivors, panel.haircut, panel.min_qvol_usd,
                           *[panel.signal_fields[key] for key in sorted(panel.signal_fields or {})])
    record, ids = trials.admit(payload, snapshot, expected=cell["cell_id"])
    results = {}

    def replay(view, tapes, fee, lag):
        reference, episodes = ba3.fixed_weights(view, tapes, fee, lag)
        result = kernel_tape(view, tapes[0], fee, lag)
        np.testing.assert_array_equal(result.episodes[3], episodes[3])
        results.update(ids, status="OK", nav=result.nav[0],
                       max_nav_error=check_nav(result.nav, reference))
        return result.nav, episodes

    run = with_binding(ba3.registered_execution, fixed_weights=replay)
    try:
        run(panel, source, cell, diagnostics=False)
    except (ArithmeticError, AssertionError, KeyError, TypeError, ValueError) as exc:
        trials.fail(record, exc)
        raise
    return results


def registered_cells(panel, families, trials):
    """Use BA3's validated candidate and signal-panel construction."""
    def route(view, source, cell, _plugin):
        return registered_cell(view, source, cell, trials)

    grid = with_binding(ba3.registered_grid, registered_row=route)
    return grid(panel, families)
