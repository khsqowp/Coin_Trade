"""Synthetic-only freeze review of BA1, BA2 and BA3."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

import sa3_verify as fixtures
import sa6_audit as benchmarks
import ba2_eval
import ba2_loaders
import ba2_registry
import ba2_smoke_run
import ba2_test_fx6_regressions
import FX5_test


def gate_counts(rows):
    denominator = ba2_smoke_run.apply_batch_post_processing(rows)
    result = dict(denominator=denominator)
    for market in ("coin", "us_etf"):
        selected = [r["post_processing"] for r in rows if r["market"] == market]
        result[market] = dict(cells=len(selected), **{
            key: sum(rec[key] for rec in selected)
            for key in ("null_resolution_pass", "null_pass", "passes_adjusted_gate")
        })
    return result


def grid():
    rows = []
    sizes = Counter()
    for plugin in ba2_registry.list_plugins():
        stop, final_bar = (1095, 1095) if plugin.market == "coin" else (3398, 3399)
        for params in plugin.iter_param_dicts():
            days = np.arange(plugin.warmup, stop, plugin.step_fn(params))
            info = ba2_eval.compute_circular_null_resolution(
                days, final_bar=final_bar, lag=1, n_shifts=1000
            )
            floor = info["min_achievable_p"]
            assert floor == 1 / min(1001, int(final_bar - 1 - days[0]))
            sizes[plugin.name] += 1
            rows.append(dict(
                market=plugin.market, status="OK", counts_in_denominator=True,
                universe_mode="with_delisted" if plugin.market == "coin" else "survivor_only",
                metrics=dict(sharpe=3., n_obs=1000, skew=0., ex_kurt=0., max_year_log_share=.45),
                benchmarks=dict(beats_static_benchmark=True),
                oos_checks=dict(time_oos_pass=True, symbol_oos_pass=True, concentration_pass=True),
                stress_retention=dict(stress_pass=True),
                null_stats=dict(info, n_shifts=info["n_shifts_evaluated"], null_skipped=False,
                                emp_p_sharpe=floor, emp_p_net=floor),
            ))
    assert len(rows) == 658
    assert Counter(row["market"] for row in rows) == {"coin": 462, "us_etf": 196}
    singles = [deepcopy(row) for row in rows]
    for row in singles:
        assert ba2_smoke_run.apply_batch_post_processing([row]) == 1
    counts = {}
    for market in ("coin", "us_etf"):
        subset = [r["post_processing"] for r in singles if r["market"] == market]
        counts[market] = {key: sum(rec[key] for rec in subset)
                          for key in ("null_resolution_pass", "null_pass", "passes_adjusted_gate")}
    global_counts = gate_counts(deepcopy(rows))
    market_counts = {m: gate_counts(deepcopy([r for r in rows if r["market"] == m]))
                     for m in ("coin", "us_etf")}
    for row in rows:
        row["null_stats"].update(emp_p_net=0., emp_p_sharpe=0.)
    forged = gate_counts(rows)
    return dict(plugin_sizes=sizes, single_cell=counts, global_batch=global_counts,
                market_batches=market_counts, forged_below_floor=forged,
                theoretical_minimum_holm=658 / 1001)


class TracedReader:
    def __init__(self, base):
        self.base = base
        self.intervals = []

    def __getattr__(self, key):
        return getattr(self.base, key)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.base.close()

    def read(self, size=-1):
        start = self.tell()
        data = self.base.read(size)
        self.intervals.append((start, start + len(data)))
        return data


def boundary(work, label, last, comment):
    path = work / f"sa7_{label}.npz"
    meta = work / f"sa7_{label}.json"
    end = ba2_loaders.COIN_TRAIN_CUTOFF_MS
    dates = np.array([end - 86400000, end, last], dtype=np.int64)
    np.savez(path, closes=np.ones((3, 16000)), index_ms=dates)
    if comment:
        with ZipFile(path, "a") as archive:
            archive.comment = b"sa7 synthetic ZIP comment"
    with ZipFile(path) as archive:
        price = archive.getinfo("closes.npy")
    raw = path.read_bytes()
    lengths = struct.unpack_from("<HH", raw, price.header_offset + 26)
    start = price.header_offset + 30 + sum(lengths)
    stop = start + price.compress_size
    meta.write_bytes(json.dumps({"last_open_ms": end}).encode() + b"\r\n")
    real_open = Path.open
    readers = []

    def track(candidate, *args, **kwargs):
        if candidate.resolve() != path.resolve():
            return real_open(candidate, *args, **kwargs)
        reader = TracedReader(real_open(candidate, "rb", buffering=0))
        readers.append(reader)
        return reader

    with patch.object(Path, "open", track), patch.object(np, "load", wraps=np.load) as loads:
        try:
            ba2_loaders.verify_and_capture_npz(
                npz_path=path, meta_path=meta, expected_size=len(raw),
                expected_sha=sha256(raw).hexdigest(),
            )
        except ValueError as error:
            message = str(error)
        else:
            raise AssertionError("accepted synthetic holdout")
    assert len(readers) == 1 and loads.call_count == 0
    ranges = readers[0].intervals
    return dict(rejection=message, numpy_load_calls=loads.call_count, file_size=len(raw),
                bytes_returned=sum(hi-lo for lo, hi in ranges),
                price_bytes_returned=sum(max(0, min(hi, stop)-max(lo, start)) for lo, hi in ranges))


def main():
    root = fixtures.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    work = fixtures.require_within_trading_data(root / "cache/sa7_audit_final_20261207")
    inputs = fixtures.require_within_trading_data(root / "cache/ba1_inputs/sa7_audit_final_20261207")
    assert shutil.disk_usage(root).free >= 40 * 1024**3
    for path in (work, inputs):
        path.mkdir()
    modules = (FX5_test, ba2_test_fx6_regressions)
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in modules)
    tests = unittest.TextTestRunner(verbosity=2).run(suite)
    end = ba2_loaders.COIN_TRAIN_CUTOFF_MS
    sealed = ba2_loaders.SEALED_START_MS
    evidence = dict(
        grid=grid(),
        boundary={label: boundary(work, label, last, comment)
                  for label, last, comment in (
                      ("holdout_ms", end+1, False), ("sealed", sealed, False),
                      ("holdout_zip_comment", end+1, True), ("sealed_zip_comment", sealed, True),
                  )},
        reported_regressions=dict(tests=tests.testsRun, failures=len(tests.failures),
                                  errors=len(tests.errors)),
        ba1_benchmark=benchmarks.ba1_benchmark(inputs),
        ba3_benchmark=benchmarks.benchmark(work),
        real_market_bytes=0, holdout_or_sealed_bytes=0, cells_counted_in_denominator=0, spend=0,
    )
    output = work / "sa7_audit.json"
    output.write_text(json.dumps(evidence, indent=2, allow_nan=False) + "\n")
    print(output, sha256(output.read_bytes()).hexdigest())
    return not tests.wasSuccessful()


if __name__ == "__main__":
    sys.exit(main())
