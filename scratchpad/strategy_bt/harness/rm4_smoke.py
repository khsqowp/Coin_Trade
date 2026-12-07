"""In-memory synthetic checks. The only payload I/O is the fixed JSON output."""
from dataclasses import dataclass
from hashlib import sha256
from itertools import accumulate
import json
from math import prod
import os
from pathlib import Path
from random import Random
import sys
import unittest
from types import MappingProxyType

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from research_paths import create_exclusive_data_file, require_trading_data_dir
from rm0_contract import ModuleRegistry, Slot
from rm4_position import MarketTerms, PositionTarget, require_supported
from rm4_regime_modules import (
    DirectSwitcher, Drawdown, MovingAverage, Regime, Volatility, assignment_grid,
)


@dataclass(frozen=True)
class View:
    closes: tuple[float, ...]

    def history(self, field, bars):
        if field != "close":
            raise ValueError(field)
        return self.closes[-bars:]


@dataclass(frozen=True)
class Adapter:
    market: str
    shortable: bool = True
    borrow: float | None = None
    funding: str | None = None
    liquidation: str | None = None

    def terms(self, symbol):
        return MarketTerms(self.shortable, self.borrow, self.funding, self.liquidation)


def nodes():
    registry = ModuleRegistry()
    for detector in (MovingAverage(), Volatility(), Drawdown()):
        registry.register(detector)
    return tuple(registry.iter_nodes(Slot.INDICATOR))


def market():
    rng = Random(402)
    changes = []
    phase = -1
    while len(changes) < 2600:
        changes.extend([phase] * rng.randint(15, 75))
        phase *= -1
    closes = tuple(accumulate((100.0, *(1 + 0.01 * s for s in changes[:2599])),
                              lambda price, factor: price * factor))
    # Returns at index i accrue from open i to open i+1. Two synthetic symbols
    # per family share the planted effect but have independent noise.
    returns = tuple(tuple(
        tuple(sign * side * 0.003 + rng.uniform(-0.0008, 0.0008) for side in (-1, 1))
        for sign in changes[:2600]) for _ in range(2))
    return closes, returns


def decisions(closes, node, assignment=None, *, peek=False):
    targets = MappingProxyType({
        "alpha": PositionTarget({"A": 1}),
        "beta": PositionTarget({"B": 1}),
    })
    switcher = DirectSwitcher()
    output = []
    for i in range(node.module.warmup - 1, len(closes)):
        view = View(closes[:i + 1])
        detector_view = View(closes[:i + 2]) if peek else view
        regime = node.evaluate(detector_view)
        output.append(regime if assignment is None else
                      switcher.switch(view, assignment.select(view, regime), targets))
    return output


def net(tape, returns, delay, fee):
    previous = None
    day_returns = []
    for choice, (alpha, beta) in zip(tape, returns[delay:]):
        turnover = 1 if previous is None else 2 * (choice != previous)
        day_returns.append(1 + (alpha if choice == "alpha" else beta) - fee * turnover)
        previous = choice
    return prod(day_returns) - 1


def recovery():
    closes, returns = market()
    node = next(node for node in nodes() if node.module.name == "rm4_moving_average")
    offset = node.module.warmup - 1
    split = 1300
    rows = []
    for assignment in assignment_grid(("alpha", "beta")):
        tape = [decision.strategy for decision in decisions(closes, node, assignment)]
        fit = net(tape[:split - offset], returns[0][offset:split], 1, 0.0006)
        rows.append((fit, assignment, tape))
    _, winner, tape = max(rows, key=lambda row: row[0])
    check_tape = tape[split - offset:]
    check_returns = returns[1][split:]
    variants = {}
    for name, delay, fee in (("base", 1, .0006), ("cost_2x", 1, .0012),
                             ("extra_bar", 2, .0006)):
        variants[name] = {
            "switch": net(check_tape, check_returns, delay, fee),
            "equal_weight": prod(1 + (a + b) / 2 for a, b in check_returns[delay:])
            * (1 - fee) - 1,
            "static_alpha": net(["alpha"] * len(check_tape), check_returns, delay, fee),
            "static_beta": net(["beta"] * len(check_tape), check_returns, delay, fee),
        }
    shifts = Random(403).sample(range(1, len(check_tape)), 1000)
    null = [net(check_tape[shift:] + check_tape[:shift], check_returns, 1, .0006)
            for shift in shifts]
    p = (1 + sum(value >= variants["base"]["switch"] for value in null)) / (len(null) + 1)
    return {"winning_assignment": {"low": winner.low, "high": winner.high},
            "fit_scores": {f"{a.low}/{a.high}": score for score, a, _ in rows},
            "synthetic_cells": len(rows), "validation": variants,
            "null_shifts": len(shifts), "synthetic_p": p}


