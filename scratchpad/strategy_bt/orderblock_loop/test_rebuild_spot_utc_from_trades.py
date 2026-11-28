"""Focused unit checks for the Spot trade-to-UTC-bar research utility."""

import importlib.util
import os
import unittest
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research_paths import TRADING_DATA_ROOT


SCRIPT_PATH = Path(__file__).with_name("rebuild_spot_utc_from_trades.py")
SPEC = importlib.util.spec_from_file_location("spot_rebuilder", SCRIPT_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Could not load the Spot rebuild utility")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class AggregateTests(unittest.TestCase):
    def test_aggregates_ohlc_volume_and_taker_buy(self) -> None:
        aggregate = MODULE.Aggregate()
        aggregate.add(10.0, 1.0, 10.0, True)
        aggregate.add(12.0, 2.0, 24.0, False)

        row = aggregate.output_row(60_000)

        self.assertEqual(row[:9], (60_000, 10.0, 12.0, 10.0, 12.0, 3.0, 119_999, 34.0, 2))
        self.assertEqual(row[9:11], (1.0, 10.0))


class SourceWindowAuditTests(unittest.TestCase):
    @staticmethod
    def make_row(open_time: int = 60_000) -> dict[str, int | float]:
        return {
            "open_time": open_time,
            "open": 10.0,
            "high": 12.0,
            "low": 10.0,
            "close": 12.0,
            "volume": 3.0,
            "quote_volume": 34.0,
            "count": 2,
            "taker_buy_volume": 1.0,
            "taker_buy_quote_volume": 10.0,
        }

    def test_source_window_matches_trade_aggregation(self) -> None:
        audit = MODULE.SourceWindowAudit([self.make_row()])
        audit.add(61_000, 10.0, 1.0, 10.0, True)
        audit.add(62_000, 12.0, 2.0, 24.0, False)

        mismatches, uncovered = audit.finish()

        self.assertEqual(mismatches, {})
        self.assertEqual(uncovered, 0)

    def test_rejects_overlapping_source_windows(self) -> None:
        with self.assertRaisesRegex(ValueError, "overlap"):
            MODULE.SourceWindowAudit([self.make_row(0), self.make_row(30_000)])

    def test_reports_trade_outside_source_windows(self) -> None:
        audit = MODULE.SourceWindowAudit([self.make_row()])
        audit.add(120_000, 10.0, 1.0, 10.0, True)

        mismatches, uncovered = audit.finish()

        self.assertEqual(uncovered, 1)
        self.assertEqual(mismatches["local_nonzero_without_trade"], 1)


class ExactDuplicateFilterTests(unittest.TestCase):
    def test_skips_only_identical_records_for_audited_id(self) -> None:
        duplicate_filter = MODULE.ExactDuplicateFilter()
        trade_id = str(MODULE.ETH_MAY_ID_MIN)
        record = [trade_id, "1.0", "2.0", "2.0", "1525132800000", "false", "true"]

        self.assertTrue(duplicate_filter.keep(record))
        self.assertFalse(duplicate_filter.keep(record.copy()))
        changed = record.copy()
        changed[1] = "1.1"
        with self.assertRaisesRegex(ValueError, "Conflicting ETH May duplicate"):
            duplicate_filter.keep(changed)

    def test_rejects_out_of_range_id_and_count_drift(self) -> None:
        duplicate_filter = MODULE.ExactDuplicateFilter()
        out_of_range = [
            str(MODULE.ETH_MAY_ID_MAX + 1),
            "1.0",
            "1.0",
            "1.0",
            "1525132800000",
            "false",
            "true",
        ]

        with self.assertRaisesRegex(ValueError, "outside audited range"):
            duplicate_filter.keep(out_of_range)
        with self.assertRaisesRegex(ValueError, "counts changed"):
            duplicate_filter.finish()


class ResearchPathPreflightTests(unittest.TestCase):
    def test_data_root_delegates_exact_environment_value(self) -> None:
        configured = str(TRADING_DATA_ROOT)
        with patch.dict(os.environ, {"TRADING_DATA_DIR": configured}):
            with patch.object(
                MODULE,
                "require_trading_data_dir",
                return_value=TRADING_DATA_ROOT,
                create=True,
            ) as require_root:
                self.assertEqual(MODULE.data_root_from_env(), TRADING_DATA_ROOT)
        require_root.assert_called_once_with(configured)

    def test_rejects_wrong_root_before_resolving_it(self) -> None:
        with patch.dict(os.environ, {"TRADING_DATA_DIR": "/outside/not-a-data-root"}):
            with patch.object(Path, "resolve", side_effect=AssertionError("path resolved")):
                with self.assertRaisesRegex(RuntimeError, "TRADING_DATA_DIR"):
                    MODULE.data_root_from_env()

    def test_disk_space_check_uses_canonical_data_volume(self) -> None:
        with patch.object(MODULE, "data_root_from_env", return_value=TRADING_DATA_ROOT):
            with patch.object(
                MODULE.shutil,
                "disk_usage",
                return_value=SimpleNamespace(free=MODULE.MIN_FREE_BYTES),
            ) as disk_usage:
                MODULE.ensure_space()
        disk_usage.assert_called_once_with(TRADING_DATA_ROOT)

    def test_hash_rejects_outside_path_before_open(self) -> None:
        with patch.object(
            MODULE,
            "require_within_trading_data",
            side_effect=RuntimeError("outside canonical data root"),
            create=True,
        ) as require_path:
            with patch.object(Path, "open") as open_path:
                with self.assertRaisesRegex(RuntimeError, "outside canonical"):
                    MODULE.file_sha256(Path("/outside/private-input.zip"))
        require_path.assert_called_once_with(Path("/outside/private-input.zip"))
        open_path.assert_not_called()

    def test_archive_validation_rejects_root_escape_before_stat(self) -> None:
        escaped_root = Path("/outside/not-a-data-root")
        with patch.object(
            MODULE,
            "require_within_trading_data",
            side_effect=RuntimeError("outside canonical data root"),
        ) as require_path:
            with patch.object(Path, "is_file") as is_file:
                with self.assertRaisesRegex(RuntimeError, "outside canonical"):
                    MODULE.verify_archives(escaped_root)
        require_path.assert_called_once_with(
            escaped_root / MODULE.TRADE_REL / "BTCUSDT-trades-2018-01.zip"
        )
        is_file.assert_not_called()

    def test_month_processing_rejects_root_escape_before_parquet_read(self) -> None:
        escaped_root = Path("/outside/not-a-data-root")
        with patch.object(
            MODULE,
            "require_within_trading_data",
            side_effect=RuntimeError("outside canonical data root"),
        ) as require_path:
            with patch.object(MODULE.pq, "read_table") as read_table:
                with self.assertRaisesRegex(RuntimeError, "outside canonical"):
                    MODULE.process_month(escaped_root, "BTCUSDT", 1, None, False)
        require_path.assert_called_once_with(
            escaped_root / MODULE.TRADE_REL / "BTCUSDT-trades-2018-01.zip"
        )
        read_table.assert_not_called()

    def test_main_rejects_output_escape_before_directory_creation(self) -> None:
        configured = str(TRADING_DATA_ROOT)
        args = SimpleNamespace(run_id="safe-pilot", repair_verified_eth_may_duplicates=False)
        with patch.dict(os.environ, {"TRADING_DATA_DIR": configured}):
            with patch.object(MODULE, "parse_args", return_value=args):
                with patch.object(MODULE, "ensure_space"):
                    with patch.object(MODULE, "verify_archives", return_value={}):
                        with patch.object(
                            MODULE,
                            "require_within_trading_data",
                            side_effect=[
                                TRADING_DATA_ROOT / MODULE.OUTPUT_REL,
                                TRADING_DATA_ROOT / MODULE.OUTPUT_REL,
                                RuntimeError("outside canonical data root"),
                            ],
                        ) as require_path:
                            with patch.object(Path, "mkdir") as mkdir:
                                with self.assertRaisesRegex(RuntimeError, "outside canonical"):
                                    MODULE.main()
        self.assertEqual(require_path.call_count, 3)
        mkdir.assert_called_once_with(parents=True, exist_ok=True)

    def test_prepares_missing_output_parent_inside_data_root(self) -> None:
        parent = TRADING_DATA_ROOT / MODULE.OUTPUT_REL
        output = parent / "safe-pilot"
        with patch.object(
            MODULE, "require_within_trading_data", side_effect=[parent, parent, output]
        ) as require_path:
            with patch.object(Path, "mkdir") as mkdir:
                result = MODULE.prepare_output_directory(TRADING_DATA_ROOT, "safe-pilot")

        self.assertEqual(result, output)
        require_path.assert_any_call(TRADING_DATA_ROOT / MODULE.OUTPUT_REL)
        mkdir.assert_any_call(parents=True, exist_ok=True)
        mkdir.assert_any_call(exist_ok=False)


if __name__ == "__main__":
    unittest.main()
