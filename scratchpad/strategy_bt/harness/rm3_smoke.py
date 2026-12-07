"""Small offline persistence and fault-injection smoke."""
import os
from pathlib import Path
import unittest

import rm3_test
from rm3_registry import (Registry, canonical, create_exclusive_data_file, data_path,
                          require_trading_data_dir)
from rm3_test import B, catalog, identity, mutations
from rm3_registry import Component

OUTPUT = Path("cache/rm3_smoke_20261207.json")
SNAPSHOT = Path("cache/rm3_snapshot_20261207.parquet")


def smoke():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    output = data_path(OUTPUT, ".json")
    if output.exists():
        raise FileExistsError(output)
    suite = unittest.defaultTestLoader.loadTestsFromModule(rm3_test)
    tests = unittest.TextTestRunner(verbosity=2).run(suite)
    faults = mutations()
    if not tests.wasSuccessful() or not all(faults.values()):
        raise RuntimeError("RM3 contract or fault injection failed")

    registry = catalog()
    before = registry.summary("demo")
    assert registry.mark_stale("benchmark", Component(B.name, "2")) == 4
    assert registry.next_range("demo", 1) == (5, 6)
    registry.bind_claim("demo", 5, identity(5))
    evidence = registry.snapshot(SNAPSHOT)
    restored = Registry.restore(SNAPSHOT)
    assert restored.results == registry.results
    assert restored.claims == registry.claims
    assert restored.positions == registry.positions
    assert restored.summary("demo") == registry.summary("demo")
    assert restored.next_range("demo", 3) == (6, 8)

    result = {
        "schema": "rm3/smoke-v1", "scope": "synthetic", "status": "PASS",
        "unit_tests": {"run": tests.testsRun, "passed": tests.testsRun},
        "faults_detected": faults, "snapshot": {"path": SNAPSHOT.as_posix(), **evidence},
        "synthetic_cells": before["total"], "before": before,
        "after": registry.summary("demo"), "cells_counted_in_denominator": 0,
        "market_gates_executed": 0,
    }
    with os.fdopen(create_exclusive_data_file(output), "w", encoding="utf-8") as handle:
        handle.write(canonical(result) + "\n")
    print(canonical(result))


if __name__ == "__main__":
    smoke()
