"""K2 synthetic tests: correctness, causality, composition, extension, ablation, mutations.

Only synthetic arrays are used and no file is written. Run from the repository root with
TRADING_DATA_DIR set: `python -B scratchpad/strategy_bt/harness/k2_test.py`.
"""
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import sys
import unittest

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from k2_atoms import TopKSizing  # noqa: E402
from k2_common import PositionState, crosssec_z  # noqa: E402
from k2_compose import ConditionCombiner, build_registry, make_node, validate_tree  # noqa: E402
from k2_executor import (ArrayView, ablate, advance, evaluate_node, required_bars,  # noqa: E402
                         run_tape, to_weights, weights_vector)
from k2_indicators import RSI, FundingLevel, Momentum, VolumeSurge  # noqa: E402
from rm0_contract import Scenario, Slot, compute_cell_id  # noqa: E402
from rm4_position import PositionTarget  # noqa: E402

SYMBOLS = tuple(f"S{i}" for i in range(6))
EXISTING = ("k2_common.py", "k2_indicators.py", "k2_atoms.py", "k2_compose.py", "k2_executor.py")


def synthetic(seed=7, days=160, count=6):
    rng = np.random.default_rng(seed)
    drift = np.linspace(-0.002, 0.004, count)
    close = 100 * np.exp(np.cumsum(drift + 0.01 * rng.standard_normal((days, count)), axis=0))
    spread = 0.01 * rng.random((days, count))
    return {"close": close, "high": close * (1 + spread), "low": close * (1 - spread),
            "volume": 1000 * np.exp(0.3 * rng.standard_normal((days, count))),
            "funding": 0.0001 * rng.standard_normal((days, count))}


def trend(days=80, count=6):
    """Noise-free exponential trends. The last symbol has the strongest momentum."""
    t = np.arange(days)[:, None]
    close = 100 * np.exp(np.linspace(0.0, 0.003, count)[None, :] * t)
    return {"close": close, "high": close * 1.01, "low": close * 0.99,
            "volume": np.full((days, count), 1000.0), "funding": np.zeros((days, count))}


def _n(handles, name, params, **ports):
    return make_node(handles[name], params, tuple(ports.items()))


def child(node, port):
    return dict(node.children)[port]


def sample_trees(H):
    mom = _n(H, "k2_momentum", {"lookback": 20, "sign": 1})
    score = _n(H, "k2_condition_combiner", {"mode": 0},
               c0=_n(H, "k2_momentum", {"lookback": 10, "sign": 1}),
               c1=_n(H, "k2_ma_cross", {"fast": 4, "gap": 10, "sign": 1}))
    funding = _n(H, "k2_condition_combiner", {"mode": 1},
                 c0=_n(H, "k2_funding_level", {"sign": -1}),
                 c1=_n(H, "k2_volume_surge", {"window": 20, "sign": 1}))
    return {
        "momentum_topk": _n(
            H, "k2_sizing_topk", {"k": 2, "mode": 0}, score=mom,
            entry=_n(H, "k2_entry_threshold", {"threshold": 0.0}, score=mom),
            exit=_n(H, "k2_exit_or", {},
                    signal=_n(H, "k2_exit_threshold", {"threshold": -1.0}, score=mom),
                    stop=_n(H, "k2_stop_fixed", {"pct": 0.1}),
                    hold=_n(H, "k2_holding_period", {"max_bars": 10}),
                    take_profit=_n(H, "k2_take_profit_fixed", {"pct": 0.2}))),
        "combo_atr": _n(
            H, "k2_sizing_topk", {"k": 3, "mode": 1}, score=score,
            entry=_n(H, "k2_entry_threshold", {"threshold": -0.5}, score=score),
            vol=_n(H, "k2_volatility", {"window": 20, "sign": 1}),
            exit=_n(H, "k2_exit_or", {},
                    stop=_n(H, "k2_stop_atr", {"mult": 2.0},
                            atr=_n(H, "k2_atr_pct", {"window": 15, "sign": 1})),
                    hold=_n(H, "k2_holding_period", {"max_bars": 5}))),
        "funding_or": _n(
            H, "k2_sizing_topk", {"k": 2, "mode": 0}, score=funding,
            entry=_n(H, "k2_entry_threshold", {"threshold": 0.0}, score=funding)),
    }


def _vector(tree, fields, cursor, view_cls=ArrayView):
    return weights_vector(tree, view_cls(fields, SYMBOLS, cursor))


