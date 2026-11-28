from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ledger_writer_lock as writer_lock


LEGACY_CRYPTO_APPENDERS = (
    "search_crypto_r19_match_attrition_audit.py",
    "search_crypto_r21_pre_bos_sweep.py",
    "search_crypto_r22_bos_acceptance.py",
    "search_crypto_r23_r21_attribution.py",
    "search_crypto_r24_bos_impulse_target.py",
    "search_crypto_r25_1h_sweep_15m_retest.py",
    "search_crypto_r26_deep_sweep_atr.py",
    "search_crypto_r27_bos_fvg_confluence.py",
    "search_crypto_r28_bos_close_location.py",
    "search_crypto_r29_bos_taker_flow.py",
    "search_crypto_r30_first_retest_flow.py",
    "search_crypto_r31_breaker_flip_retest.py",
    "search_crypto_r32_breaker_displacement.py",
    "search_crypto_r33_delayed_sweep_bos.py",
    "search_crypto_r34_ob_funding_polarity.py",
    "search_crypto_r35_ob_premium_discount.py",
    "search_crypto_r36_retest_rejection_wick.py",
    "search_crypto_r37_fresh_ob_retest.py",
    "search_crypto_r38_ob_approach_deceleration.py",
    "search_rb500_us.py",
    "search_rb1000_us.py",
)

LEGACY_SAME_FD_LOCK_APPENDERS = (
    "search_crypto_r41_bos_departure_distance.py",
    "search_crypto_r42_ob_btc_relative_strength.py",
    "search_crypto_r43_ob_opposing_zone_barrier.py",
    "search_crypto_r44_opposite_bos_exit.py",
    "search_crypto_rb500.py",
)
LOCKED_STREAM_APPENDERS = (
    ("search_crypto_r39_cross_sectional_ob_breadth.py", "_durable_append"),
    ("search_crypto_r40_ob_shallow_first_retest.py", "_durable_append"),
)
LOCKED_NONHELPER_APPENDERS = (
    ("search_kr_r14_batch.py", "append_ledger"),
    ("search_wonyotti_flow_bitmex_2018_2019_v1.py", "append_ledger"),
)

EARLY_CRYPTO_RUNNERS = (
    "search_crypto.py",
    "search_crypto_r3.py",
    "search_crypto_r4.py",
    "search_crypto_r6.py",
    "search_crypto_r7.py",
    "search_crypto_r8.py",
    "search_crypto_r9.py",
    "search_crypto_r10.py",
    "search_crypto_r11.py",
    "search_crypto_r11_exit_distance.py",
    "search_crypto_r12.py",
    "search_crypto_r12_btc_daily_alignment.py",
    "search_crypto_r13.py",
    "search_crypto_r14.py",
    "search_crypto_r15.py",
    "search_crypto_r16_warmup_ablation.py",
    "search_crypto_r17_reclaim_followthrough.py",
    "search_crypto_r18_ob_matched_candle.py",
)
LATE_CRYPTO_RUNNERS = tuple(sorted(
    path.name
    for path in Path(__file__).resolve().parents[1].glob("search_crypto_r*.py")
    if (round_number := path.stem.removeprefix("search_crypto_r").split("_", 1)[0]).isdigit()
    and (int(round_number) == 19 or 21 <= int(round_number) <= 38)
))

LEDGER_OR_DATA_ENTRY_CALLS = {
    "_append", "_append_trial", "_ledger_rows", "_ledger_state",
    "_ledger_row_count", "_ledger_summary", "_ledger_snapshot",
    "_ledger_denominator", "_already_recorded", "_registered",
    "ledger_rows_count", "_run", "_run_locked", "_run_trials",
    "iter_train_bars", "load_bars", "_load_barsets", "_load_timeframe", "run_trials",
    "read_parquet",
}


def _function_calls_without_nested_definitions(function):
    nested = [node for node in ast.walk(function)
              if node is not function
              and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))]
    calls = []
    for node in ast.walk(function):
        if not isinstance(node, ast.Call):
            continue
        if any(child.lineno <= node.lineno <= child.end_lineno for child in nested):
            continue
        calls.append(node)
    # Inner calls execute before their enclosing call (for example, load_bars()
    # before _run(load_bars())).
    return sorted(calls, key=lambda node: (node.lineno, -node.col_offset))


