"""Promotion of composite candidates, evidence links, and the reserved failed-module queue."""
from dataclasses import dataclass
from hashlib import sha256
import math

from rm3_budget import Budget as QueueBudget, ModuleStatus, proposals
from rm3_registry import Component, State
from s1_search import canonical


@dataclass(frozen=True)
class Verdict:
    members: tuple[Component, ...]
    cell: dict
    plateau_pass: bool
    confirmed: bool            # RM2 confirm() pass for this composite cell
    excess_vs_benchmark: float | None
    evidence: tuple[str, ...]  # links: cell IDs, RM2 digests, report paths


def decide(verdict: Verdict) -> State:
    """Promote only when plateau, confirmation and positive excess hold, with evidence links."""
    excess = verdict.excess_vs_benchmark
    if (verdict.plateau_pass and verdict.confirmed and type(excess) in (int, float)
            and math.isfinite(excess) and excess > 0):
        if not verdict.evidence:
            raise ValueError("promotion requires evidence links")
        return State.VALID_CANDIDATE
    return State.FAILED


class CandidateRegistry:
    """Single-writer register. Promoted composites go to candidates; failed ones are kept
    as FAILED modules so the reserved queue can recombine them with new data or indicators."""

    def __init__(self):
        self.candidates: dict[str, dict] = {}
        self.failed: dict[str, dict] = {}
        self.modules: dict[Component, State] = {}

    def mark(self, component: Component, state: State) -> None:
        self.modules[component] = state

    def register(self, verdict: Verdict) -> tuple[str, State]:
        state = decide(verdict)
        payload = {"members": [[c.name, c.version] for c in verdict.members],
                   "cell": dict(verdict.cell), "evidence": sorted(verdict.evidence),
                   "excess_vs_benchmark": verdict.excess_vs_benchmark}
        key = sha256(canonical(payload).encode()).hexdigest()
        if state is State.VALID_CANDIDATE:
            self.candidates.setdefault(key, payload)
        else:
            self.failed.setdefault(key, payload)
            self.modules[Component(f"composite-{key[:16]}", "1")] = State.FAILED
        return key, state

    def requeue(self, slots: int, compatible, *, additions=(), seen=()):
        """Failed modules recombine only inside the reserved failed-module share of slots."""
        modules = [ModuleStatus(component, status) for component, status in self.modules.items()]
        return list(proposals(modules, QueueBudget(slots), compatible,
                              additions=tuple(additions), seen=tuple(seen)))
