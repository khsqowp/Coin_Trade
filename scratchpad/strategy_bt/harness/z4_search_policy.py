"""Budgeted search and an S1 baseline on a fixed two-axis grid per module cohort."""
from dataclasses import dataclass
from decimal import Decimal
from itertools import product, zip_longest
from math import ceil, isfinite

from ba6_surface import Surface
from s1_search import canonical


@dataclass(frozen=True)
class Budget:
    cells: int
    cpu_seconds: float

    def __post_init__(self):
        if (type(self.cells) is not int or self.cells < 0
                or type(self.cpu_seconds) not in (float, int)
                or not isfinite(self.cpu_seconds) or self.cpu_seconds < 0):
            raise ValueError("invalid search budget")


class Visits:
    """A quote reserves CPU before a new score is read.

    Replay supplies the exact recorded evaluation CPU. A live evaluator must
    supply a conservative per-cell allowance and enforce it on its own worker.
    The budget excludes policy bookkeeping, data loading and file I/O.
    """
    def __init__(self, evaluate, quote, budget):
        self.evaluate = evaluate
        self.quote = quote
        self.budget = budget
        self.scores = {}
        self.cpu_used = Decimal(0)
        self.cpu_limit = Decimal(str(budget.cpu_seconds))

    def charge(self, cell):
        seconds = self.quote(cell)
        if type(seconds) not in (int, float) or not isfinite(seconds) or seconds < 0:
            raise ValueError("invalid evaluation CPU quote")
        return Decimal(str(seconds))

    def fits(self, cells):
        return (len(cells) <= self.budget.cells
                and sum(map(self.charge, cells), Decimal(0)) <= self.cpu_limit)

    def visit(self, cells, *, fraction=1):
        cell_limit = ceil(self.budget.cells * fraction)
        cpu_limit = self.cpu_limit * Decimal(str(fraction))
        for cell in cells:
            if cell in self.scores:
                continue
            if len(self.scores) >= cell_limit:
                break
            charge = self.charge(cell)
            if self.cpu_used + charge <= cpu_limit:
                self.cpu_used += charge
                score = self.evaluate(cell)
                if score is not None and (type(score) not in (int, float) or not isfinite(score)):
                    raise ValueError("evaluation must return a finite score or None")
                self.scores[cell] = score


def round_robin(iterables):
    sentinel = object()
    return (item for batch in zip_longest(*iterables, fillvalue=sentinel)
            for item in batch if item is not sentinel)


class Grid:
    def __init__(self, lookbacks, thresholds, modules):
        self.lookbacks = tuple(lookbacks)
        self.thresholds = tuple(thresholds)
        self.modules = tuple(modules)
        if (not self.modules or len(set(self.modules)) != len(self.modules)
                or self.lookbacks != tuple(sorted(self.lookbacks))
                or self.thresholds != tuple(sorted(self.thresholds))):
            raise ValueError("axes must be ordered and module cohorts unique")
        self.surface = Surface({"lookback": self.lookbacks, "threshold": self.thresholds})
        self.shape = len(self.lookbacks), len(self.thresholds)
        self.cells = tuple(product(self.modules, range(self.shape[0]), range(self.shape[1])))

    def stages(self):
        """Project the 20/1, 5/.1 and 5/.01 stages onto the declaration."""
        return (
            (tuple(range(0, self.shape[0], 4)), self.threshold_indices(100)),
            (tuple(range(self.shape[0])), self.threshold_indices(10)),
            (tuple(range(self.shape[0])), self.threshold_indices(1)),
        )

    def threshold_indices(self, hundredths):
        return tuple(i for i, val in enumerate(self.thresholds)
                     if round((val - self.thresholds[0]) * 100) % hundredths == 0)

    def box(self, cell, stage, radius):
        _, i, j = cell
        return (
            tuple(x for x in stage[0] if abs(self.lookbacks[x] - self.lookbacks[i]) <= radius[0]),
            tuple(y for y in stage[1] if abs(self.thresholds[y] - self.thresholds[j])
                  <= radius[1] + 1e-10),
        )

    def edge(self, cell, stage):
        return any(index in (values[0], values[-1]) for index, values in zip(cell[1:], stage))

    def neighborhood(self, cell):
        return tuple((cell[0], *adjacent) for adjacent in self.surface.neighbors(cell[1:]))