def _call_name(node):
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _entrypoint_lock_audit(entry, functions, locked=False, stack=()):
    """Follow local helper calls without importing or executing runner modules."""
    if entry.name in stack:
        return locked, [], False

    violations = []
    saw_work = False
    for call in _function_calls_without_nested_definitions(entry):
        name = _call_name(call)
        if name == "acquire_process_writer_lock":
            locked = True
            continue

        if name in LEDGER_OR_DATA_ENTRY_CALLS:
            saw_work = True
            if name not in functions and not locked:
                violations.append((call.lineno, name))

        local = functions.get(name)
        if local is not None:
            child_locked, child_violations, child_work = _entrypoint_lock_audit(
                local, functions, locked=locked, stack=stack + (entry.name,)
            )
            violations.extend(child_violations)
            saw_work = saw_work or child_work
            locked = locked or child_locked

    return locked, violations, saw_work


class LedgerWriterLockTests(unittest.TestCase):
    def test_r46_takes_shared_ledger_lock_before_writer_scan(self):
        source_root = Path(__file__).resolve().parents[1]
        tree = ast.parse((source_root / "search_crypto_r46_retest_wick_anchored_stop.py")
                         .read_text(encoding="utf-8"))
        run = next(node for node in tree.body
                   if isinstance(node, ast.FunctionDef) and node.name == "run")
        calls = [node for node in ast.walk(run) if isinstance(node, ast.Call)]
        line_for = lambda name: [
            node.lineno for node in calls
            if ((isinstance(node.func, ast.Name) and node.func.id == name)
                or (isinstance(node.func, ast.Attribute) and node.func.attr == name))
        ]
        ledger_lock = line_for("open_locked_append")
        writer_scan = line_for("_assert_no_ledger_writer")
        ledger_read = line_for("_ledger_summary")
        self.assertTrue(ledger_lock, "R46 must acquire the shared stable ledger lock")
        self.assertTrue(writer_scan, "R46 must retain the advisory writer scan")
        self.assertTrue(ledger_read, "R46 must read the ledger under its held lock")
        self.assertLess(min(ledger_lock), min(writer_scan))
        self.assertLess(min(writer_scan), min(ledger_read))

    def test_legacy_crypto_entrypoints_lock_before_ledger_or_market_work(self):
        source_root = Path(__file__).resolve().parents[1]
        filenames = EARLY_CRYPTO_RUNNERS + LATE_CRYPTO_RUNNERS
        self.assertEqual(len(EARLY_CRYPTO_RUNNERS), 18)
        self.assertEqual(len(set(EARLY_CRYPTO_RUNNERS)), 18)
        self.assertEqual(len(LATE_CRYPTO_RUNNERS), 19)

        for filename in filenames:
            with self.subTest(runner=filename):
                tree = ast.parse((source_root / filename).read_text(encoding="utf-8"))
                functions = {
                    node.name: node for node in tree.body
                    if isinstance(node, ast.FunctionDef)
                }
                entry = (functions.get("run") or functions.get("main")
                         or functions.get("run_train") or functions.get("_run"))
                self.assertIsNotNone(entry, "top-level run/main entrypoint is missing")
                lock_seen, violations, saw_work = _entrypoint_lock_audit(entry, functions)
                self.assertTrue(lock_seen, "entrypoint call chain misses shared process writer lock")
                self.assertTrue(saw_work,
                                "ledger/data/runner work call was not detected for this entrypoint")
                self.assertFalse(violations,
                                 f"ledger/data work precedes lock: {violations}")

    def test_us_batch_appenders_lock_before_denominator_check(self):
        source_root = Path(__file__).resolve().parents[1]
        for filename in ("search_rb500_us.py", "search_rb1000_us.py"):
            with self.subTest(writer=filename):
                tree = ast.parse((source_root / filename).read_text(encoding="utf-8"))
                functions = [node for node in ast.walk(tree)
                             if isinstance(node, ast.FunctionDef)
                             and node.name == "append_ledger"]
                self.assertEqual(len(functions), 1)
                calls = [node for node in ast.walk(functions[0])
                         if isinstance(node, ast.Call)]
                line_for = lambda name: [
                    node.lineno for node in calls
                    if ((isinstance(node.func, ast.Name) and node.func.id == name)
                        or (isinstance(node.func, ast.Attribute)
                            and node.func.attr == name))
                ]
                shared_lock = line_for("acquire_process_writer_lock")
                denominator_read = line_for("ledger_rows_count")
                ledger_append = line_for("open_locked_append_fd")
                self.assertTrue(shared_lock, "shared process lock is missing")
                self.assertTrue(denominator_read, "locked denominator read is missing")
                self.assertTrue(ledger_append, "canonical append helper is missing")
                self.assertLess(min(shared_lock), min(denominator_read))
                self.assertLess(min(shared_lock), min(ledger_append))
                self.assertFalse(any(isinstance(node.func, ast.Attribute)
                                     and node.func.attr == "flock"
                                     for node in calls),
                                 "do not mix the shared lock with a private flock")

    def test_legacy_direct_appenders_use_the_shared_locked_fd(self):
        source_root = Path(__file__).resolve().parents[1]
        for name in LEGACY_CRYPTO_APPENDERS:
            with self.subTest(writer=name):
                tree = ast.parse((source_root / name).read_text(encoding="utf-8"))
                calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
                names = {
                    node.func.id if isinstance(node.func, ast.Name)
                    else node.func.attr if isinstance(node.func, ast.Attribute) else ""
                    for node in calls
                }
                self.assertIn("open_locked_append_fd", names)
                raw_appends = [
                    node for node in calls
                    if isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "os"
                    and node.func.attr == "open"
                    and any("O_APPEND" in ast.unparse(arg) for arg in node.args)
                ]
                self.assertEqual(raw_appends, [])

    def test_existing_raw_appenders_lock_the_same_ledger_fd(self):
        source_root = Path(__file__).resolve().parents[1]
        for name in LEGACY_SAME_FD_LOCK_APPENDERS:
            with self.subTest(writer=name):
                tree = ast.parse((source_root / name).read_text(encoding="utf-8"))
                matching_functions = []
                for node in ast.walk(tree):
                    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    assigned = set()
                    locked = set()
                    for child in ast.walk(node):
                        if isinstance(child, ast.Assign) and isinstance(child.value, ast.Call):
                            call = child.value
                            if (isinstance(call.func, ast.Attribute)
                                    and isinstance(call.func.value, ast.Name)
                                    and call.func.value.id == "os" and call.func.attr == "open"
                                    and any("O_APPEND" in ast.unparse(arg) for arg in call.args)):
                                assigned.update(target.id for target in child.targets
                                                if isinstance(target, ast.Name))
                        if (isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                                and child.func.attr == "flock" and child.args
                                and isinstance(child.args[0], ast.Name)):
                            locked.add(child.args[0].id)
                    if assigned & locked:
                        matching_functions.append(node.name)
                self.assertTrue(matching_functions, "no function locks its raw append FD")
                append_functions = []
                for node in ast.walk(tree):
                    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    has_append = any(
                        isinstance(child, ast.Call)
                        and isinstance(child.func, ast.Attribute)
                        and isinstance(child.func.value, ast.Name)
                        and child.func.value.id == "os" and child.func.attr == "open"
                        and any("O_APPEND" in ast.unparse(arg) for arg in child.args)
                        for child in ast.walk(node)
                    )
                    has_shared_lock = any(
                        isinstance(child, ast.Call)
                        and ((isinstance(child.func, ast.Name)
                              and child.func.id == "acquire_process_writer_lock")
                             or (isinstance(child.func, ast.Attribute)
                                 and child.func.attr == "acquire_process_writer_lock"))
                        for child in ast.walk(node)
                    )
                    if has_append and has_shared_lock:
                        append_functions.append(node.name)
                self.assertTrue(append_functions, "raw writer skips the stable process lock")

    def test_shared_helper_acquires_the_stable_process_lock(self):
        source_root = Path(__file__).resolve().parents[1]
        tree = ast.parse((source_root / "ledger_writer_lock.py").read_text(encoding="utf-8"))
        functions = {node.name: node for node in ast.walk(tree)
                     if isinstance(node, ast.FunctionDef)}
        for name in ("open_locked_append", "open_locked_append_fd"):
            with self.subTest(function=name):
                calls = [node for node in ast.walk(functions[name])
                         if isinstance(node, ast.Call)]
                self.assertTrue(any(isinstance(node.func, ast.Name)
                                    and node.func.id == "acquire_process_writer_lock"
                                    for node in calls))

    def test_same_ledger_flock_appenders_take_stable_lock_first(self):
        source_root = Path(__file__).resolve().parents[1]
        for filename, function_name in LOCKED_NONHELPER_APPENDERS:
            with self.subTest(writer=filename):
                tree = ast.parse((source_root / filename).read_text(encoding="utf-8"))
                functions = [node for node in ast.walk(tree)
                             if isinstance(node, ast.FunctionDef)
                             and node.name == function_name]
                self.assertEqual(len(functions), 1)
                calls = [node for node in ast.walk(functions[0])
                         if isinstance(node, ast.Call)]
                stable_lock = [node for node in calls
                               if ((isinstance(node.func, ast.Name)
                                    and node.func.id == "acquire_process_writer_lock")
                                   or (isinstance(node.func, ast.Attribute)
                                       and node.func.attr == "acquire_process_writer_lock"))]
                ledger_open = [node for node in calls
                               if isinstance(node.func, ast.Attribute)
                               and node.func.attr in {"open", "rglob"}
                               and isinstance(node.func.value, ast.Name)
                               and node.func.value.id in {"path", "LEDGER"}]
                self.assertTrue(stable_lock, "same-ledger flock writer skips process lock")
                self.assertTrue(ledger_open, "expected ledger open not found")
                self.assertLess(stable_lock[0].lineno, ledger_open[0].lineno)

    def test_r39_r40_denominator_validation_uses_locked_stream(self):
        source_root = Path(__file__).resolve().parents[1]
        for filename, function_name in LOCKED_STREAM_APPENDERS:
            with self.subTest(writer=filename):
                tree = ast.parse((source_root / filename).read_text(encoding="utf-8"))
                functions = [node for node in ast.walk(tree)
                             if isinstance(node, ast.FunctionDef)
                             and node.name == function_name]
                self.assertEqual(len(functions), 1)
                calls = [node for node in ast.walk(functions[0])
                         if isinstance(node, ast.Call)]
                self.assertTrue(any(isinstance(node.func, ast.Name)
                                    and node.func.id == "locked_append"
                                    for node in calls))
                self.assertTrue(any(isinstance(node, ast.Attribute)
                                    and node.attr == "DictReader"
                                    for node in [call.func for call in calls]))

    def test_only_the_configured_canonical_ledger_is_accepted(self):
        data_root = Path(os.environ["TRADING_DATA_DIR"]).resolve(strict=True)
        temp_root = data_root / "cache/orderblock/ledger_lock_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as folder:
            root = Path(folder)
            ledger = root / "TRAIN_TRIALS.csv"
            other = writer_lock.HERE / f".rejected-ledger-target-{os.getpid()}.csv"
            ledger.write_text("header\n", encoding="utf-8")
            with patch.object(writer_lock, "LEDGER_PATH", ledger):
                with writer_lock.locked_append(ledger) as stream:
                    stream.write("first\n")
                    with self.assertRaises(RuntimeError):
                        with writer_lock.locked_append(other):
                            pass
            self.assertFalse(other.exists())

    def test_competing_append_lock_is_rejected_without_mutating_file(self):
        data_root = Path(os.environ["TRADING_DATA_DIR"]).resolve(strict=True)
        temp_root = data_root / "cache/orderblock/ledger_lock_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as folder:
            ledger = Path(folder) / "TRAIN_TRIALS.csv"
            ledger.write_text("header\n", encoding="utf-8")
            with patch.object(writer_lock, "LEDGER_PATH", ledger):
                with writer_lock.locked_append(ledger) as stream:
                    stream.write("held\n")
                    with self.assertRaises(BlockingIOError):
                        with writer_lock.locked_append(ledger, nonblocking=True):
                            self.fail("second writer unexpectedly acquired flock")
                self.assertEqual(ledger.read_text(encoding="utf-8"), "header\nheld\n")

    def test_raw_fd_keeps_shared_lock_until_caller_closes_it(self):
        data_root = Path(os.environ["TRADING_DATA_DIR"]).resolve(strict=True)
        temp_root = data_root / "cache/orderblock/ledger_lock_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as folder:
            ledger = Path(folder) / "TRAIN_TRIALS.csv"
            ledger.write_text("header\n", encoding="utf-8")
            with patch.object(writer_lock, "LEDGER_PATH", ledger):
                fd = writer_lock.open_locked_append_fd(ledger, nonblocking=True)
                try:
                    with self.assertRaises(BlockingIOError):
                        with writer_lock.locked_append(ledger, nonblocking=True):
                            self.fail("raw append descriptor did not retain flock")
                finally:
                    os.close(fd)
                with writer_lock.locked_append(ledger, nonblocking=True):
                    pass

    def test_competing_process_cannot_acquire_stable_writer_lock(self):
        data_root = Path(os.environ["TRADING_DATA_DIR"]).resolve(strict=True)
        temp_root = data_root / "cache/orderblock/ledger_lock_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as folder:
            ledger = Path(folder) / "TRAIN_TRIALS.csv"
            ledger.write_text("header\n", encoding="utf-8")
            script = (
                "from pathlib import Path; "
                "from unittest.mock import patch; "
                "import ledger_writer_lock as m; "
                f"p=Path({str(ledger)!r}); "
                "patcher=patch.object(m, 'LEDGER_PATH', p); patcher.start(); "
                "m.open_locked_append(p, nonblocking=True)"
            )
            env = os.environ.copy()
            env["TRADING_DATA_DIR"] = str(data_root)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            with patch.object(writer_lock, "LEDGER_PATH", ledger):
                with writer_lock.locked_append(ledger) as stream:
                    stream.write("parent-held\n")
                    child = subprocess.run(
                        [sys.executable, "-B", "-c", script],
                        env=env,
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=10,
                    )
                    self.assertNotEqual(child.returncode, 0)
                    self.assertIn("BlockingIOError", child.stderr)
            self.assertEqual(ledger.read_text(encoding="utf-8"), "header\nparent-held\n")

    def test_competing_process_cannot_bypass_lock_after_ledger_path_replacement(self):
        data_root = Path(os.environ["TRADING_DATA_DIR"]).resolve(strict=True)
        temp_root = data_root / "cache/orderblock/ledger_lock_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as folder:
            ledger = Path(folder) / "TRAIN_TRIALS.csv"
            displaced = Path(folder) / "displaced.csv"
            ledger.write_text("original\n", encoding="utf-8")
            script = (
                "from pathlib import Path; "
                "from unittest.mock import patch; "
                "import ledger_writer_lock as m; "
                f"p=Path({str(ledger)!r}); "
                "patcher=patch.object(m, 'LEDGER_PATH', p); patcher.start(); "
                "m.open_locked_append(p, nonblocking=True)"
            )
            env = os.environ.copy()
            env["TRADING_DATA_DIR"] = str(data_root)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            with patch.object(writer_lock, "LEDGER_PATH", ledger):
                with writer_lock.locked_append(ledger) as stream:
                    stream.write("held-on-original-inode\n")
                    os.replace(ledger, displaced)
                    ledger.write_text("replacement\n", encoding="utf-8")
                    child = subprocess.run(
                        [sys.executable, "-B", "-c", script],
                        env=env,
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=10,
                    )
                    self.assertNotEqual(child.returncode, 0)
                    self.assertIn("BlockingIOError", child.stderr)
            self.assertEqual(ledger.read_text(encoding="utf-8"), "replacement\n")
            self.assertEqual(displaced.read_text(encoding="utf-8"),
                             "original\nheld-on-original-inode\n")


if __name__ == "__main__":
    unittest.main()
