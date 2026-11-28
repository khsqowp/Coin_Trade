import ast
from pathlib import Path
import unittest


RUNNERS = (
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
)

ROOT = Path(__file__).resolve().parents[1]


def _call_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


PATH_CHECK_CALLS = {"require_trading_data_dir", "_configured_data_root"}
PROTECTED_WORK_CALLS = {
    "acquire_process_writer_lock", "open", "open_locked_append",
    "open_locked_append_fd", "locked_append", "flock", "iter_train_bars",
    "load_bars", "read_parquet", "read_csv", "_ledger_rows", "_ledger_state",
    "_ledger_summary", "_ledger_row_count", "_ledger_snapshot",
    "ledger_rows_count", "_run_locked", "run_trials", "heavy_task",
}


def _direct_calls_in_order(function):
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
    return sorted(calls, key=lambda node: (node.lineno, -node.col_offset))


class EarlyProcessLockOrderTests(unittest.TestCase):
    def test_every_runner_locks_after_data_root_check_before_other_work(self):
        for filename in RUNNERS:
            with self.subTest(filename=filename):
                tree = ast.parse((ROOT / filename).read_text(encoding="utf-8"))
                imports_lock = any(
                    isinstance(node, ast.ImportFrom)
                    and node.module == "ledger_writer_lock"
                    and any(alias.name == "acquire_process_writer_lock"
                            for alias in node.names)
                    for node in tree.body
                )
                self.assertTrue(imports_lock)

                run = next(
                    node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "run"
                )
                calls = _direct_calls_in_order(run)
                names = [_call_name(node.func) for node in calls]
                path_positions = [i for i, name in enumerate(names)
                                  if name in PATH_CHECK_CALLS]
                lock_positions = [i for i, name in enumerate(names)
                                  if name == "acquire_process_writer_lock"]
                work_positions = [i for i, name in enumerate(names)
                                  if name in PROTECTED_WORK_CALLS
                                  and name != "acquire_process_writer_lock"]
                self.assertTrue(path_positions, "canonical data-root preflight is missing")
                self.assertTrue(lock_positions, "shared process writer lock is missing")
                self.assertTrue(work_positions, "no protected runner work was detected")
                lock_position = min(lock_positions)
                self.assertLess(min(path_positions), lock_position,
                                "data-root validation must precede lock acquisition")
                self.assertGreater(min(work_positions), lock_position,
                                   "ledger/data work precedes shared lock acquisition")
                self.assertTrue(any(
                    isinstance(keyword, ast.keyword)
                    and keyword.arg == "nonblocking"
                    and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value is True
                    for call in calls if _call_name(call.func) == "acquire_process_writer_lock"
                    for keyword in call.keywords
                ))


if __name__ == "__main__":
    unittest.main()
