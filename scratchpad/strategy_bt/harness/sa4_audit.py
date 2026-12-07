"""Synthetic-only independent audit. Run from the harness with Python -B."""
import ast
from contextlib import ExitStack
from hashlib import sha256
import io
from itertools import product
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DATA = ROOT / "trading_data"
OUTPUT = DATA / "sa4_audit_final_20261207.json"
if Path.cwd() != HERE or os.environ.get("TRADING_DATA_DIR") != str(DATA):
    raise SystemExit("SA4 directory or data root mismatch")


def block_market_io(event, args):
    if event != "open" or not isinstance(args[0], (str, bytes)):
        return
    path = Path(os.fsdecode(args[0])).resolve()
    if path != OUTPUT.resolve() and path.is_relative_to(DATA.resolve()):
        raise AssertionError(f"SA4 unexpected data open: {path.name}")


sys.addaudithook(block_market_io)
import ba2_test_fx2_regressions as fx
import ba2_test_causality as fx_causal
import ba2_test_mutation_determinism as fx_det
import ba2_test_survivorship_pit as fx_pit
import ba2_eval as ev
import ba2_loaders as ld
import ba2_registry as reg
import ba2_adapters as adapt
import ba2_smoke_run as smoke
import ba2_plugins_coin as coin
import ba1_panel
import ba3_engine
import ba3_run


def synth_coin(mode="with_delisted", **kwargs):
    return ld.make_synthetic_coin_panel(n_days=420, n_survivors=12, n_delisted=2,
                                        seed=1, mode=mode, **kwargs)


def synth_us(mode="survivor_only"):
    assert mode == "survivor_only"
    return fx._make_synthetic_us_panel(seed=13)


def synth_worker(task):
    with patch.object(fx_det, "load_coin_universe", synth_coin), patch.object(
        fx_det, "load_us_etf_universe", synth_us
    ), patch.object(fx_det, "_eval_worker_task", ORIGINAL_WORKER):
        return ORIGINAL_WORKER(task)


ORIGINAL_WORKER = fx_det._eval_worker_task


def suite(modules, excluded=()):
    loader = unittest.TestLoader()
    tests = unittest.TestSuite(
        case for module in modules for group in loader.loadTestsFromModule(module)
        for case in group if case._testMethodName not in excluded
    )
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output).run(tests)
    return {
        "run": result.testsRun,
        "failed": {case.id(): trace for case, trace in result.failures + result.errors},
    }


EXCLUDED = ("test_real_loaders_survivor_vs_delisted_and_cutoffs",
            "test_B3_preload_coin_boundary_guard_blocks_before_deserializing_prices")


def fx_suite(full=False):
    with ExitStack() as stack:
        if full:
            for module in (fx_causal, fx_det, fx_pit):
                stack.enter_context(patch.object(module, "load_coin_universe", synth_coin))
                stack.enter_context(patch.object(module, "load_us_etf_universe", synth_us))
            stack.enter_context(patch.object(fx_det, "_eval_worker_task", synth_worker))
            stack.enter_context(patch.object(fx_causal, "load_coin_universe", lambda *args, **kwargs: ld.make_synthetic_coin_panel(
                n_days=950, n_survivors=12, n_delisted=2, seed=19)))
            stack.enter_context(patch.object(fx_causal, "load_us_etf_universe", lambda *_: fx._make_synthetic_us_panel(2800, 13)))
        return suite((fx, fx_causal, fx_det, fx_pit) if full else (fx,), EXCLUDED)


def mutate(module, original, replacement):
    source = Path(module.__file__).read_text()
    assert source.count(original) == 1, original
    tree = ast.parse(source)
    line = source[:source.index(original)].count("\n") + 1
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.lineno <= line <= n.end_lineno)
    changed = ast.parse(source.replace(original, replacement))
    node = next(n for n in changed.body if isinstance(n, ast.FunctionDef) and n.name == fn.name)
    namespace = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), module.__file__, "exec"), vars(module), namespace)
    return fn.name, namespace[fn.name]


