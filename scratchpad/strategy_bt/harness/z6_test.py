"""Lane Z6 unit tests and mutation tests.

Strict guardrails:
  - Synthetic data ONLY, 0 network calls, 0 holdout/sealed reads.
  - All temporary test artifacts live strictly inside TRADING_DATA_DIR/cache/z6_test_tmp_<pid>
    and are removed in tearDown (never /tmp or paths outside Coin_Trade).

Run from repo root:
  TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/z6_test.py
"""
from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
import shutil
import sys
from types import MappingProxyType, SimpleNamespace
import unittest
import zipfile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data  # noqa: E402
import y5_timeframe as TF  # noqa: E402
import z6_archive as Z6A  # noqa: E402
import z6_bars as Z6B  # noqa: E402


def _make_1m_rows(
    start_ms: int,
    n_mins: int,
    base_price: float = 100.0,
    volume: float = 10.0,
    seed: int = 7,
) -> list[list[str]]:
    rng = np.random.default_rng(seed)
    rows: list[list[str]] = []
    px = base_price
    for i in range(n_mins):
        t0 = start_ms + i * Z6A.MINUTE_MS
        t1 = t0 + Z6A.MINUTE_MS - 1
        ret = float(rng.normal(0.0, 0.001)) if volume > 0 else 0.0
        o = px
        c = max(0.01, o * (1.0 + ret))
        h = max(o, c) * (1.0005 if volume > 0 else 1.0)
        lo = min(o, c) * (0.9995 if volume > 0 else 1.0)
        v = volume
        qv = v * c
        rows.append([
            str(t0), f"{o:.6f}", f"{h:.6f}", f"{lo:.6f}", f"{c:.6f}",
            f"{v:.4f}", str(t1), f"{qv:.4f}", "5", f"{v * 0.5:.4f}", f"{qv * 0.5:.4f}", "0",
        ])
        px = c
    return rows


