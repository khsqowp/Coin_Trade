"""Planning assumptions only; execute uses an approved explicit spot bid ceiling."""
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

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
    # Reserve a minute per attempt and two minutes for termination/control-plane lag.
    affordable = int(((budget - reserve) * 3600 / bid).to_integral_value(rounding=ROUND_FLOOR))
    seconds = min(spec["timeout_seconds"], affordable - 60 * retries - 120)
    if seconds < 180:
        raise ValueError("budget cannot cover minimum runtime and reserves")
    return seconds, str(reserve + bid * Decimal(seconds + 60 * retries + 120) / 3600)


def estimate(cells, workers):
    rows = []
    for name, (cpus, price) in TYPES.items():
        parallel = min(cpus, workers)
        hours = [cells * cpu_seconds / parallel / 3600 + boot
                 for cpu_seconds, boot in ((2, .25), (20, .75))]
        rows.append(dict(instance_type=name, vcpus=cpus, assumed_usd_hour=price,
                         hours=[round(h, 3) for h in hours],
                         compute_usd=[round(h * float(price), 3) for h in hours]))
    return rows