class Smoke(unittest.TestCase):
    def test_position_intents(self):
        supplied = {"A": 0.7, "B": -0.3}
        target = PositionTarget(supplied, {"B"})
        supplied["A"] = -9
        self.assertEqual(target.gross, 1)
        self.assertAlmostEqual(target.net, .4)
        self.assertEqual(target.hedge_symbols, {"B"})
        self.assertEqual(PositionTarget({}).unallocated, 1)
        self.assertEqual(PositionTarget({"A": .5}).unallocated, .5)
        with self.assertRaises(ValueError):
            PositionTarget({"A": float("nan")})
        with self.assertRaises(ValueError):
            PositionTarget({"A": 0}, {"A"})

    def test_market_capabilities(self):
        us, um = Adapter("us_equity"), Adapter("coin_um", funding="um_settlements")
        for target in (PositionTarget({}), PositionTarget({"A": .5})):
            require_supported(target, us)
        for target in (PositionTarget({"A": -.5}), PositionTarget({"A": .6, "B": -.4}, {"B"})):
            require_supported(target, um)
        cases = (
            ({"A": -0.1}, us), ({"A": 1.01}, um),
            ({}, Adapter("kr_equity")), ({}, Adapter("coin_spot")),
            ({"A": -.5}, Adapter("coin_um")), ({"A": 1}, Adapter("us_equity", borrow=.01)),
            ({"A": 1}, Adapter("coin_um", funding="um_settlements", liquidation="isolated")),
        )
        for weights, adapter in cases:
            with self.subTest(adapter=adapter, weights=weights):
                with self.assertRaises(NotImplementedError):
                    require_supported(PositionTarget(weights), adapter)
        with self.assertRaisesRegex(ValueError, "short unavailable"):
            require_supported(PositionTarget({"A": -1}),
                              Adapter("coin_um", shortable=False, funding="um_settlements"))

    def test_detectors_and_grid(self):
        self.assertEqual(len(nodes()), 21)
        for node in nodes():
            for series in ((100.,) * 8, (100., 108., 89., 120., 80., 125., 90., 70.)):
                self.assertIsInstance(node.evaluate(View(series)), Regime)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                node.evaluate(View((100.,)))
        self.assertEqual(len(list(assignment_grid(("alpha", "beta")))), 4)
        with self.assertRaises(ValueError):
            list(assignment_grid(("alpha", "alpha")))

    def test_prefix_and_future_shock(self):
        closes = (100., 102., 104., 106., 108., 110., 112., 114., 116., 118.)
        assignment = next(a for a in assignment_grid(("alpha", "beta")) if a.low != a.high)
        for node in nodes():
            for cutoff in range(node.module.warmup, len(closes)):
                original = decisions(closes, node, assignment)
                expected = decisions(closes[:cutoff], node, assignment)
                perturbed = closes[:cutoff] + (50.,) * (len(closes) - cutoff)
                self.assertEqual(original[:len(expected)], expected)
                self.assertEqual(decisions(perturbed, node, assignment)[:len(expected)], expected)

    def test_future_regime_mutation(self):
        node = next(node for node in nodes() if node.module.name == "rm4_moving_average")
        assignment = next(a for a in assignment_grid(("alpha", "beta")) if a.low != a.high)
        prefix = (100., 102., 104., 106., 108., 110., 112., 114.)
        changed = prefix + (50.,)
        causal = decisions(prefix, node, assignment)
        self.assertEqual(decisions(changed, node, assignment)[:len(causal)], causal)
        mutated = decisions(changed, node, assignment, peek=True)[:len(causal)]
        self.assertNotEqual(mutated, decisions(prefix, node, assignment, peek=True))
        self.assertNotEqual(mutated[-1].target, causal[-1].target)

    def test_recovery(self):
        result = recovery()
        self.assertEqual(result["winning_assignment"], {"low": "alpha", "high": "beta"})
        self.assertEqual(result["null_shifts"], 1000)
        self.assertLessEqual(result["synthetic_p"], .05)
        for row in result["validation"].values():
            self.assertGreater(row["switch"], max(row[key] for key in row if key != "switch"))


if __name__ == "__main__":
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    outcome = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Smoke))
    if not outcome.wasSuccessful():
        sys.exit(1)
    result = {
        **recovery(), "tests_passed": outcome.testsRun, "mutations_detected": 1,
        "cells_counted_in_denominator": 0, "holdout_bytes": 0, "sealed_bytes": 0,
        "cost_micros": 0,
    }
    payload = json.dumps(result, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n"
    with os.fdopen(create_exclusive_data_file(Path("cache/rm4_smoke_20261207.json")), "wb") as stream:
        stream.write(payload)
    print(payload.decode(), sha256(payload).hexdigest())