def _make_zip_bytes(csv_name: str, rows: list[list[str]], with_header: bool = True, extra_member: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        sio = io.StringIO()
        w = csv.writer(sio)
        if with_header:
            w.writerow(Z6A.KLINE_COLS)
        w.writerows(rows)
        zf.writestr(csv_name, sio.getvalue().encode("utf-8"))
        if extra_member is not None:
            zf.writestr(extra_member, b"extra")
    return buf.getvalue()


def _rows_to_df(rows: list[list[str]]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=list(Z6A.KLINE_COLS))
    df["open_time"] = df["open_time"].astype(np.int64)
    for col in Z6B.FIELDS:
        df[col] = df[col].astype(np.float64)
    return df[["open_time", *Z6B.FIELDS]]


class Z6BoundaryAndArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        self.tmp = require_within_trading_data(self.root / f"cache/z6_test_tmp_{os.getpid()}_{id(self)}")
        self.tmp.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        if self.tmp.exists():
            shutil.rmtree(self.tmp)

    def test_trading_data_dir_fail_closed(self) -> None:
        orig = os.environ.get("TRADING_DATA_DIR")
        try:
            os.environ["TRADING_DATA_DIR"] = "/tmp/not_allowed"
            with self.assertRaises((ValueError, RuntimeError)):
                Z6A.z6_paths()
            os.environ.pop("TRADING_DATA_DIR", None)
            with self.assertRaises((ValueError, RuntimeError)):
                Z6A.z6_paths()
        finally:
            if orig is not None:
                os.environ["TRADING_DATA_DIR"] = orig

    def test_train_day_boundary_blocks_holdout_and_sealed(self) -> None:
        self.assertEqual(Z6A.assert_train_day_allowed("2020-11-01").strftime("%Y-%m-%d"), "2020-11-01")
        self.assertEqual(Z6A.assert_train_day_allowed("2023-11-06").strftime("%Y-%m-%d"), "2023-11-06")
        for bad in ("2020-10-31", "2023-11-07", "2024-01-01", "2026-06-01", "2023-02-29", "2023-11", "bad"):
            with self.assertRaises(ValueError, msg=f"Should reject {bad}"):
                Z6A.assert_train_day_allowed(bad)

    def test_local_month_boundary_blocks_2023_11(self) -> None:
        self.assertEqual(str(Z6A.assert_local_month_allowed("2020-11")), "2020-11")
        self.assertEqual(str(Z6A.assert_local_month_allowed("2023-10")), "2023-10")
        for bad in ("2020-10", "2023-11", "2023-12", "2026-06", "2023-10-01"):
            with self.assertRaises(ValueError, msg=f"Should reject month {bad}"):
                Z6A.assert_local_month_allowed(bad)

    def test_daily_key_validation(self) -> None:
        self.assertEqual(Z6A.daily_1m_key("FILUSDT", "2022-02-26"), "FILUSDT/1m/FILUSDT-1m-2022-02-26.zip")
        for bad_sym in ("../BTCUSDT", "btcusdt", "BTCUSD", "BTC/USDT", ""):
            with self.assertRaises(ValueError):
                Z6A.daily_1m_key(bad_sym, "2022-02-26")

    def test_checksum_sidecar_verification(self) -> None:
        body = b"synthetic-zip-payload"
        digest = Z6A.sha256_bytes(body)
        good_sidecar = f"{digest}  FILUSDT-1m-2022-02-26.zip\n".encode("ascii")
        self.assertEqual(Z6A.verify_checksum_sidecar(good_sidecar, body, "FILUSDT-1m-2022-02-26.zip"), digest)
        with self.assertRaises(ValueError):
            Z6A.verify_checksum_sidecar(good_sidecar, body + b"x", "FILUSDT-1m-2022-02-26.zip")
        with self.assertRaises(ValueError):
            Z6A.verify_checksum_sidecar(good_sidecar, body, "OTHER.zip")
        with self.assertRaises(ValueError):
            Z6A.verify_checksum_sidecar(b"not-a-sha  FILUSDT-1m-2022-02-26.zip", body, "FILUSDT-1m-2022-02-26.zip")

    def test_parse_daily_1m_zip_integrity(self) -> None:
        day = "2022-02-26"
        day_ms = int(pd.Timestamp(day, tz="UTC").value // 1_000_000)
        csv_name = f"FILUSDT-1m-{day}.csv"
        rows = _make_1m_rows(day_ms, 1440)
        body = _make_zip_bytes(csv_name, rows)
        df = Z6A.parse_daily_1m_zip(body, "FILUSDT", day)
        self.assertEqual(len(df), 1440)

        # Extra ZIP member
        with self.assertRaises(ValueError):
            Z6A.parse_daily_1m_zip(_make_zip_bytes(csv_name, rows, extra_member="junk.txt"), "FILUSDT", day)
        # Duplicate timestamp
        dup_rows = rows[:10] + [rows[9]]
        with self.assertRaises(ValueError):
            Z6A.parse_daily_1m_zip(_make_zip_bytes(csv_name, dup_rows), "FILUSDT", day)
        # Non-monotonic timestamp
        swapped = list(rows[:10])
        swapped[4], swapped[5] = swapped[5], swapped[4]
        with self.assertRaises(ValueError):
            Z6A.parse_daily_1m_zip(_make_zip_bytes(csv_name, swapped), "FILUSDT", day)
        # Out-of-day timestamp (next day = holdout bleed!)
        oob = list(rows[:5])
        oob.append(_make_1m_rows(day_ms + Z6A.DAY_MS, 1)[0])
        with self.assertRaises(ValueError):
            Z6A.parse_daily_1m_zip(_make_zip_bytes(csv_name, oob), "FILUSDT", day)
        # Misaligned open_time (+1000ms)
        misaligned = [list(rows[0])]
        misaligned[0][0] = str(day_ms + 1000)
        with self.assertRaises(ValueError):
            Z6A.parse_daily_1m_zip(_make_zip_bytes(csv_name, misaligned), "FILUSDT", day)
        # OHLC violation (low > open)
        bad_ohlc = [list(rows[0])]
        bad_ohlc[0][3] = str(float(bad_ohlc[0][1]) + 10.0)
        with self.assertRaises(ValueError):
            Z6A.parse_daily_1m_zip(_make_zip_bytes(csv_name, bad_ohlc), "FILUSDT", day)
        # Negative volume
        bad_vol = [list(rows[0])]
        bad_vol[0][5] = "-1.0"
        with self.assertRaises(ValueError):
            Z6A.parse_daily_1m_zip(_make_zip_bytes(csv_name, bad_vol), "FILUSDT", day)

    def test_write_no_overwrite(self) -> None:
        p = self.tmp / "sample.bin"
        self.assertEqual(Z6A.write_no_overwrite(p, b"original"), "written")
        self.assertEqual(Z6A.write_no_overwrite(p, b"original"), "existing_verified")
        with self.assertRaises(FileExistsError):
            Z6A.write_no_overwrite(p, b"tampered")
        self.assertEqual(p.read_bytes(), b"original")

    def test_disk_free_guard(self) -> None:
        free = Z6A.check_disk_free(self.tmp, min_free_bytes=1024)
        self.assertGreater(free, 1024)
        with self.assertRaises(RuntimeError):
            Z6A.check_disk_free(self.tmp, min_free_bytes=10**18)


class Z6BarsAndParityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        self.tmp = require_within_trading_data(self.root / f"cache/z6_test_bars_{os.getpid()}_{id(self)}")
        self.tmp.mkdir(parents=True, exist_ok=True)
        # 2 complete UTC days: 2022-01-01..2022-01-02 + boundary open 2022-01-03 00:00
        self.t0 = int(pd.Timestamp("2022-01-01", tz="UTC").value // 1_000_000)
        self.stop_ms = self.t0 + 2 * Z6A.DAY_MS
        self.grid_30 = np.arange(self.t0, self.stop_ms + 1, 30 * Z6A.MINUTE_MS, dtype=np.int64)
        self.grid_60 = np.arange(self.t0, self.stop_ms + 1, 60 * Z6A.MINUTE_MS, dtype=np.int64)

    def tearDown(self) -> None:
        if self.tmp.exists():
            shutil.rmtree(self.tmp)

    def test_post_delist_phantom_masking(self) -> None:
        live = _make_1m_rows(self.t0, 60, base_price=50.0, volume=5.0, seed=1)
        phantom = _make_1m_rows(self.t0 + 60 * Z6A.MINUTE_MS, 30, base_price=50.0, volume=0.0, seed=2)
        df = _rows_to_df(live + phantom)
        last_active_ms = self.t0 + 59 * Z6A.MINUTE_MS
        cleaned, n_masked = Z6B.mask_post_delist_phantom(df, last_active_ms, "DELISTUSDT")
        self.assertEqual(n_masked, 30)
        self.assertEqual(len(cleaned), 60)

        # If a bar after last_active_ms has positive volume, refuse loudly!
        bad_after = _make_1m_rows(self.t0 + 60 * Z6A.MINUTE_MS, 5, base_price=50.0, volume=1.0, seed=3)
        with self.assertRaises(ValueError):
            Z6B.mask_post_delist_phantom(_rows_to_df(live + bad_after), last_active_ms, "DELISTUSDT")

    def test_aggregation_rebucket_causality_and_daily_parity(self) -> None:
        # Sym A: full 2 days + stop open
        df_a = _rows_to_df(_make_1m_rows(self.t0, 2 * 1440 + 1, base_price=100.0, seed=10))
        # Sym B: listed mid-day 1 at 12:15 (partial 30m bucket 12:00..12:29 dropped, full from 12:30 onward)
        df_b = _rows_to_df(_make_1m_rows(self.t0 + (12 * 60 + 15) * Z6A.MINUTE_MS, 1440 + 12 * 60 - 15 + 1, base_price=20.0, seed=11))

        b30_a = Z6B.aggregate_complete_bars(df_a, 30, self.grid_30, self.stop_ms)
        b60_a = Z6B.aggregate_complete_bars(df_a, 60, self.grid_60, self.stop_ms)
        b30_b = Z6B.aggregate_complete_bars(df_b, 30, self.grid_30, self.stop_ms)
        b60_b = Z6B.aggregate_complete_bars(df_b, 60, self.grid_60, self.stop_ms)

        # Partial 30m bucket at 12:00 for Sym B must be NaN; complete bucket at 12:30 must be finite
        t_1200 = self.t0 + 12 * 60 * Z6A.MINUTE_MS
        t_1230 = t_1200 + 30 * Z6A.MINUTE_MS
        self.assertTrue(np.isnan(b30_b.loc[t_1200, "close"]))
        self.assertTrue(np.isfinite(b30_b.loc[t_1230, "close"]))

        # Build y5_timeframe.BarSet and verify 30m->1d == 60m->1d == direct 1m->1d
        df30 = pd.concat({"AUSDT": b30_a, "BUSDT": b30_b}, axis=1)
        df60 = pd.concat({"AUSDT": b60_a, "BUSDT": b60_b}, axis=1)
        bs30 = TF.BarSet(
            30 * Z6A.MINUTE_MS, self.grid_30[:-1], ("AUSDT", "BUSDT"),
            MappingProxyType({f: df30.xs(f, axis=1, level=1).to_numpy()[:-1] for f in Z6B.FIELDS}),
        )
        bs60 = TF.BarSet(
            60 * Z6A.MINUTE_MS, self.grid_60[:-1], ("AUSDT", "BUSDT"),
            MappingProxyType({f: df60.xs(f, axis=1, level=1).to_numpy()[:-1] for f in Z6B.FIELDS}),
        )

        # Causal visibility check
        cb = TF.CausalBars(bs30)
        self.assertEqual(cb.view(self.t0 + 30 * Z6A.MINUTE_MS - 1).count, 0)
        self.assertEqual(cb.view(self.t0 + 30 * Z6A.MINUTE_MS).count, 1)

        # Also verify rebucket_strict masks partial day's close (unlike raw TF.rebucket)
        d1_raw = TF.rebucket(bs30, 1440)
        d1_strict = Z6B.rebucket_strict(bs30, 1440)
        self.assertTrue(np.isfinite(d1_raw.fields["close"][0, 1]))
        self.assertTrue(np.isnan(d1_raw.fields["open"][0, 1]))
        self.assertTrue(np.isnan(d1_strict.fields["close"][0, 1]))
        self.assertTrue(np.isfinite(d1_strict.fields["close"][1, 1]))

        # Synthetic BA2-like daily panel (2 days):
        # Day 0: A complete, B partial (valid in BA2, NaN in Z6 complete 1d -> ba2_only_partial_boundary)
        # Day 1: A complete, B missing in BA2 (NaN in BA2, valid in Z6 -> z6_only_gap_filled!)
        d1_30 = d1_strict
        opens = d1_30.fields["open"].copy()
        highs = d1_30.fields["high"].copy()
        lows = d1_30.fields["low"].copy()
        closes = d1_30.fields["close"].copy()
        vols = d1_30.fields["volume"].copy()
        qvols = d1_30.fields["quote_volume"].copy()
        # Simulate BA2 partial listing day on day 0 for B, and gap on day 1 for B
        opens[0, 1] = 20.0; highs[0, 1] = 21.0; lows[0, 1] = 19.0; closes[0, 1] = 20.5; vols[0, 1] = 100.0; qvols[0, 1] = 2000.0
        for arr in (opens, highs, lows, closes, vols, qvols):
            arr[1, 1] = np.nan

        syn_panel = SimpleNamespace(
            symbols=("AUSDT", "BUSDT"),
            index_ms=np.array([self.t0, self.t0 + Z6A.DAY_MS], dtype=np.int64),
            opens=opens, highs=highs, lows=lows, closes=closes, volume=vols, qvol_eff=qvols,
        )
        rep = Z6B.verify_daily_parity(bs30, bs60, syn_panel)
        self.assertEqual(rep["rebucket_30m_vs_60m_mismatches"], 0)
        self.assertEqual(rep["complete_symbol_days_compared"], 2)  # A day 0 & day 1
        self.assertEqual(rep["ohlcv_match_rate"], 1.0)
        self.assertEqual(rep["z6_only_gap_filled_symbol_days"], 1)  # B day 1
        self.assertEqual(rep["ba2_only_partial_boundary_symbol_days"], 1)  # B day 0

        # Inject a 1% close error on A day 1 -> must be caught
        closes_bad = closes.copy()
        closes_bad[1, 0] *= 1.01
        syn_bad = SimpleNamespace(
            symbols=("AUSDT", "BUSDT"),
            index_ms=syn_panel.index_ms,
            opens=opens, highs=highs, lows=lows, closes=closes_bad, volume=vols, qvol_eff=qvols,
        )
        rep_bad = Z6B.verify_daily_parity(bs30, bs60, syn_bad)
        self.assertEqual(rep_bad["field_mismatches"]["close"], 1)
        self.assertLess(rep_bad["ohlc_match_rate"], 1.0)

    def test_load_z6_barset_detects_manifest_tamper(self) -> None:
        df_a = _rows_to_df(_make_1m_rows(self.t0, 2 * 1440 + 1, seed=21))
        b30 = Z6B.aggregate_complete_bars(df_a, 30, self.grid_30, self.stop_ms)
        df30 = pd.concat({"AUSDT": b30}, axis=1)
        p30 = self.tmp / "bars_30m_54.parquet"
        sha30 = Z6B._write_parquet_atomic(df30, p30)
        (self.tmp / "z6_manifest.json").write_text(json.dumps({
            "bar_parquets": {"30m": {"sha256": sha30}}
        }))
        loaded = Z6B.load_z6_barset(30, out_dir=self.tmp)
        self.assertEqual(loaded.symbols, ("AUSDT",))
        self.assertEqual(len(loaded.open_ms), 96)

        # Tamper 1 byte in parquet -> must fail SHA-256 verification
        raw = bytearray(p30.read_bytes())
        raw[-1] ^= 0xFF
        p30.write_bytes(bytes(raw))
        with self.assertRaises(ValueError):
            Z6B.load_z6_barset(30, out_dir=self.tmp)


class Z6MutationTests(unittest.TestCase):
    """Explicit mutation tests: each mutant weakens one safety invariant and MUST be detected."""

    def test_mutant_1_relax_holdout_cutoff_detected(self) -> None:
        # Production blocks 2023-11-07; relaxed mutant allows it -> difference detected
        with self.assertRaises(ValueError):
            Z6A.daily_1m_key("BTCUSDT", "2023-11-07")
        mutant_key = Z6A.daily_1m_key("BTCUSDT", "2023-11-07", max_day="2023-11-07")
        self.assertTrue(mutant_key.endswith("2023-11-07.zip"))

    def test_mutant_2_tampered_checksum_detected(self) -> None:
        body = b"good"
        sidecar = f"{Z6A.sha256_bytes(body)}  A.zip".encode("ascii")
        tampered = b"evil"
        self.assertNotEqual(Z6A.sha256_bytes(tampered), Z6A.sha256_bytes(body))
        with self.assertRaises(ValueError):
            Z6A.verify_checksum_sidecar(sidecar, tampered, "A.zip")

    def test_mutant_3_duplicate_timestamp_detected(self) -> None:
        t0 = int(pd.Timestamp("2022-01-01", tz="UTC").value // 1_000_000)
        rows = _make_1m_rows(t0, 5, seed=31)
        df_dup = _rows_to_df(rows + [rows[-1]])
        with self.assertRaises(ValueError):
            Z6A.validate_1m_frame(df_dup, t0, t0 + Z6A.DAY_MS, "mutant_dup")

    def test_mutant_4_partial_bucket_emission_detected(self) -> None:
        t0 = int(pd.Timestamp("2022-01-01", tz="UTC").value // 1_000_000)
        stop = t0 + 60 * Z6A.MINUTE_MS
        grid = np.arange(t0, stop + 1, 30 * Z6A.MINUTE_MS, dtype=np.int64)
        # Only 15 minutes inside first 30m bucket -> production returns NaN, mutant emits partial bar
        df_partial = _rows_to_df(_make_1m_rows(t0, 15, seed=32))
        prod = Z6B.aggregate_complete_bars(df_partial, 30, grid, stop, require_full_bucket=True)
        mutant = Z6B.aggregate_complete_bars(df_partial, 30, grid, stop, require_full_bucket=False)
        self.assertTrue(np.isnan(prod.loc[t0, "close"]))
        self.assertTrue(np.isfinite(mutant.loc[t0, "close"]))

    def test_mutant_5_causal_open_visibility_leak_detected(self) -> None:
        t0 = int(pd.Timestamp("2022-01-01", tz="UTC").value // 1_000_000)
        stop = t0 + 4 * 30 * Z6A.MINUTE_MS
        grid = np.arange(t0, stop + 1, 30 * Z6A.MINUTE_MS, dtype=np.int64)
        b30 = Z6B.aggregate_complete_bars(_rows_to_df(_make_1m_rows(t0, 121, seed=33)), 30, grid, stop)
        bs = TF.BarSet(
            30 * Z6A.MINUTE_MS, grid[:-1], ("AUSDT",),
            MappingProxyType({f: b30[f].to_numpy()[:-1, None] for f in Z6B.FIELDS}),
        )
        t_query = int(grid[2])  # bar 2 has just opened, NOT closed yet
        prod_count = TF.CausalBars(bs, visibility="close").view(t_query).count
        mutant_count = TF.CausalBars(bs, visibility="open").view(t_query).count
        self.assertEqual(prod_count, 2)
        self.assertEqual(mutant_count, 3)

    def test_mutant_6_unmasked_post_delist_phantom_detected(self) -> None:
        t0 = int(pd.Timestamp("2022-01-01", tz="UTC").value // 1_000_000)
        stop = t0 + 60 * Z6A.MINUTE_MS
        grid = np.arange(t0, stop + 1, 30 * Z6A.MINUTE_MS, dtype=np.int64)
        live = _make_1m_rows(t0, 30, volume=10.0, seed=34)
        phantom = _make_1m_rows(t0 + 30 * Z6A.MINUTE_MS, 30, volume=0.0, seed=35)
        df_raw = _rows_to_df(live + phantom)
        df_clean, n_masked = Z6B.mask_post_delist_phantom(df_raw, t0 + 29 * Z6A.MINUTE_MS, "DEADUSDT")
        self.assertEqual(n_masked, 30)
        prod = Z6B.aggregate_complete_bars(df_clean, 30, grid, stop)
        mutant = Z6B.aggregate_complete_bars(df_raw, 30, grid, stop)
        self.assertTrue(np.isnan(prod.iloc[1]["close"]))
        self.assertTrue(np.isfinite(mutant.iloc[1]["close"]))

    def test_mutant_7_non_binance_url_rejected(self) -> None:
        dl = Z6A.Downloader()
        with self.assertRaises(ValueError):
            dl.get("https://example.com/BTCUSDT-1m-2022-02-26.zip", 1024)


if __name__ == "__main__":
    if not os.environ.get("TRADING_DATA_DIR"):
        raise SystemExit("set TRADING_DATA_DIR")
    unittest.main(verbosity=2)