def box_plateaus(grid, module, box, scores):
    xs, ys = box
    surface = Surface({"lookback": [grid.lookbacks[i] for i in xs],
                       "threshold": [grid.thresholds[j] for j in ys]})
    local = {(i, j): scores[module, x, y] for i, x in enumerate(xs) for j, y in enumerate(ys)
             if (module, x, y) in scores}
    found = {}
    for coord in local:
        result = surface.plateau(coord, local)
        if result["pass"]:
            found[module, xs[coord[0]], ys[coord[1]]] = result["local_median"]
    return found


def staged_baseline(grid, visits):
    """S1's positive plateau seed rule, per cohort, over projected boxes."""
    stages = grid.stages()
    radii = ((20, 1.), (5, .1))
    boxes = [(module, stages[0]) for module in grid.modules]
    last_found = {}
    for level, _ in enumerate(stages):
        visits.visit(round_robin(product((module,), *box) for module, box in boxes))
        current = {}
        for module, box in boxes:
            for cell, median in box_plateaus(grid, module, box, visits.scores).items():
                current.setdefault(cell, median)
        if not current:
            break
        for module in {cell[0] for cell in current}:
            last_found[module] = {cell for cell in current if cell[0] == module}
        if level < len(radii):
            seeds = (sorted((c for c in current if c[0] == module),
                            key=lambda c: (-current[c], canonical({
                                "lookback": grid.lookbacks[c[1]], "threshold": grid.thresholds[c[2]],
                            })))[:20] for module in grid.modules)
            boxes = [(seed[0], grid.box(seed, stages[level + 1], radii[level]))
                     for group in seeds for seed in group]
    return set().union(*last_found.values())


def ranked_seeds(grid, visits, stage):
    for module in grid.modules:
        ranked = sorted((cell for cell, score in visits.scores.items()
                         if cell[0] == module and score is not None
                         and all(index in axis for index, axis in zip(cell[1:], stage))),
                        key=lambda cell: (-visits.scores[cell], cell))
        if ranked:
            # Exactly the top quartile by rank. A tie cannot expand the allowance.
            upper = ranked[:ceil(len(ranked) / 4)]
            edges = [cell for cell in ranked if grid.edge(cell, stage)]
            yield from dict.fromkeys(round_robin((upper, edges)))


def local_probes(grid, seed, stage, radius):
    box = grid.box(seed, stage, radius)
    return sorted(product((seed[0],), *box),
                  key=lambda c: (max(abs(c[1] - seed[1]), abs(c[2] - seed[2])),
                                 abs(c[1] - seed[1]) + abs(c[2] - seed[2]), c))


def search(grid, visits, *, exhaustive_limit=1000):
    """Probe upper-quartile and edge neighborhoods, then widen as budget permits."""
    if len(grid.cells) <= exhaustive_limit and visits.fits(grid.cells):
        visits.visit(grid.cells)
        return
    coarse, middle, fine = grid.stages()
    coarse = tuple(tuple(sorted({*axis, width - 1})) for axis, width in zip(coarse, grid.shape))
    visits.visit(round_robin(product((module,), *coarse) for module in grid.modules), fraction=.25)
    levels = ((coarse, middle, (20, 1.), .50), (middle, fine, (5, .1), .85))
    for previous, stage, radius, cap in levels:
        seeds = list(ranked_seeds(grid, visits, previous))
        probes = (local_probes(grid, seed, stage, radius) for seed in seeds)
        visits.visit(round_robin(probes), fraction=cap)
    # Full fine neighborhoods turn sampled high points into verifiable centers.
    visits.visit(round_robin(grid.neighborhood(seed) for seed in ranked_seeds(grid, visits, fine)))
    # Bit reversal spreads residual probes over the whole declared rectangle.
    rows, columns = grid.shape
    width = (rows * columns - 1).bit_length()
    order = sorted(range(rows * columns), key=lambda i: f"{i:0{width}b}"[::-1])
    queues = [[(module, *divmod(index, columns)) for index in order] for module in grid.modules]
    visits.visit(round_robin(queues))


def plateau_index(grid, scores):
    box = tuple(range(n) for n in grid.shape)
    return set().union(*(box_plateaus(grid, module, box, scores) for module in grid.modules))