def mutations():
    specs = [
        ("funding_sign", ev, "cash -= float(pay_intra.sum())", "cash += float(pay_intra.sum())"),
        ("cash_fee", ev, "cash -= float(delta.sum()) + traded * fee", "cash -= float(delta.sum())"),
        ("haircut_sign", ev, "1.0 - haircut * float(np.sign(qty[col]))", "1.0 + haircut * float(np.sign(qty[col]))"),
        ("centered_pit", ld, "q_clean.rolling(window, min_periods=", "q_clean.rolling(window, center=True, min_periods="),
        ("timestamp_seconds", ld, 'index_ms = dates.as_unit("ms").asi8.copy()', 'index_ms = dates.as_unit("s").asi8.copy()'),
        ("skip_open_bankruptcy", ev, "(qty[alive] * op).sum(axis=1)\n        open_fail = ~np.isfinite(nav_open) | (nav_open <= 0.0)\n        if open_fail.any():", "(qty[alive] * op).sum(axis=1)\n        open_fail = np.zeros_like(nav_open, dtype=bool)\n        if open_fail.any():"),
        ("midpoint_loss", ev, "nav[-1] / nav[mid] - 1.0", "nav[-1] / nav[mid + 1] - 1.0"),
        ("drop_forced_turnover", ev, "turnover += notional / nav_pre_delist", "turnover += 0"),
        ("ignore_net_p", smoke, "and holm_net[idx] <= 0.05", "and True"),
        ("ignore_stress", smoke, "and stress_ok", "and True"),
        ("ignore_cell_identity", ev, "if cell.cell_id != canonical.cell_id or cell.pair_key != canonical.pair_key:", "if False:"),
        ("full_sample_dispersion", coin, "pd.Series(disp).rolling(60, min_periods=30).quantile(disp_q).to_numpy(dtype=float)", "np.full(len(disp), np.nanquantile(disp, disp_q))"),
    ]
    out = {}
    for label, mod, old, new in specs:
        try:
            name, mutant = mutate(mod, old, new)
            with patch.object(mod, name, mutant):
                outcome = fx_suite()
            out[label] = {"detected_by": list(outcome["failed"]), "tests": outcome["run"]}
        except (AssertionError, StopIteration) as exc:
            out[label] = {"injection_error": str(exc)}
    return out


def cell(spec, panel):
    return reg.make_cell_spec(market=spec.market, plugin=spec.name, params=spec.default_params,
                              universe_mode=panel.mode, min_qvol_usd=getattr(panel, "min_qvol_usd", 0.))


def causality():
    results = {}
    for spec in reg.list_plugins():
        counts = {"parameter_sets": 0, "comparisons": 0, "nonzero": 0, "mismatches": []}
        names = tuple(spec.axes)
        for seed in (19, 104):
            panel = (ld.make_synthetic_coin_panel(n_days=360, n_survivors=14, n_delisted=2, seed=seed)
                     if spec.market == "coin" else fx._make_synthetic_us_panel(680, seed))
            cuts = np.unique(np.linspace(spec.warmup, panel.n_complete - 4, 9, dtype=int))
            prefixes = [ld.slice_panel_prefix(panel, int(d)) for d in cuts]
            for values in product(*(spec.axes[k] for k in names)):
                params = dict(zip(names, values))
                full = spec.weights_fn(panel, cuts, params)
                counts["parameter_sets"] += 1
                for d, truncated, expected in zip(cuts, prefixes, full):
                    actual = spec.weights_fn(truncated, np.asarray([d]), params)[0]
                    counts["comparisons"] += 1
                    counts["nonzero"] += int(bool(np.any(expected)))
                    if not np.allclose(actual, expected, atol=1e-12, rtol=0):
                        counts["mismatches"].append({"day": int(d), "seed": seed, "params": params})
        results[spec.name] = counts
    return results


