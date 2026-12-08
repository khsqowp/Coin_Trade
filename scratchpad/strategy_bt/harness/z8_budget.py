"""Shared BA5 run envelope. Model the full attempt and cleanup exposure."""
from dataclasses import dataclass
from decimal import Decimal
import math
import time

from ba5_cost import CLEANUP_RESERVE_SECONDS, limits, number


class BudgetStop(RuntimeError):
    pass


@dataclass(frozen=True)
class RunBudget:
    work_end: float
    end: float
    usd_limit: Decimal
    modeled_usd: Decimal
    clock: object = time.time

    @classmethod
    def from_plan(cls, plan, deadline, *, cleanup_until=None, clock=time.time):
        seconds, ceiling = limits(plan)
        budget = number(plan["budget_usd"])
        attempts = plan["attempts"]
        if (budget > 6 or type(attempts) is not int or attempts < 1
                or seconds + 60 * attempts + CLEANUP_RESERVE_SECONDS > 8 * 3600
                or plan["timeout_seconds"] > 8 * 3600
                or not math.isfinite(deadline) or deadline - clock() > seconds):
            raise ValueError("Z8 envelope exceeds 8 hours or USD 6")
        end = deadline + CLEANUP_RESERVE_SECONDS if cleanup_until is None else cleanup_until
        if not math.isfinite(end) or not deadline <= end <= deadline + CLEANUP_RESERVE_SECONDS:
            raise ValueError("invalid cleanup window")
        return cls(deadline, end, budget, Decimal(ceiling), clock)

    def check(self, *, collecting=False, seconds=0, accrued_usd=None):
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("invalid time reservation")
        cost = self.modeled_usd if accrued_usd is None else Decimal(str(accrued_usd))
        if (not cost.is_finite() or cost < 0 or cost > self.usd_limit
                or self.clock() + seconds >= (self.end if collecting else self.work_end)):
            raise BudgetStop("Z8 time or cost limit reached")