def check_tightness(registry):
    """Declared warmup equals the largest lookback over each indicator's grid, and never less."""
    need = {}
    warmups = {}
    for module, _ in registry._modules.values():
        warmups[module.name] = module.warmup
    for node in registry.iter_nodes(Slot.INDICATOR):
        lookback = node.module.implementation.lookback(node.params)
        if lookback > node.module.warmup:
            return False
        need[node.module.name] = max(need.get(node.module.name, 0), lookback)
    return all(need[name] == warmups[name] for name in need)


def check_prefix_invariance(tree, view_cls=ArrayView, data=None):
    data = synthetic() if data is None else data
    days = len(next(iter(data.values())))
    try:
        for t in range(required_bars(tree), days, 7):
            full = _vector(tree, data, t, view_cls)
            prefix = {k: v[:t].copy() for k, v in data.items()}
            if not np.array_equal(full, _vector(tree, prefix, t, view_cls)):
                return False
    except ValueError:
        return False  # a value needed at the decision is missing from the prefix
    return True


def check_future_invariance(tree, view_cls=ArrayView, data=None):
    data = synthetic() if data is None else data
    days = len(next(iter(data.values())))
    rng = np.random.default_rng(11)
    try:
        for t in range(required_bars(tree), days, 7):
            base = _vector(tree, data, t, view_cls)
            changed = {k: np.concatenate([v[:t], v[t:] * 1.3 + rng.standard_normal(v[t:].shape)])
                       for k, v in data.items()}
            if not np.array_equal(base, _vector(tree, changed, t, view_cls)):
                return False
    except ValueError:
        return False
    return True


def check_selects_strongest(handles, name):
    mom = _n(handles, name, {"lookback": 20, "sign": 1})
    tree = _n(handles, "k2_sizing_topk", {"k": 1, "mode": 0}, score=mom,
              entry=_n(handles, "k2_entry_threshold", {"threshold": -2.0}, score=mom))
    weights = _vector(tree, trend(), 60)
    return int(np.argmax(weights)) == len(SYMBOLS) - 1 and weights[-1] == 1.0


class ShortWarmupMomentum(Momentum):
    """Mutant: declares one bar too little warmup for its 61-bar lookback."""

    name = "k2_momentum_short"
    warmup = 60


class FlippedMomentum(Momentum):
    """Mutant: sign flipped after the declared sign parameter."""

    name = "k2_momentum_flipped"

    def evaluate(self, view, params, inputs):
        return -super().evaluate(view, params, inputs)


class LeakyArrayView(ArrayView):
    """Mutant view: off-by-one slice that includes the decision row itself."""

    def history(self, field, bars):
        return np.array(self.fields[field][self.cursor - bars + 1:self.cursor + 1], copy=True)


def _digests():
    return {name: sha256((HERE / name).read_bytes()).hexdigest() for name in EXISTING}


class SetupMixin:
    @classmethod
    def setUpClass(cls):
        cls.registry, cls.H = build_registry()
        cls.trees = sample_trees(cls.H)


class IndicatorTests(SetupMixin, unittest.TestCase):
    def test_warmup_is_tight_and_one_less_is_rejected(self):
        self.assertTrue(check_tightness(self.registry))
        data = synthetic()
        for node in self.registry.iter_nodes(Slot.INDICATOR):
            impl = node.module.implementation
            if impl.lookback(node.params) != node.module.warmup:
                continue
            fields = {f: data[f] for f in node.module.requires_fields}
            with self.assertRaises(ValueError):
                impl.evaluate(ArrayView(fields, SYMBOLS, node.module.warmup - 1), node.params, {})
            impl.evaluate(ArrayView(fields, SYMBOLS, node.module.warmup), node.params, {})

    def test_known_values(self):
        close = trend(days=30)["close"]
        view = ArrayView({"close": close}, SYMBOLS, 25)
        mom = Momentum().evaluate(view, {"lookback": 10, "sign": 1}, {})
        np.testing.assert_allclose(mom, close[24] / close[14] - 1)
        flipped = Momentum().evaluate(view, {"lookback": 10, "sign": -1}, {})
        np.testing.assert_allclose(flipped, -mom)
        rising = np.arange(1.0, 40.0)[:, None] * np.ones((1, 2))
        rsi = RSI().evaluate(ArrayView({"close": rising}, ("a", "b"), 30),
                             {"window": 10, "sign": 1}, {})
        np.testing.assert_allclose(rsi, 100.0)
        funding = np.arange(10.0)[:, None] * np.ones((1, 2))
        level = FundingLevel().evaluate(ArrayView({"funding": funding}, ("a", "b"), 5),
                                        {"sign": 1}, {})
        np.testing.assert_allclose(level, 4.0)  # rows strictly before the cursor
        volume = np.ones((12, 2))
        surge = VolumeSurge().evaluate(ArrayView({"volume": volume}, ("a", "b"), 11),
                                       {"window": 10, "sign": 1}, {})
        np.testing.assert_allclose(surge, 0.0)


