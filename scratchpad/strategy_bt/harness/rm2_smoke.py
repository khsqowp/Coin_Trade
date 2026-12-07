"""Deterministic synthetic-only RM2 validation and evidence export."""
from hashlib import sha256
import inspect
import io
from unittest.mock import patch
import json
from pathlib import Path
import unittest

import numpy as np

import rm2_funnel as funnel
from rm2_null import NullResult, auto_block_length, bootstrap_mean_null, circular_timing_p, tape_digest

N = 10_000
K = 16
ALPHA = 0.05
PATHS = 1999
REPS = 100
SEED = 20261207
STRONG = 8
WEAK = 8
IDS = tuple(f"cell-{i:05d}" for i in range(N))


def ar(rng, size, rho=0.4):
    x = rng.standard_normal(size)
    for day in range(1, size[-1]):
        x[..., day] = rho * x[..., day - 1] + np.sqrt(1 - rho**2) * x[..., day]
    return x


def close_to_open_signal(features):
    return np.r_[0, np.sign(features[:-1])]


def select(discovery):
    effects = discovery.mean(axis=1)
    # Synthetic adjacent parameter pairs. Each neighbor must retain half the effect.
    neighbor = effects[np.arange(N) ^ 1]
    plateau = ((effects > 0) & (neighbor >= 0.5 * effects)).astype(float)
    return funnel.screen(dict(zip(IDS, effects)), dict(zip(IDS, plateau)),
                         limit=K, minimum=0.0005)


def score_row(x):
    return dict(market="coin", start="confirm-start", end="confirm-end",
                return_calendar_id="confirm", daily_returns=x)


def calibration_row(x):
    return dict(score_row(x), start="discovery-start", end="discovery-end",
                return_calendar_id="discovery")


def null_pair(x, seed):
    return tuple(bootstrap_mean_null(x, paths=PATHS, seed=seed + offset, method=method)
                 for offset, method in enumerate(("stationary", "fixed")))


def wilson(hits, total):
    z = 1.959963984540054
    rate = hits / total
    d = 1 + z*z/total
    mid = (rate + z*z/(2*total))/d
    radius = z*np.sqrt(rate*(1-rate)/total + z*z/(4*total**2))/d
    return dict(hits=hits, total=total, rate=rate,
                wilson95=[max(0.0, mid-radius), min(1.0, mid+radius)])


def confirm_slice(rng, roster, mixed):
    shared = {}
    rows, nulls = {}, {}
    for cid in roster:
        idx = int(cid.split("-")[1])
        key = idx // 2
        if key not in shared:
            shared[key] = ar(rng, (256,))
        effect = (0.005 if idx < STRONG else 0.002) if mixed and idx < STRONG + WEAK else 0
        values = effect + 0.01 * (0.93 * shared[key]
                                  + np.sqrt(1 - 0.93**2) * rng.standard_normal(256))
        rows[cid] = score_row(values)
        nulls[cid] = null_pair(values, int(rng.integers(2**32)))
    return nulls, rows


