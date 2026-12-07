"""Planning assumptions only; execute uses an approved explicit spot bid ceiling."""
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

CLEANUP_RESERVE_SECONDS = 900
LAMBDA_TIMEOUT_SECONDS = 900
WATCHDOG_MAX_WAIT_SECONDS = 119
WATCHDOG_SAFETY_SECONDS = 30
WATCHDOG_CLEANUP_SECONDS = LAMBDA_TIMEOUT_SECONDS - WATCHDOG_MAX_WAIT_SECONDS - WATCHDOG_SAFETY_SECONDS

TYPES = {"c7i.2xlarge": (8, "0.357"), "c7i.4xlarge": (16, "0.714"),
         "c7i.8xlarge": (32, "1.428")}


def number(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid monetary value") from exc
    if not result.is_finite() or not 0 < result <= 100000:
        raise ValueError("monetary value must be positive and finite")
    return result


def limits(spec):
    bid, budget, reserve = map(number, (spec["spot_usd_hour"], spec["budget_usd"],
                                        spec["overhead_reserve_usd"]))
    retries = spec["attempts"]
    # Charge a minute per attempt and the entire authorized cleanup window.
    affordable = int(((budget - reserve) * 3600 / bid).to_integral_value(rounding=ROUND_FLOOR))
    seconds = min(spec["timeout_seconds"], affordable - 60 * retries - CLEANUP_RESERVE_SECONDS)
    if seconds < 180:
        raise ValueError("budget cannot cover minimum runtime and reserves")
    return seconds, str(reserve + bid * Decimal(seconds + 60 * retries + CLEANUP_RESERVE_SECONDS) / 3600)


# Measured by y4_time_ba1.py (synthetic 120-symbol, 1,406-day TRAIN-shaped panel, single thread).
# Low = 20-cell steady-state mean; high = worst of the cold 1-cell run and the 20-cell maximum.
# Receipts: trading_data/cache/y4_timing/y4_time_ba1_cells{1,20}_20261208.json. Not real market cells.
CELL_CPU_SECONDS = (61.3323, 106.9632)


def estimate(cells, workers):
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")
    rows = []
    for name, (cpus, price) in TYPES.items():
        parallel = min(cpus, workers)
        hours = [cells * cpu_seconds / parallel / 3600 + boot
                 for cpu_seconds, boot in ((CELL_CPU_SECONDS[0], .25), (CELL_CPU_SECONDS[1], .75))]
        rows.append(dict(instance_type=name, vcpus=cpus, assumed_usd_hour=price,
                         hours=[round(h, 3) for h in hours],
                         compute_usd=[round(h * float(price), 3) for h in hours],
                         estimate_scope="compute_only", estimated_total_usd=None,
                         excluded_costs=["EBS", "S3", "network", "watchdog"]))
    return rows