class CompositionTests(SetupMixin, unittest.TestCase):
    def test_condition_combiner_modes(self):
        impl = ConditionCombiner()
        a, b = np.array([1.0, 2.0, 3.0, 4.0]), np.array([4.0, 3.0, 2.0, 1.0])
        za, zb = crosssec_z(a), crosssec_z(b)
        inputs = {"c0": a, "c1": b}
        np.testing.assert_allclose(impl.evaluate(None, {"mode": 0}, inputs), np.minimum(za, zb))
        np.testing.assert_allclose(impl.evaluate(None, {"mode": 1}, inputs), np.maximum(za, zb))
        weights = {"mode": 2, "w0": 1.0, "w1": 0.5, "w2": 0.0, "w3": 0.0}
        weighted = impl.evaluate(None, weights, inputs)
        np.testing.assert_allclose(weighted, (za + 0.5 * zb) / 1.5)

    def test_exit_or_fires_on_any_present_proposal(self):
        out = self.H["k2_exit_or"].implementation.evaluate(
            None, {}, {"stop": np.array([True, False]), "hold": np.array([False, False])})
        np.testing.assert_array_equal(out, [True, False])

    def test_top_k_sizing_is_long_only_and_sums_to_one(self):
        out = TopKSizing().evaluate(None, {"k": 2, "mode": 0},
                                    {"score": np.array([0.1, 0.9, 0.5, -0.2, 0.7]),
                                     "entry": np.ones(5, bool)})
        np.testing.assert_allclose(out, [0.0, 0.5, 0.0, 0.0, 0.5])

    def test_inverse_vol_prefers_low_vol(self):
        out = TopKSizing().evaluate(None, {"k": 2, "mode": 1},
                                    {"score": np.array([1.0, 0.9, 0.0]), "entry": np.ones(3, bool),
                                     "vol": np.array([0.02, 0.01, 0.5])})
        self.assertGreater(out[1], out[0])
        self.assertEqual(out[2], 0.0)


class PortTests(SetupMixin, unittest.TestCase):
    def test_undeclared_and_missing_ports_are_rejected(self):
        mom = _n(self.H, "k2_momentum", {"lookback": 20, "sign": 1})
        with self.assertRaises(ValueError):
            _n(self.H, "k2_momentum", {"lookback": 20, "sign": 1}, c0=mom)
        with self.assertRaises(ValueError):
            _n(self.H, "k2_entry_threshold", {"threshold": 0.0})
        with self.assertRaises(ValueError):
            _n(self.H, "k2_sizing_topk", {"k": 2, "mode": 1}, score=mom,
               entry=_n(self.H, "k2_entry_threshold", {"threshold": 0.0}, score=mom))
        with self.assertRaises(ValueError):
            _n(self.H, "k2_exit_or", {})
        with self.assertRaises(ValueError):
            _n(self.H, "k2_condition_combiner", {"mode": 0})

    def test_root_must_be_sizing(self):
        mom = _n(self.H, "k2_momentum", {"lookback": 20, "sign": 1})
        with self.assertRaises(ValueError):
            to_weights(mom, ArrayView(synthetic(), SYMBOLS, 80))


class CausalityTests(SetupMixin, unittest.TestCase):
    def test_prefix_and_future_invariance_for_every_sample_tree(self):
        for name, tree in self.trees.items():
            with self.subTest(tree=name):
                validate_tree(tree)
                self.assertTrue(check_prefix_invariance(tree))
                self.assertTrue(check_future_invariance(tree))

    def test_stateful_tape_is_prefix_invariant(self):
        data = synthetic()
        tree = self.trees["momentum_topk"]
        full = run_tape(tree, data, SYMBOLS, range(required_bars(tree), 160))
        cut = 120
        prefix = {k: v[:cut].copy() for k, v in data.items()}
        part = run_tape(tree, prefix, SYMBOLS, range(required_bars(tree), cut))
        np.testing.assert_array_equal(full[: len(part)], part)

    def test_stacked_warmup_and_insufficient_history(self):
        stop = child(child(self.trees["combo_atr"], "exit"), "stop")
        self.assertEqual(stop.module.name, "k2_stop_atr")
        self.assertEqual(required_bars(stop), 1 + 31)
        atr = child(stop, "atr")
        fields = {f: synthetic()[f] for f in ("high", "low", "close")}
        with self.assertRaises(ValueError):
            evaluate_node(atr, ArrayView(fields, SYMBOLS, 15), PositionState.flat(6))
        evaluate_node(atr, ArrayView(fields, SYMBOLS, 16), PositionState.flat(6))