def simulate(mixed, seed):
    rng = np.random.default_rng(seed)
    counts = dict(selected=0, noise_tested=0, false_positives=0, families_with_fp=0,
                  strong_selected=0, weak_selected=0, strong_pass=0, weak_pass=0,
                  bonf_pass=0, holm_pass=0, dsr_pass=0, all_pass=0, reduced_neff=0)
    for _ in range(REPS):
        # Matched adjacent knobs share noise but each candidate is counted.
        base = ar(rng, (N // 2, 256))
        discovery = 0.01 * (0.93 * np.repeat(base, 2, axis=0)
                            + np.sqrt(1 - 0.93**2) * rng.standard_normal((N, 256)))
        if mixed:
            discovery[:STRONG] += 0.005
            discovery[STRONG:STRONG + WEAK] += 0.002
        roster = select(discovery)
        counts["selected"] += len(roster)
        if not roster:
            continue
        family = funnel.TrialFamily(roster, N, False, ALPHA)
        calibration = {cid: calibration_row(discovery[int(cid.split("-")[1])]) for cid in roster}
        # Each draw models a distinct time window and symbol block with independent
        # innovations. Within each block, adjacent cells retain shared shocks.
        primary = confirm_slice(rng, roster, mixed)
        replication = confirm_slice(rng, roster, mixed)
        result = funnel.replicated_confirmation(family, calibration, primary, replication)
        first, second = result["primary"], result["replication"]
        counts["reduced_neff"] += first["effective_trials"] < len(roster)
        failures = 0
        for cid, passed in result["passed"].items():
            one, two = first["scores"][cid], second["scores"][cid]
            idx = int(cid.split("-")[1])
            counts["bonf_pass"] += max(one["bonferroni"], two["bonferroni"]) <= ALPHA
            counts["holm_pass"] += max(one["holm"], two["holm"]) <= ALPHA
            counts["dsr_pass"] += min(one["dsr"], two["dsr"]) >= 1 - ALPHA
            counts["all_pass"] += passed
            if mixed and idx < STRONG + WEAK:
                group = "strong" if idx < STRONG else "weak"
                counts[group + "_selected"] += 1
                counts[group + "_pass"] += passed
            else:
                counts["noise_tested"] += 1
                failures += passed
        counts["false_positives"] += failures
        counts["families_with_fp"] += failures > 0
    result = dict(counts=counts, fwer=wilson(counts["families_with_fp"], REPS),
                  noise_pass_rate=wilson(counts["false_positives"], counts["noise_tested"]))
    if mixed:
        for group, number in (("strong", STRONG), ("weak", WEAK)):
            result[group + "_power"] = wilson(counts[group + "_pass"], REPS * number)
    return result


def compare_nulls(seed):
    rng = np.random.default_rng(seed)
    rows = []
    for effect in (0, 0.001):
        cases = []
        for _ in range(200):
            exposure = close_to_open_signal(ar(rng, (1095,)))
            returns = 0.01 * ar(rng, (1095,)) + effect * exposure
            pair = null_pair(exposure * returns, int(rng.integers(2**32)))
            cases.append([circular_timing_p(exposure, returns), pair[0].p, pair[1].p])
        values = np.array(cases)
        rows.append(dict(effect=effect, cases=len(cases), quantiles=[0.05, 0.5, 0.95],
                         p_quantiles=np.quantile(values, [0.05, 0.5, 0.95], axis=0).tolist(),
                         pass_at_05=(values <= ALPHA).sum(axis=0).tolist(),
                         agreement_at_05=((values[:, :1] <= ALPHA) == (values[:, 1:] <= ALPHA))
                         .mean(axis=0).tolist()))
    return rows


class ContractTests(unittest.TestCase):
    def test_resolution(self):
        self.assertEqual(funnel.resolution(658, 16), dict(full_paths=13159, effective_paths=319))
        self.assertEqual(funnel.resolution(10000, 16)["full_paths"], 199999)
        self.assertGreater(1 / 1095, ALPHA / 658)

    def test_missing_and_forged_evidence(self):
        rng = np.random.default_rng(3)
        values = ar(rng, (128,)) * 0.01 + 0.01
        good = null_pair(values, 34)
        family = funnel.TrialFamily(("a", "b"), 658, True)
        self.assertEqual(funnel.confirm(family, {"a": good}, {}, {})
                         ["cells_counted_in_denominator"], 658)
        family = funnel.TrialFamily(("a", "b"), 658, False)
        zero = NullResult(0, 0, PATHS, 5, "stationary")
        for evidence in ({"a": (zero, good[1])}, {"a": (good[0], good[0])},
                         {"a": (NullResult(1 / 20, 0, 19, 5, "stationary", tape_digest(values)), good[1])},
                         {"a": null_pair(values + 0.03, 34)}):
            result = funnel.confirm(family, evidence, {}, {"a": score_row(values)})
            self.assertEqual(result["cells_counted_in_denominator"], 2)
            self.assertEqual(result["scores"]["a"]["p"], 1.0)
            self.assertEqual(result["scores"]["b"]["p"], 1.0)
        with self.assertRaises(ValueError):
            funnel.confirm(family, {"outside": good}, {}, {})
        self.assertEqual(funnel.holdout_family(["b", "a"]).roster, ("a", "b"))

    def test_neff_does_not_release_raw_holm(self):
        values = ar(np.random.default_rng(42), (128,)) * 0.01 + 0.01
        family = funnel.TrialFamily(("a", "b"), 4, True)
        sample = {cid: calibration_row(values) for cid in "abcd"}
        evidence = tuple(NullResult(30 / 2000, 29, 1999, 5, method, tape_digest(values))
                         for method in ("stationary", "fixed"))
        result = funnel.confirm(family, {"a": evidence}, sample, {"a": score_row(values)})
        self.assertEqual(result["effective_trials"], 1)
        self.assertLessEqual(result["scores"]["a"]["effective_holm"], ALPHA)
        self.assertGreater(result["scores"]["a"]["holm"], ALPHA)
        self.assertFalse(result["scores"]["a"]["passed"])

    def test_dependence_seeds_and_path_budget(self):
        x = ar(np.random.default_rng(84), (1095,), 0.8)
        self.assertGreater(auto_block_length(x), auto_block_length(np.random.default_rng(84).normal(size=1095)))
        for method in ("stationary", "fixed"):
            options = dict(paths=13159, method=method, seed=91)
            result = bootstrap_mean_null(x + 2, **options)
            self.assertEqual(result, bootstrap_mean_null(x + 2, **options))
            self.assertEqual(result.p, 1 / 13160)
            self.assertEqual(bootstrap_mean_null(np.ones(30), **options).p, 1)

    def test_full_screen_resolution_is_attainable(self):
        x = 0.01 * ar(np.random.default_rng(82), (1095,), 0.4) + 0.01
        family = funnel.TrialFamily(("a",), N, True)
        paths = funnel.resolution(N, N)["full_paths"]
        pair = tuple(bootstrap_mean_null(x, paths=paths, seed=63, method=method)
                     for method in ("stationary", "fixed"))
        self.assertEqual([item.p for item in pair], [1 / 200000] * 2)
        result = funnel.confirm(family, {"a": pair}, {}, {"a": score_row(x)})
        self.assertTrue(result["scores"]["a"]["passed"])

    def test_replication_is_required(self):
        x = 0.01 * ar(np.random.default_rng(17), (128,)) + 0.01
        family = funnel.TrialFamily(("a",), N, False)
        valid = ({"a": null_pair(x, 71)}, {"a": score_row(x)})
        missing = ({}, {})
        result = funnel.replicated_confirmation(family, {}, valid, valid)
        self.assertTrue(result["passed"]["a"])
        self.assertEqual(result["cells_counted_in_denominator"], 1)
        for first, second in ((valid, missing), (missing, valid)):
            self.assertFalse(funnel.replicated_confirmation(family, {}, first, second)["passed"]["a"])

    def test_timing_reference_matches_enumeration(self):
        rng = np.random.default_rng(6)
        exposure, returns = ar(rng, (1095,)), ar(rng, (1095,))
        shifted = [np.roll(exposure, shift) @ returns for shift in range(len(exposure))]
        self.assertEqual(circular_timing_p(exposure, returns), np.mean(np.array(shifted) >= shifted[0]))
        self.assertEqual(circular_timing_p(np.ones(30), np.ones(30)), 1)

    def test_prefix_invariance_and_mutants(self):
        x = ar(np.random.default_rng(4), (128,))
        cutoff = 64
        altered = x.copy()
        altered[cutoff:] = -1e6
        base = close_to_open_signal(x)
        np.testing.assert_array_equal(base[:cutoff + 1], close_to_open_signal(altered)[:cutoff + 1])
        self.assertFalse(np.array_equal(np.sign(x)[:cutoff + 1], np.sign(altered)[:cutoff + 1]))
        panel = np.zeros((N, 32))
        panel[:2, :16] = 0.01
        panel[2:4, 16:] = 0.1
        selected = select(panel[:, :16])
        changed = panel.copy()
        changed[:, 16:] *= -1
        self.assertEqual(selected, select(changed[:, :16]))
        self.assertNotEqual(select(panel), selected)  # leaking confirmation into ranking
        self.assertNotEqual(select(changed), select(panel))


def mutation_checks():
    source = Path(funnel.__file__).read_text()
    mutants = (
        ("raw_denominator_dropped", "family.total if family.reuse_discovery else len(roster)",
         "len(roster)", "test_missing_and_forged_evidence"),
        ("effective_holm_promoted", "passed=holm <=", "passed=eff_holm <=",
         "test_neff_does_not_release_raw_holm"),
        ("tape_binding_removed", " and result.tape_sha256 == digest", "",
         "test_missing_and_forged_evidence"),
        ("method_binding_removed", "result.method == method and ", "",
         "test_missing_and_forged_evidence"),
        ("replication_optional", '["passed"] and second', '["passed"] or second',
         "test_replication_is_required"),
        ("minimum_paths_removed", "result.paths >= minimum_paths",
         "result.paths > 0", "test_missing_and_forged_evidence"),
    )
    caught = {}
    for name, old, new, test in mutants:
        if source.count(old) != 1:
            raise AssertionError(name)
        namespace = dict(vars(funnel))
        exec(compile(source.replace(old, new), str(funnel.__file__), "exec"), namespace)
        with patch.multiple(funnel, confirm=namespace["confirm"],
                            replicated_confirmation=namespace["replicated_confirmation"]):
            result = unittest.TextTestRunner(stream=io.StringIO()).run(ContractTests(test))
        caught[name] = len(result.failures) == 1 and not result.errors
    if not all(caught.values()):
        raise AssertionError(caught)
    return caught


def run():
    import os
    import sys

    # Only the fixed synthetic JSON is opened. Bytecode writes are disabled by -B.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
    from research_paths import create_exclusive_data_file, require_trading_data_dir, require_within_trading_data

    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    out = require_within_trading_data(root / "cache" / "rm2_smoke_replicated_20261207.json")
    contracts = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(ContractTests))
    if not contracts.wasSuccessful():
        raise SystemExit(1)
    data = dict(seed=SEED, reps=REPS, synthetic_cells_per_family=N,
                cells_counted_in_denominator=0, frozen_limit=K, paths_per_method=PATHS,
                alpha=ALPHA, contract_tests=contracts.testsRun, mutations=mutation_checks(),
                hashes={module: sha256(Path(inspect.getfile(sys.modules[module])).read_bytes()).hexdigest()
                        for module in ("__main__", "rm2_null", "rm2_funnel", "ba6_effective_trials")},
                comparison_columns=["circular_timing", "stationary", "fixed"],
                comparison=compare_nulls(SEED), mixed=simulate(True, SEED+101),
                all_noise=simulate(False, SEED+102))
    data["synthetic_gates"] = {
        "mixed_observed_fwer_at_most_nominal": data["mixed"]["fwer"]["rate"] <= ALPHA,
        "all_noise_observed_fwer_at_most_nominal": data["all_noise"]["fwer"]["rate"] <= ALPHA,
        "strong_signal_power_at_least_80pct": data["mixed"]["strong_power"]["rate"] >= 0.8,
        "null_methods_agreement_at_least_90pct": min(data["comparison"][0]["agreement_at_05"]) >= 0.9,
    }
    payload = json.dumps(data, indent=2, allow_nan=False) + "\n"
    with os.fdopen(create_exclusive_data_file(out), "w") as handle:
        handle.write(payload)
    print(payload)
    if not all(data["synthetic_gates"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    run()