def boundary():
    path, meta = DATA / "sa4_in_memory.npz", DATA / "sa4_in_memory.json"
    end = int(pd.Timestamp("2023-11-06", tz="UTC").asm8.astype("datetime64[ms]").astype(int))
    def trial(close, idx, *, stamp=end, digest_ok=True, indexed=True):
        stream = io.BytesIO()
        np.savez(stream, **({"closes": close} if close is not None else {}),
                 index_ms=np.array(idx, dtype="int64"))
        blob = stream.getvalue()
        with patch.object(Path, "is_file", return_value=True), patch.object(
            Path, "read_text", return_value=json.dumps({"last_open_ms": stamp})
        ), patch.object(Path, "read_bytes", autospec=True, side_effect=lambda p: blob if p == path else b"{}"):
            try:
                ld.verify_npz_boundary_pre_load(npz_path=path, meta_path=meta,
                    expected_sha=sha256(blob).hexdigest() if digest_ok else "0"*64,
                    expected_size=len(blob), expected_rows=3,
                    index_members=("index_ms.npy",) if indexed else ())
                return "accepted"
            except ValueError as exc:
                return str(exc)
    closes = np.ones((3, 2))
    return {
        "configured_cutoff": ld.COIN_TRAIN_CUTOFF_MS,
        "expected_cutoff": int(end),
        "valid": trial(closes, [end-2, end-1, end]),
        "future_index": trial(closes, [end-2, end-1, end+86400000]),
        "sealed_meta": trial(closes, [end-2, end-1, end], stamp=1780272000000),
        "tampered_digest": trial(closes, [end-2, end-1, end], digest_ok=False),
        "missing_prices": trial(None, [end-2, end-1, end]),
        "short_index": trial(closes, [end]),
        "unordered_index": trial(closes, [end, end-2, end-2]),
    }


def interfaces():
    panels = {"coin": synth_coin(), "us_etf": synth_us()}
    results = {}
    for spec in reg.list_plugins():
        panel = panels[spec.market]
        cfg = cell(spec, panel)
        is_coin = spec.market == "coin"
        compat = adapt.ba2_coin_panel_to_ba1_panel(panel) if is_coin else adapt.ba2_us_panel_to_ba1_panel(panel)
        native_spot_present = "spot_close" in compat.values
        if is_coin:
            compat.values["spot_close"] = np.vstack((panel.spot_closes, panel.spot_closes[-1]))
        try:
            days, weights = ba1_panel.registered_targets(compat, spec, cfg.params, cfg.min_qvol_usd)
            expected = spec.weights_fn(panel, days, cfg.params)
            ba1 = {"rows": len(days), "different_rows": int(np.any(abs(weights-expected) > 1e-12, axis=1).sum())}
        except (ValueError, AttributeError, KeyError) as exc:
            ba1 = str(exc)
        arrays = adapt.ba2_coin_panel_to_ba3_arrays(panel) if is_coin else adapt.ba2_us_panel_to_ba3_arrays(panel)
        arrays["symbols"] = tuple(arrays["symbols"])
        try:
            engine = ba3_engine.Panel(market=spec.market, min_qvol_usd=cfg.min_qvol_usd,
                                      haircut=0., **arrays)
            ba3_run.registered_execution(engine, panel, cfg.to_dict())
            ba3 = "accepted"
        except (ValueError, AttributeError, KeyError) as exc:
            ba3 = str(exc)
        results[spec.name] = {"ba1": ba1, "ba3": ba3, "adapter_has_spot_close": native_spot_present}
    return results


def main():
    results = {"baseline": fx_suite(full=True), "boundary": boundary(), "interfaces": interfaces(),
               "mutations": mutations(), "causality": causality(), "cells_counted_in_denominator": 0}
    from research_paths import create_exclusive_data_file
    with os.fdopen(create_exclusive_data_file(OUTPUT), "w") as handle:
        json.dump(results, handle, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