class ExecutorTests(SetupMixin, unittest.TestCase):
    def test_to_weights_is_long_only_and_unlevered(self):
        for name, tree in self.trees.items():
            with self.subTest(tree=name):
                target = to_weights(tree, ArrayView(synthetic(), SYMBOLS, 100))
                self.assertIsInstance(target, PositionTarget)
                self.assertTrue(all(w > 0 for w in target.weights.values()))
                self.assertLessEqual(target.gross, 1 + 1e-12)

    def test_stop_exits_held_names_when_reference_prices_are_far_away(self):
        held = PositionState(np.ones(6, bool), np.full(6, 200.0), np.zeros(6, int))
        target = to_weights(self.trees["momentum_topk"], ArrayView(trend(), SYMBOLS, 60), held)
        self.assertEqual(dict(target.weights), {})

    def test_advance_ages_kept_names_and_resets_dropped_ones(self):
        first = advance(PositionState.flat(3), [0.5, 0.5, 0.0], [10.0, 20.0, 30.0])
        second = advance(first, [0.5, 0.0, 0.5], [11.0, 21.0, 31.0])
        np.testing.assert_array_equal(second.held, [True, False, True])
        np.testing.assert_array_equal(second.held_bars, [1, 0, 0])
        np.testing.assert_allclose(second.entry_price, [10.0, np.nan, 31.0])

    def test_ablation_removes_one_edge_and_rejects_a_required_one(self):
        base = self.trees["momentum_topk"]
        no_stop = ablate(base, module_name="k2_stop_fixed")
        self.assertNotIn("stop", dict(child(no_stop, "exit").children))
        validate_tree(no_stop)
        self.assertNotEqual(no_stop.canonical_json(), base.canonical_json())
        with self.assertRaises(ValueError):
            to_weights(ablate(base, port="entry"), ArrayView(synthetic(), SYMBOLS, 100))

    def test_cell_identity_tracks_the_tree(self):
        scenario = Scenario("rmsre-synthetic/v1", 1.0, 1)
        digest = "b" * 64
        a = compute_cell_id(self.trees["momentum_topk"], digest, scenario)
        b = compute_cell_id(sample_trees(self.H)["momentum_topk"], digest, scenario)
        c = compute_cell_id(ablate(self.trees["momentum_topk"], module_name="k2_stop_fixed"),
                            digest, scenario)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)


class ExtensionTests(unittest.TestCase):
    def test_new_module_needs_no_edit_to_existing_files(self):
        before = _digests()
        extension = import_module("k2_extension_example")
        registry, handles = build_registry(extra=(extension.RangePosition(),))
        self.assertEqual(before, _digests())
        names = {node.module.name for node in registry.iter_nodes(Slot.INDICATOR)}
        self.assertIn("k2_range_position", names)
        node = make_node(handles["k2_range_position"], {"window": 10, "sign": 1})
        self.assertEqual(node.module.warmup, 20)
        out = evaluate_node(node, ArrayView(synthetic(), SYMBOLS, 50), PositionState.flat(6))
        self.assertEqual(out.shape, (6,))


class MutationTests(SetupMixin, unittest.TestCase):
    """Each mutant must be caught by the matching check; the real modules must pass."""

    def test_real_modules_pass_the_sign_and_warmup_checks(self):
        self.assertTrue(check_selects_strongest(self.H, "k2_momentum"))
        self.assertTrue(check_tightness(self.registry))

    def test_sign_flip_is_detected(self):
        _, handles = build_registry(extra=(FlippedMomentum(),))
        self.assertFalse(check_selects_strongest(handles, "k2_momentum_flipped"))

    def test_lookahead_injection_is_detected(self):
        for name, tree in self.trees.items():
            with self.subTest(tree=name):
                self.assertTrue(check_future_invariance(tree))
                self.assertFalse(check_future_invariance(tree, view_cls=LeakyArrayView))
                self.assertFalse(check_prefix_invariance(tree, view_cls=LeakyArrayView))

    def test_off_by_one_warmup_is_detected(self):
        registry, handles = build_registry(extra=(ShortWarmupMomentum(),))
        self.assertFalse(check_tightness(registry))
        node = make_node(handles["k2_momentum_short"], {"lookback": 60, "sign": 1})
        with self.assertRaises(ValueError):
            evaluate_node(node, ArrayView(synthetic(), SYMBOLS, 60), PositionState.flat(6))


if __name__ == "__main__":
    unittest.main(verbosity=2)
