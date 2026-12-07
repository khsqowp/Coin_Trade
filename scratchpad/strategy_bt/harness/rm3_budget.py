"""Reserve a dedicated queue allowance for recombining failed modules."""
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

from rm3_registry import Component, State


@dataclass(frozen=True)
class Budget:
    slots: int
    failed_recombination_ratio: Fraction = Fraction(1, 5)

    def __post_init__(self):
        ratio = Fraction(str(self.failed_recombination_ratio))
        if type(self.slots) is not int or self.slots < 0 or not 0 <= ratio <= 1:
            raise ValueError("invalid budget")
        object.__setattr__(self, "failed_recombination_ratio", ratio)

    @property
    def failed_slots(self):
        return int(self.slots * self.failed_recombination_ratio)

    @property
    def regular_slots(self):
        return self.slots - self.failed_slots


@dataclass(frozen=True)
class ModuleStatus:
    component: Component
    status: State


@dataclass(frozen=True)
class Addition:
    kind: str
    component: Component

    def __post_init__(self):
        if self.kind not in ("indicator", "data"):
            raise ValueError("expected indicator or data addition")


@dataclass(frozen=True)
class Proposal:
    pair: tuple[Component, Component]
    addition: Addition | None = None


def proposals(modules, budget, compatible, *, additions=(), seen=()):
    """Yield compatible failed pairs, new contexts first, within the reserved quota.

    Pass previous queue/admission keys as seen. Compatibility belongs to the caller's
    composition plan. A new data context must later supply its own snapshot hash.
    """
    catalog = {item.component: item.status for item in modules}
    order = lambda component: (component.name, component.version)
    components = sorted(catalog, key=order)
    recent = sorted(set(additions), key=lambda item: (item.kind, order(item.component)))
    old = set(seen)
    remaining = budget.failed_slots
    for addition in (*recent, None):
        for pair in combinations(components, 2):
            if not remaining:
                return
            proposal = Proposal(pair, addition)
            if (State.FAILED not in (catalog[pair[0]], catalog[pair[1]])
                    or proposal in old or not compatible(pair, addition)):
                continue
            yield proposal
            remaining -= 1
