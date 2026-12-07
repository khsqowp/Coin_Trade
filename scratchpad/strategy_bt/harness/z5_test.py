"""Unittest adapters for the legacy standalone and pytest-only harness suites."""
import unittest
from pathlib import Path
from unittest.mock import patch

import z5_dev_checklist as checklist


class Checklist(unittest.TestCase):
    def setUp(self):
        self.root = Path("/synthetic")
        self.item = checklist.Item("P3", "시험", ("test.py", "report.md"), ("suite",))
        self.ok = {"suite": {"status": "통과", "ran": 1}}

    def test_actual_evidence_required_and_unconditional_pass_mutation(self):
        def verify(classify):
            with patch.object(checklist, "artifact", side_effect=lambda path: path.name != "report.md"):
                self.assertEqual(classify(self.item, self.root, self.ok)[0], "부분")
            with patch.object(checklist, "artifact", return_value=True):
                self.assertEqual(classify(self.item, self.root, self.ok)[0], "완료")
                self.assertEqual(classify(self.item, self.root, {})[0], "부분")

        verify(checklist.classify)
        with self.assertRaises(AssertionError):
            verify(lambda *_: ("완료", []))

    def test_pending_rejects_incomplete_report_and_marker_mutation(self):
        with patch.object(checklist, "artifact", return_value=True):
            with patch.object(Path, "read_text", return_value="# 보고\nLANE_DONE Z4\n초안"):
                self.assertFalse(checklist.peer_done(self.root, "Z4"))
                self.assertTrue(self.root.joinpath("REPORT_Z4_20261208.md").read_text().find("LANE_DONE Z4") >= 0)
            with patch.object(Path, "read_text", return_value="# 보고\nLANE_DONE Z4\n"):
                self.assertTrue(checklist.peer_done(self.root, "Z4"))
        peer = checklist.Item("P3", "Z4", ("report.md",), peer="Z4")
        with patch.object(checklist, "artifact", return_value=True), patch.object(checklist, "peer_done", return_value=False):
            self.assertEqual(checklist.classify(peer, self.root, self.ok)[0], "PENDING")

    def test_blocker_and_missing_remain_visible(self):
        blocked = checklist.Item("P4", "사용자 결정", blocker="승인")
        missing = checklist.Item("P4", "AWS 연결", limit="연결 없음")
        self.assertEqual(checklist.classify(blocked, self.root, {})[0], "차단")
        self.assertEqual(checklist.classify(missing, self.root, {}), ("미완", ["연결 없음"]))

    def test_stale_receipt_is_not_counted(self):
        row = {"module": "s", "status": "통과", "ran": 1, "test_sha256": "old"}
        with patch.object(checklist, "artifact", return_value=True), patch.object(Path, "read_bytes", return_value=b"new"):
            self.assertEqual(checklist.check_receipt(self.root, row)["status"], "PENDING")

    def test_receipt_module_must_not_address_a_path(self):
        with patch.object(checklist, "artifact") as probe:
            with self.assertRaisesRegex(ValueError, "module name"):
                checklist.check_receipt(self.root, {"module": "../escape", "test_sha256": "any"})
        probe.assert_not_called()

    def test_report_counts_only_completed_and_escapes_regression_pipe(self):
        with patch.object(checklist, "ITEMS", (self.item,)), patch.object(checklist, "artifact", return_value=True):
            report = checklist.render(self.root, [{"module": "suite", "status": "통과", "ran": 1, "note": "a|b"}])
        self.assertIn("1/1 (100.0%)", report)
        self.assertIn("a&#124;b", report)


class LegacySuites(unittest.TestCase):
    def y3_test(self):
        import y3_test

        for check in y3_test.CHECKS:
            with self.subTest(check=check.__name__):
                check()
        self.assertEqual(y3_test.run_mutants(), [])

    def M5_test(self):
        self.run_pytest("M5_test.py")

    def FX3_test(self):
        self.run_pytest("FX3_test.py", "-k", "not registered_cli_approval")

    def run_pytest(self, *args):
        import pytest

        self.assertEqual(pytest.main(["-q", "-p", "no:cacheprovider", *args]), 0)
