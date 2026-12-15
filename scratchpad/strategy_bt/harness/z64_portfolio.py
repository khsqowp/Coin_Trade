"""Z64 accounting and statistics: Z43 kernel with a same-bar guard, daily EW benchmark, leave-best-year-out."""
import numpy as np

from rm4_position import PositionTarget
from z29_stats import hac_p
from z43_portfolio import account as kernel_account, window, targets, benchmark  # noqa: F401


def account(panel, tape, cost, delay=1):
    if delay < 1:
        raise ValueError("fills must lag the decision bar (same-bar fill rejected)")
    return kernel_account(panel, tape, cost, delay)


def equal_daily(panel, allowed, start, end):
    """Equal weight over eligible spot names, rebalanced every day (cash if none)."""
    tape = {}
    for day in range(start, end - 1):
        idx = np.flatnonzero(panel.eligible[day] & panel.tradable[day] & allowed)
        if len(idx):
            tape[day - start] = PositionTarget({panel.symbols[j]: 1. / len(idx) for j in idx})
    return tape


def reference_logs(panel, spot, allowed, start, end, cost, delay):
    """Benchmark log-return series keyed btc, btc_cash, equal; same window, cost and fill."""
    out = {}
    for name, source, tape in (
            ("btc", spot, benchmark(spot, allowed, start, end, "btc")),
            ("btc_cash", spot, benchmark(spot, allowed, start, end, "btc_cash")),
            ("equal", panel, equal_daily(panel, allowed, start, end))):
        out[name] = account(window(source, start, end), tape, cost, delay)[0]
    return out


def stats(logs, refs, years, mdd):
    """Net and excess summaries, HAC p (lag 20) and leave-best-year-out excess (year chosen vs BTC)."""
    diff = {name: logs - ref for name, ref in refs.items()}
    annual_btc = {int(y): diff["btc"][years == y].sum() for y in np.unique(years)}
    best = max(annual_btc, key=annual_btc.get)
    return dict(
        net=float(np.expm1(logs.sum())), mdd=float(mdd),
        excess={n: float(np.expm1(d.sum())) for n, d in diff.items()},
        halves=[{n: float(np.expm1(d[h].sum())) for n, d in diff.items()}
                for h in np.array_split(np.arange(len(logs)), 2)],
        leave_best_year_out={n: float(np.expm1(d[years != best].sum())) for n, d in diff.items()},
        best_year=best,
        annual={str(y): dict(net=float(np.expm1(logs[years == y].sum())),
                             excess={n: float(np.expm1(d[years == y].sum())) for n, d in diff.items()})
                for y in np.unique(years)},
        p=float(max(hac_p(series) for series in (logs, *diff.values()))))
