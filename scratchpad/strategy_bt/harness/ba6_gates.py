"""Recheck BA evidence and fail closed on incomplete robustness checks."""
import math
from datetime import date

from ba2_eval import compare_survivorship_pair

SCENARIOS = ((1, 1), (2, 1), (1, 2))
EVENT_YEAR = {"coin": 2021, "us_etf": 2008, "kr": 2008}
LOCAL_GATES = ("benchmark", "time_halves", "symbol_halves", "event_year",
               "earlier_period_if_available", "concentration", "circular_shift")


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def valid_metrics(row):
    metrics = row.get("metrics") or {}
    return (all(number(metrics.get(key)) for key in ("net_return", "sharpe", "mdd"))
            and metrics["net_return"] >= -1 and 0 <= metrics["mdd"] <= 1)


def benchmark(row):
    metrics = row.get("metrics") or {}
    refs = row.get("benchmarks") or {}
    baselines = ["static_ew"]
    if row["market"] in ("us_etf", "kr"):
        baselines.append("static_60_40")
    return valid_metrics(row) and metrics["net_return"] > 0 and metrics["sharpe"] > 0 and all(
        number(refs.get(f"{base}_{stat}")) and metrics[metric] > refs[f"{base}_{stat}"]
        for base in baselines for metric, stat in (("net_return", "net"), ("sharpe", "sharpe")))


def null_p(row):
    null = row.get("null_stats") or {}
    if not isinstance(null, dict):
        return 1.0
    n = null.get("n_shifts")
    unique = null.get("n_unique_sampled_shifts")
    if (type(n) is not int or n < 1000 or null.get("null_skipped") is not False
            or null.get("null_resolution_warning") is not False
            or type(unique) is not int or unique != n):
        return 1.0
    ps = [null.get(key) for key in ("emp_p_net", "emp_p_sharpe")]
    floor = null.get("min_achievable_p")
    if not number(floor) or not math.isclose(floor, 1 / (n + 1), rel_tol=0, abs_tol=1e-12):
        return 1.0
    for p, key in zip(ps, ("net_exceed", "sharpe_exceed"), strict=True):
        k = null.get(key)
        if (type(k) is not int or not 0 <= k <= n or not number(p) or not 0 < p <= 1
                or not math.isclose(p, (k + 1) / (n + 1), rel_tol=0, abs_tol=1e-12)):
            return 1.0
    return max(ps)

def earlier_period_pass(earlier, row):
    if earlier is None:
        return True
    if not isinstance(earlier, dict) or earlier.get("status") != "OK":
        return False
    try:
        start = date.fromisoformat(earlier["start"])
        end = date.fromisoformat(earlier["end"])
    except (KeyError, TypeError, ValueError):
        return False
    return start < end < date.fromisoformat(row["start"]) and benchmark(dict(earlier, market=row["market"]))


def local_gates(row, p):
    checks = row.get("oos_checks") or {}

    def positive(*keys):
        return all(number(checks.get(key)) and checks[key] > 0 for key in keys)

    def both(labels, names):
        return positive(*(f"{label}_{name}" for label in labels for name in names))

    def symbol_set(key):
        symbols = checks.get(key)
        if not isinstance(symbols, list) or any(not isinstance(s, str) or not s for s in symbols):
            return set()
        return set(symbols) if len(set(symbols)) == len(symbols) else set()

    a, b = (symbol_set(f"symbol_half_{side}_symbols") for side in ("a", "b"))
    year = EVENT_YEAR[row["market"]]
    spans_event = row["start"][:4] <= str(year) <= row["end"][:4]
    share = (row.get("metrics") or {}).get("max_year_log_share")
    if share is None:
        share = row.get("max_year_log_share")
    return {
        "benchmark": benchmark(row),
        "time_halves": checks.get("time_oos_pass") is True
        and both(("time_first_half", "time_second_half"), ("sharpe", "excess")),
        "symbol_halves": checks.get("symbol_oos_pass") is True and bool(a and b)
        and abs(len(a)-len(b)) <= 1 and not (a & b)
        and both(("symbol_half_a", "symbol_half_b"), ("sharpe", "excess")),
        "event_year": not spans_event or (checks.get("ex_event_year") == year
                         and checks.get("ex_event_year_in_panel") is True
                         and checks.get("ex_event_pass") is True
                         and positive("ex_event_net", "ex_event_sharpe")),
        "earlier_period_if_available": earlier_period_pass(row.get("earlier_period"), row),
        "concentration": number(share) and 0 <= share <= 0.70,
        "circular_shift": p <= 0.05,
    }


def survivorship(survivor, delisted):
    if survivor is None or delisted is None or not all(map(valid_metrics, (survivor, delisted))):
        return {"status": "PAIR_UNAVAILABLE", "SURVIVORSHIP_FLAG": None}
    exits = delisted["metrics"].get("forced_delist_exits")
    if type(exits) is not int or exits < 0:
        return {"status": "PAIR_EVIDENCE_INCOMPLETE", "SURVIVORSHIP_FLAG": None}
    compared = compare_survivorship_pair(survivor, delisted)
    return {"status": "COMPARED", **compared}
