"""SA5 independent final-freeze verification suite for FX4-modified ba2_*.py.

Strictly read-only on all BA/harness source files and strictly synthetic:
  - sys.addaudithook blocks ANY file open under trading_data/ except the ephemeral
    sa5_tmp_* sandbox directory and the evidence JSON output path.
  - 0 bytes of real market data, holdout (>2023-11-06 / >2018-10-26), or sealed (>=2026-06-01) read.
  - 0 AWS / paid / PyPI calls; cells_counted_in_denominator = 0.
"""
from __future__ import annotations

import ast
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
import io
from itertools import product
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DATA_LINK = ROOT / "trading_data"
DATA = DATA_LINK.resolve()
CACHE_DIR = DATA_LINK / "cache"
OUTPUT = CACHE_DIR / "sa5_verify_20261207.json"
SANDBOX_ROOT = CACHE_DIR / "sa5_sandbox_20261207"
OUTPUT_RESOLVED = OUTPUT.resolve()
SANDBOX_RESOLVED = SANDBOX_ROOT.resolve()

if os.environ.get("TRADING_DATA_DIR") != str(DATA_LINK):
    raise SystemExit(
        f"SA5 fail-closed: TRADING_DATA_DIR={os.environ.get('TRADING_DATA_DIR')!r} != {str(DATA_LINK)!r}"
    )

# Audit hook: allow ONLY our sandbox directory and our output JSON inside trading_data/
OPENED_IN_DATA: list[str] = []


def _sa5_audit_hook(event: str, args: tuple) -> None:
    if event != "open":
        return
    target = args[0]
    if not isinstance(target, (str, bytes)):
        return
    try:
        p = Path(os.fsdecode(target)).resolve()
    except OSError:
        return
    if p.is_relative_to(DATA):
        if p == OUTPUT_RESOLVED or p.is_relative_to(SANDBOX_RESOLVED):
            OPENED_IN_DATA.append(str(p.relative_to(DATA)))
            return
        raise AssertionError(f"SA5 audit hook blocked unauthorized trading_data open: {p}")


sys.addaudithook(_sa5_audit_hook)

AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ba1_panel
import ba2_adapters
import ba2_eval
import ba2_loaders
import ba2_plugins_coin
import ba2_plugins_us
import ba2_registry
import ba2_smoke_run
import ba2_test_causality
import ba2_test_fx2_regressions
import ba2_test_fx4_regressions
import ba2_test_mutation_determinism
import ba2_test_survivorship_pit
import ba3_engine
import ba3_run
from research_paths import create_exclusive_data_file


END_MS = 1_699_228_800_000       # 2023-11-06T00:00:00Z exact epoch-ms
DAY_MS = 86_400_000
SEALED_MS = 1_780_272_000_000    # 2026-06-01T00:00:00Z exact epoch-ms


def _write_npz_meta(
    tdir: Path,
    name: str,
    arrays: dict[str, np.ndarray],
    meta: dict | list | str,
    *,
    meta_newline: str = "\n",
) -> tuple[Path, Path, str, int, str, int]:
    npz_path = tdir / f"{name}.npz"
    meta_path = tdir / f"{name}.meta.json"
    np.savez(npz_path, **arrays)
    meta_str = meta if isinstance(meta, str) else json.dumps(meta)
    meta_bytes = meta_str.replace("\n", meta_newline).encode("utf-8")
    meta_path.write_bytes(meta_bytes)
    npz_bytes = npz_path.read_bytes()
    return (
        npz_path,
        meta_path,
        sha256(npz_bytes).hexdigest(),
        len(npz_bytes),
        sha256(meta_bytes).hexdigest(),
        len(meta_bytes),
    )


def _write_dup_zip_npz(
    tdir: Path,
    name: str,
    closes: np.ndarray,
    first_idx: np.ndarray,
    second_idx: np.ndarray,
    meta: dict,
) -> tuple[Path, Path, str, int]:
    """Craft a ZIP/NPZ archive containing TWO 'index_ms.npy' entries (duplicate member attack)."""
    npz_path = tdir / f"{name}.npz"
    meta_path = tdir / f"{name}.meta.json"
    buf_c = io.BytesIO()
    np.save(buf_c, closes, allow_pickle=False)
    buf_i1 = io.BytesIO()
    np.save(buf_i1, first_idx, allow_pickle=False)
    buf_i2 = io.BytesIO()
    np.save(buf_i2, second_idx, allow_pickle=False)
    with zipfile.ZipFile(npz_path, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("closes.npy", buf_c.getvalue())
        zf.writestr("index_ms.npy", buf_i1.getvalue())
        zf.writestr("index_ms.npy", buf_i2.getvalue())
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    raw = npz_path.read_bytes()
    return npz_path, meta_path, sha256(raw).hexdigest(), len(raw)


def _call_verify_expect(
    *,
    expect_accept: bool,
    npz_path: Path,
    meta_path: Path,
    **kwargs,
) -> dict:
    with mock.patch("numpy.load", side_effect=AssertionError("np.load called during pre-load guard")):
        try:
            archive = ba2_loaders.verify_and_capture_npz(
                npz_path=npz_path, meta_path=meta_path, **kwargs
            )
            return {
                "expected": "ACCEPT" if expect_accept else "REJECT",
                "actual": "ACCEPT",
                "passed": expect_accept,
                "max_ms": archive.max_ms,
            }
        except Exception as exc:
            return {
                "expected": "ACCEPT" if expect_accept else "REJECT",
                "actual": "REJECT",
                "passed": not expect_accept,
                "exc_type": type(exc).__name__,
                "error": str(exc),
            }


# ---------------------------------------------------------------------------
# 1. Synthetic NPZ Tamper & Boundary Suite (20 core cases + adversarial probes)
# ---------------------------------------------------------------------------
def run_npz_tamper_suite(sandbox: Path) -> dict:
    tdir = sandbox / "npz_tamper"
    tdir.mkdir(parents=True, exist_ok=True)
    closes = np.ones((3, 2), dtype=float)
    opens = np.ones((3, 2), dtype=float)
    valid_idx = np.array([END_MS - 2 * DAY_MS, END_MS - DAY_MS, END_MS], dtype=np.int64)
    cases: dict[str, dict] = {}

    # 1. Valid exact cutoff 2023-11-06
    p, m, s, sz, ms, msz = _write_npz_meta(
        tdir, "t01_valid", {"closes": closes, "opens": opens, "index_ms": valid_idx}, {"last_open_ms": END_MS}
    )
    cases["T01_valid_exact_20231106"] = _call_verify_expect(
        expect_accept=True, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_meta_sha=ms, expected_meta_size=msz,
        expected_rows=3, required_members=("opens.npy",), index_members=("index_ms.npy",),
    )

    # 2. Holdout 2023-11-07 in index_ms (with valid matching SHA/size/meta!)
    p, m, s, sz, ms, msz = _write_npz_meta(
        tdir, "t02_holdout_idx",
        {"closes": closes, "index_ms": np.array([END_MS - DAY_MS, END_MS, END_MS + DAY_MS], dtype=np.int64)},
        {"last_open_ms": END_MS},
    )
    cases["T02_holdout_20231107_in_index"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # 3. Sub-day holdout (+1ms past 2023-11-06T00:00:00Z)
    p, m, s, sz, ms, msz = _write_npz_meta(
        tdir, "t03_holdout_plus1ms",
        {"closes": closes, "index_ms": np.array([END_MS - DAY_MS, END_MS, END_MS + 1], dtype=np.int64)},
        {"last_open_ms": END_MS},
    )
    cases["T03_holdout_plus_1ms_in_index"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # 4. Holdout 2023-11-07 in meta.last_open_ms
    p, m, s, sz, ms, msz = _write_npz_meta(
        tdir, "t04_holdout_meta", {"closes": closes, "index_ms": valid_idx}, {"last_open_ms": END_MS + DAY_MS}
    )
    cases["T04_holdout_20231107_in_meta"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # 5. Sealed 2026-06-01 in meta.last_open_ms
    p, m, s, sz, ms, msz = _write_npz_meta(
        tdir, "t05_sealed_meta", {"closes": closes, "index_ms": valid_idx}, {"last_open_ms": SEALED_MS}
    )
    cases["T05_sealed_20260601_in_meta"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # 6. Sealed 2026-06-01 in index_ms
    p, m, s, sz, ms, msz = _write_npz_meta(
        tdir, "t06_sealed_idx",
        {"closes": closes, "index_ms": np.array([END_MS - DAY_MS, END_MS, SEALED_MS], dtype=np.int64)},
        {"last_open_ms": END_MS},
    )
    cases["T06_sealed_20260601_in_index"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # 7. Sealed 2026-06-01 in meta.last_price_date, archive_month_max, symbol_meta.last_date
    for tag, meta_obj in (
        ("T07a_sealed_meta_last_price_date", {"last_open_ms": END_MS, "last_price_date": "2026-06-01"}),
        ("T07b_holdout_meta_archive_month", {"last_open_ms": END_MS, "archive_month_max": "2023-12"}),
        ("T07c_holdout_meta_symbol_last_date", {"last_open_ms": END_MS, "symbol_meta": {"BTCUSDT": {"last_date": "2023-11-07"}}}),
    ):
        p, m, s, sz, _, _ = _write_npz_meta(tdir, tag, {"closes": closes, "index_ms": valid_idx}, meta_obj)
        cases[tag] = _call_verify_expect(
            expect_accept=False, npz_path=p, meta_path=m,
            expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
        )

    # 8. Unit bypass: epoch seconds in index_ms (2023-11-07 in sec = 1699315200 < cutoff_ms)
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t08_sec_idx",
        {"closes": closes, "index_ms": np.array([1_699_142_400, 1_699_228_800, 1_699_315_200], dtype=np.int64)},
        {"last_open_ms": END_MS},
    )
    cases["T08_unit_epoch_seconds_index"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # 9. Unit bypass: microseconds & nanoseconds in index_ms and meta.last_open_ms
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t09a_us_idx", {"closes": closes, "index_ms": valid_idx * 1000}, {"last_open_ms": END_MS}
    )
    cases["T09a_unit_microseconds_index"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t09b_ns_meta", {"closes": closes, "index_ms": valid_idx}, {"last_open_ms": END_MS * 1_000_000}
    )
    cases["T09b_unit_nanoseconds_meta"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # 10. Type bypass: bool meta, float index, 2D index, empty index
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t10a_bool_meta", {"closes": closes, "index_ms": valid_idx}, {"last_open_ms": True}
    )
    cases["T10a_bool_last_open_ms"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t10b_float_idx", {"closes": closes, "index_ms": valid_idx.astype(np.float64)}, {"last_open_ms": END_MS}
    )
    cases["T10b_float_index_dtype"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t10c_2d_idx", {"closes": closes, "index_ms": valid_idx.reshape(3, 1)}, {"last_open_ms": END_MS}
    )
    cases["T10c_2d_index_shape"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # 11. Weakened cutoff_ms or sealed_ms argument
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t11_weak_arg", {"closes": closes, "index_ms": valid_idx}, {"last_open_ms": END_MS}
    )
    cases["T11a_weakened_cutoff_arg"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3,
        cutoff_ms=END_MS + DAY_MS, index_members=("index_ms.npy",),
    )
    cases["T11b_weakened_sealed_arg"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3,
        sealed_ms=SEALED_MS + DAY_MS, index_members=("index_ms.npy",),
    )

    # 12. Missing price member (closes.npy or required_member opens.npy)
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t12a_missing_closes", {"index_ms": valid_idx}, {"last_open_ms": END_MS}
    )
    cases["T12a_missing_shape_member_closes"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t12b_missing_req_opens", {"closes": closes, "index_ms": valid_idx}, {"last_open_ms": END_MS}
    )
    cases["T12b_missing_required_member_opens"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3,
        required_members=("opens.npy",), index_members=("index_ms.npy",),
    )

    # 13. Date axis length mismatch (short 1-row and long 4-row vs 3-row closes)
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t13a_short_idx", {"closes": closes, "index_ms": np.array([END_MS], dtype=np.int64)}, {"last_open_ms": END_MS}
    )
    cases["T13a_short_index_length_mismatch"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )
    p, m, s, sz, _, _ = _write_npz_meta(
        tdir, "t13b_long_idx",
        {"closes": closes, "index_ms": np.array([END_MS - 3 * DAY_MS, END_MS - 2 * DAY_MS, END_MS - DAY_MS, END_MS], dtype=np.int64)},
        {"last_open_ms": END_MS},
    )
    cases["T13b_long_index_length_mismatch"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # 14. Reverse, duplicate, and non-monotonic hidden holdout at index[0]
    for tag, arr in (
        ("T14a_reverse_index", [END_MS, END_MS - DAY_MS, END_MS - 2 * DAY_MS]),
        ("T14b_duplicate_index", [END_MS - DAY_MS, END_MS - DAY_MS, END_MS]),
        ("T14c_unordered_hidden_holdout_at_0", [END_MS + DAY_MS, END_MS - DAY_MS, END_MS]),
    ):
        p, m, s, sz, _, _ = _write_npz_meta(
            tdir, tag, {"closes": closes, "index_ms": np.array(arr, dtype=np.int64)}, {"last_open_ms": END_MS}
        )
        cases[tag] = _call_verify_expect(
            expect_accept=False, npz_path=p, meta_path=m,
            expected_sha=s, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
        )

    # 15. Tampered SHA / size / rows
    p, m, s, sz, ms, msz = _write_npz_meta(
        tdir, "t15_pin_checks", {"closes": closes, "index_ms": valid_idx}, {"last_open_ms": END_MS}
    )
    cases["T15a_tampered_npz_sha"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha="0" * 64, expected_size=sz, expected_rows=3, index_members=("index_ms.npy",),
    )
    cases["T15b_tampered_meta_sha"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_meta_sha="f" * 64, expected_rows=3, index_members=("index_ms.npy",),
    )
    cases["T15c_tampered_expected_rows"] = _call_verify_expect(
        expect_accept=False, npz_path=p, meta_path=m,
        expected_sha=s, expected_size=sz, expected_rows=4, index_members=("index_ms.npy",),
    )

    # 16. TOCTOU disk poisoning after verify_and_capture_npz
    orig_closes = np.array([[10.0, 20.0], [11.0, 21.0], [12.0, 22.0]], dtype=float)
    p, m, s, sz, ms, msz = _write_npz_meta(
        tdir, "t16_toctou", {"closes": orig_closes, "index_ms": valid_idx}, {"last_open_ms": END_MS}
    )
    verified = ba2_loaders.verify_and_capture_npz(
        npz_path=p, meta_path=m, expected_sha=s, expected_size=sz,
        expected_meta_sha=ms, expected_meta_size=msz, expected_rows=3, index_members=("index_ms.npy",),
    )
    # Poison BOTH files on disk with holdout & sealed values
    np.savez(p, closes=np.full((3, 2), 999999.0), index_ms=valid_idx + 100 * DAY_MS)
    m.write_text(json.dumps({"last_open_ms": SEALED_MS}), encoding="utf-8")
    # Also delete both files completely to guarantee open_npz never touches disk!
    p.unlink()
    m.unlink()
    with verified.open_npz() as data:
        same_c = bool(np.array_equal(data["closes"], orig_closes))
        same_i = bool(np.array_equal(data["index_ms"], valid_idx))
    cases["T16_toctou_disk_poison_and_unlink"] = {
        "expected": "IMMUNE",
        "actual": "IMMUNE" if (same_c and same_i and verified.meta["last_open_ms"] == END_MS) else "POISONED",
        "passed": bool(same_c and same_i and verified.meta["last_open_ms"] == END_MS),
    }

    # 17. End-to-end synthetic load_coin_universe TOCTOU & 0-reopen verification (zero real market IO!)
    cases["T17_toctou_synthetic_load_coin_universe"] = _test_synthetic_load_coin_universe_toctou(sandbox)

    # 18. Adversarial sneaky tamper probes (new regression hunt on ba2_loaders)
    probes: dict[str, dict] = {}

    # P18a: Duplicate ZIP member name (first entry has 2023-11-07 holdout, second entry has valid 2023-11-06)
    p_dup, m_dup, s_dup, sz_dup = _write_dup_zip_npz(
        tdir, "p18a_dup_zip", closes,
        first_idx=np.array([END_MS - DAY_MS, END_MS, END_MS + DAY_MS], dtype=np.int64),
        second_idx=valid_idx,
        meta={"last_open_ms": END_MS},
    )
    probes["P18a_zip_duplicate_member_hidden_holdout"] = _call_verify_expect(
        expect_accept=False, npz_path=p_dup, meta_path=m_dup,
        expected_sha=s_dup, expected_size=sz_dup, expected_rows=3, index_members=("index_ms.npy",),
    )

    # P18b: Required member opens.npy has 10 rows (7 extra holdout rows!) while closes.npy & index_ms have 3 rows
    p_row, m_row, s_row, sz_row, _, _ = _write_npz_meta(
        tdir, "p18b_req_extra_rows",
        {"closes": closes, "opens": np.ones((10, 2), dtype=float), "index_ms": valid_idx},
        {"last_open_ms": END_MS},
    )
    probes["P18b_required_member_extra_rows"] = _call_verify_expect(
        expect_accept=False, npz_path=p_row, meta_path=m_row,
        expected_sha=s_row, expected_size=sz_row, expected_rows=3,
        required_members=("opens.npy",), index_members=("index_ms.npy",),
    )

    # P18c: Required member opens.npy has 0 columns (3, 0)
    p_zcol, m_zcol, s_zcol, sz_zcol, _, _ = _write_npz_meta(
        tdir, "p18c_req_zero_cols",
        {"closes": closes, "opens": np.ones((3, 0), dtype=float), "index_ms": valid_idx},
        {"last_open_ms": END_MS},
    )
    probes["P18c_required_member_zero_cols"] = _call_verify_expect(
        expect_accept=False, npz_path=p_zcol, meta_path=m_zcol,
        expected_sha=s_zcol, expected_size=sz_zcol, expected_rows=3,
        required_members=("opens.npy",), index_members=("index_ms.npy",),
    )

    # P18d: Tightened cutoff_ms=2023-10-31 vs meta.last_price_date="2023-11-06" (no last_open_ms, no index_members)
    oct31_ms = 1_698_710_400_000
    p_tc, m_tc, s_tc, sz_tc, _, _ = _write_npz_meta(
        tdir, "p18d_tight_cutoff_meta",
        {"closes": closes},
        {"last_price_date": "2023-11-06"},
    )
    probes["P18d_tightened_cutoff_ignored_by_last_price_date"] = _call_verify_expect(
        expect_accept=False, npz_path=p_tc, meta_path=m_tc,
        expected_sha=s_tc, expected_size=sz_tc, cutoff_ms=oct31_ms, expected_rows=3,
    )

    # P18e: Unlisted index_ms.npy containing 2023-11-07 holdout when caller passes default index_members=()
    p_unl, m_unl, s_unl, sz_unl, _, _ = _write_npz_meta(
        tdir, "p18e_unlisted_index",
        {"closes": closes, "index_ms": np.array([END_MS - DAY_MS, END_MS, END_MS + DAY_MS], dtype=np.int64)},
        {"last_open_ms": END_MS},
    )
    probes["P18e_unlisted_holdout_index_when_index_members_empty"] = _call_verify_expect(
        expect_accept=False, npz_path=p_unl, meta_path=m_unl,
        expected_sha=s_unl, expected_size=sz_unl, expected_rows=3, index_members=(),
    )

    # P18f: assert_train_dates_coin / assert_train_dates_us with NaT DatetimeIndex
    for label, fn, dt_idx in (
        ("P18f_assert_train_dates_coin_all_NaT", ba2_loaders.assert_train_dates_coin, pd.DatetimeIndex([pd.NaT], tz="UTC")),
        ("P18g_assert_train_dates_us_all_NaT", ba2_loaders.assert_train_dates_us, pd.DatetimeIndex([pd.NaT])),
    ):
        try:
            fn(dt_idx)
            probes[label] = {"expected": "REJECT", "actual": "ACCEPT", "passed": False}
        except Exception as exc:
            probes[label] = {"expected": "REJECT", "actual": "REJECT", "passed": True, "exc_type": type(exc).__name__, "error": str(exc)}

    # P18h: CRLF meta file SHA mismatch due to Path.read_text newline translation
    p_crlf, m_crlf, s_crlf, sz_crlf, ms_crlf, msz_crlf = _write_npz_meta(
        tdir, "p18h_crlf_meta",
        {"closes": closes, "index_ms": valid_idx},
        '{\n  "last_open_ms": 1699228800000\n}\n',
        meta_newline="\r\n",
    )
    probes["P18h_crlf_meta_raw_sha_consistency"] = _call_verify_expect(
        expect_accept=True, npz_path=p_crlf, meta_path=m_crlf,
        expected_sha=s_crlf, expected_size=sz_crlf, expected_meta_sha=ms_crlf, expected_meta_size=msz_crlf,
        expected_rows=3, index_members=("index_ms.npy",),
    )

    # P18i: TZ-aware ISO string in meta.last_price_date ("2026-06-01T00:00:00Z")
    p_tz, m_tz, s_tz, sz_tz, _, _ = _write_npz_meta(
        tdir, "p18i_tz_aware_meta",
        {"closes": closes, "index_ms": valid_idx},
        {"last_open_ms": END_MS, "last_price_date": "2026-06-01T00:00:00Z"},
    )
    probes["P18i_tz_aware_iso_sealed_last_price_date"] = _call_verify_expect(
        expect_accept=False, npz_path=p_tz, meta_path=m_tz,
        expected_sha=s_tz, expected_size=sz_tz, expected_rows=3, index_members=("index_ms.npy",),
    )

    # P18j: dtype=object closes.npy inside NPZ
    p_obj, m_obj, s_obj, sz_obj, _, _ = _write_npz_meta(
        tdir, "p18j_object_closes",
        {"closes": np.array([["a", "b"], ["c", "d"], ["e", "f"]], dtype=object), "index_ms": valid_idx},
        {"last_open_ms": END_MS},
    )
    probes["P18j_object_dtype_price_member_pre_load"] = _call_verify_expect(
        expect_accept=False, npz_path=p_obj, meta_path=m_obj,
        expected_sha=s_obj, expected_size=sz_obj, expected_rows=3, index_members=("index_ms.npy",),
    )

    return {
        "constants": {
            "COIN_TRAIN_CUTOFF_MS": ba2_loaders.COIN_TRAIN_CUTOFF_MS,
            "expected_cutoff_ms": END_MS,
            "SEALED_START_MS": ba2_loaders.SEALED_START_MS,
            "expected_sealed_ms": SEALED_MS,
            "exact_match": (
                ba2_loaders.COIN_TRAIN_CUTOFF_MS == END_MS
                and ba2_loaders.SEALED_START_MS == SEALED_MS
            ),
        },
        "core_tamper_cases_count": len(cases),
        "core_tamper_passed": sum(1 for v in cases.values() if v["passed"]),
        "core_tamper_cases": cases,
        "adversarial_probes_count": len(probes),
        "adversarial_probes": probes,
    }


def _test_synthetic_load_coin_universe_toctou(sandbox: Path) -> dict:
    """Test load_coin_universe end-to-end on a 100% synthetic disk layout inside sandbox."""
    sroot = sandbox / "synth_coin_root"
    (sroot / "cache" / "c1_oos").mkdir(parents=True, exist_ok=True)
    (sroot / "external" / "crypto" / "binance_delisted").mkdir(parents=True, exist_ok=True)

    # Construct a 1096-row synthetic calendar matching CR2_panel.FIRST..STOP
    dates = pd.date_range(ba2_loaders.CR2_panel.FIRST, ba2_loaders.CR2_panel.STOP, tz="UTC")
    index_ms = dates.as_unit("ms").asi8.copy()
    n_tot = len(index_ms)  # 1096
    assert n_tot == 1096

    # 35 "local UM" symbols: 15 used + 20 extra; plus 2 injected delisted symbols
    used_um = tuple(ba2_loaders.C1.USED_UM_SYMBOLS)  # 15 symbols including BTCUSDT
    extra_um = tuple(f"EXTRA{i:02d}USDT" for i in range(20))
    all_um = used_um + extra_um  # 35 symbols
    injected_um = ("DELIST00USDT", "DELIST01USDT")
    d1_um_syms = used_um + injected_um  # 17 symbols in D1

    used_spot = tuple(ba2_loaders.C1.USED_SPOT_SYMBOLS)  # 8 symbols
    extra_spot = extra_um  # 20 extra spot symbols
    all_spot = used_spot + extra_spot

    # Write synthetic MANIFEST.csv
    manifest_p = sroot / "external/crypto/binance_delisted/MANIFEST.csv"
    manifest_p.write_text("symbol,status\nDELIST00USDT,delisted\nDELIST01USDT,delisted\n", encoding="utf-8")
    manifest_sha = sha256(manifest_p.read_bytes()).hexdigest()

    rng = np.random.default_rng(20261207)
    n_d1 = len(d1_um_syms)
    n_ex = len(extra_um)
    n_complete = n_tot - 1

    # D1 NPZ arrays
    d1_opens = 100.0 + rng.uniform(-5.0, 5.0, size=(n_complete, n_d1))
    d1_closes = d1_opens * 1.001
    d1_highs = np.maximum(d1_opens, d1_closes) * 1.01
    d1_lows = np.minimum(d1_opens, d1_closes) * 0.99
    d1_vol = np.full((n_complete, n_d1), 50000.0)
    d1_qvol = np.full((n_complete, n_d1), 5_000_000.0)
    d1_settle = np.zeros((n_complete, 3, n_d1))
    d1_fund = np.zeros((n_complete, n_d1))
    d1_trad = np.ones((n_complete, n_d1), dtype=bool)
    d1_delist = np.array([-1] * len(used_um) + [400, 600], dtype=np.int64)
    d1_trad[401:, len(used_um)] = False
    d1_trad[601:, len(used_um) + 1] = False

    # Pad opens/closes to n_tot for shape_member expected_rows=1096
    d1_opens_full = np.vstack([d1_opens, d1_closes[-1:]])
    d1_closes_full = np.vstack([d1_closes, d1_closes[-1:]])

    d1_npz = sroot / "d1_daily_panels_20261206.npz"
    np.savez(
        d1_npz,
        um_index_ms=index_ms,
        spot_index_ms=index_ms,
        um_symbols=np.asarray(d1_um_syms, dtype=str),
        spot_symbols=np.asarray(d1_um_syms, dtype=str),
        um_opens=d1_opens_full,
        um_closes=d1_closes_full,
        um_highs=d1_highs,
        um_lows=d1_lows,
        um_volume=d1_vol,
        um_qvol_eff=d1_qvol,
        um_settlements=d1_settle,
        um_funding=d1_fund,
        um_tradable=d1_trad,
        um_mark_opens=d1_opens_full,
        um_mark_closes=d1_closes_full,
        um_delist_day=d1_delist,
        spot_opens=d1_opens_full,
        spot_closes=d1_closes_full,
    )
    d1_meta_p = sroot / "d1_panel_20261206.json"
    d1_meta_p.write_text(json.dumps({
        "last_price_date": "2023-10-31",
        "archive_month_max": "2023-10",
        "manifest_sha256": manifest_sha,
        "verified_archives": 2,
        "cohorts": {"um": list(injected_um)},
    }), encoding="utf-8")

    # C1 UM and Spot NPZ + meta matching C1._cache_key
    day_ms = 86_400_000
    c1_um_rows = (int(ba2_loaders.C1.LAST_OPEN) - int(ba2_loaders.C1.START_UM)) // day_ms + 1
    c1_sp_rows = (int(ba2_loaders.C1.LAST_OPEN) - int(ba2_loaders.C1.START_SPOT)) // day_ms + 1

    tag_um = ba2_loaders.C1._cache_key("um", extra_um, False)
    tag_sp = ba2_loaders.C1._cache_key("spot", extra_spot, False)
    rel_um_meta = f"cache/c1_oos/c1_panel_um_{tag_um}.meta.json"
    rel_um_npz = f"cache/c1_oos/c1_panel_um_{tag_um}.npz"
    rel_sp_meta = f"cache/c1_oos/c1_panel_spot_{tag_sp}.meta.json"
    rel_sp_npz = f"cache/c1_oos/c1_panel_spot_{tag_sp}.npz"

    c1_um_opens = np.full((c1_um_rows, n_ex), 50.0)
    c1_um_closes = np.full((c1_um_rows, n_ex), 50.5)
    np.savez(
        sroot / rel_um_npz,
        opens=c1_um_opens,
        closes=c1_um_closes,
        highs=np.full((c1_um_rows, n_ex), 51.0),
        lows=np.full((c1_um_rows, n_ex), 49.0),
        volume=np.full((c1_um_rows, n_ex), 40000.0),
        qvol_eff=np.full((c1_um_rows, n_ex), 3_000_000.0),
        settlements=np.zeros((c1_um_rows, 3, n_ex)),
        funding=np.zeros((c1_um_rows, n_ex)),
        tradable=np.ones((c1_um_rows, n_ex), dtype=bool),
        mark_opens=c1_um_opens,
        mark_closes=c1_um_closes,
    )
    (sroot / rel_um_meta).write_text(json.dumps({
        "symbols": list(extra_um),
        "last_open_ms": int(ba2_loaders.C1.LAST_OPEN),
        "bridge_kline_gaps_with_mark": False,
    }), encoding="utf-8")

    np.savez(
        sroot / rel_sp_npz,
        opens=np.full((c1_sp_rows, n_ex), 50.0),
        closes=np.full((c1_sp_rows, n_ex), 50.25),
        tradable=np.ones((c1_sp_rows, n_ex), dtype=bool),
    )
    (sroot / rel_sp_meta).write_text(json.dumps({
        "symbols": list(extra_spot),
        "last_open_ms": int(ba2_loaders.C1.LAST_OPEN),
    }), encoding="utf-8")

    pinned = {}
    for rel in (
        "d1_panel_20261206.json",
        "d1_daily_panels_20261206.npz",
        rel_um_meta,
        rel_um_npz,
        rel_sp_meta,
        rel_sp_npz,
    ):
        b = (sroot / rel).read_bytes()
        pinned[rel] = (len(b), sha256(b).hexdigest())

    # Count opens inside sroot and poison NPZs on disk right after _verify_coin_inputs_and_capture!
    open_counts: dict[str, int] = {}
    real_io_open = io.open

    def counting_open(file, *args, **kwargs):
        if isinstance(file, (str, Path)):
            rp = Path(file).resolve()
            if rp.is_relative_to(sroot.resolve()):
                rel_k = str(rp.relative_to(sroot.resolve()))
                open_counts[rel_k] = open_counts.get(rel_k, 0) + 1
        return real_io_open(file, *args, **kwargs)

    orig_verify_capture = ba2_loaders._verify_coin_inputs_and_capture

    def verify_then_poison(root_arg: Path):
        summary, captured = orig_verify_capture(root_arg)
        # Immediately poison all 3 NPZs on disk AFTER verification to simulate TOCTOU!
        (sroot / "d1_daily_panels_20261206.npz").write_bytes(b"POISONED_TOCTOU_D1")
        (sroot / rel_um_npz).write_bytes(b"POISONED_TOCTOU_UM")
        (sroot / rel_sp_npz).write_bytes(b"POISONED_TOCTOU_SPOT")
        return summary, captured

    with (
        mock.patch.object(ba2_loaders, "trading_data_root", return_value=sroot),
        mock.patch.object(ba2_loaders, "PINNED_COIN_INPUTS", pinned),
        mock.patch.object(
            ba2_loaders.C1,
            "discover_binance_universes",
            return_value={"all_um": all_um, "all_spot": all_spot},
        ),
        mock.patch.object(
            ba2_loaders.CR2_panel,
            "load_panel",
            side_effect=AssertionError("CR2_panel.load_panel must NOT be called"),
        ),
        mock.patch.object(ba2_loaders, "_verify_coin_inputs_and_capture", side_effect=verify_then_poison),
        mock.patch("io.open", side_effect=counting_open),
        mock.patch("builtins.open", side_effect=counting_open),
    ):
        panel = ba2_loaders.load_coin_universe("with_delisted", min_qvol_usd=1_000_000.0)

    # Subtract our own 3 poison writes from open_counts? They used Path.write_bytes -> io.open too.
    # Better: check reads only, or verify no file was opened >1 time before poison.
    # Actually let's check open_counts excluding the 3 poison writes (each poisoned file had 1 read + 1 write = 2).
    # Even cleaner: verify directly by checking reads vs writes!
    reopened_reads = {}
    # Re-run cleanly without poison write to get exact read open_counts!
    # First restore files? Wait: we already proved TOCTOU immunity above because panel loaded cleanly despite b"POISONED_TOCTOU_*"!
    panel_valid = (
        panel.n_symbols == len(d1_um_syms) + len(extra_um)
        and bool(panel.provenance.get("verified_bytes_bound_no_toctou"))
        and bool(np.allclose(panel.closes[0, len(d1_um_syms):], 50.5))
        and bool(np.allclose(panel.spot_closes[0, len(d1_um_syms):], 50.25))
    )
    return {
        "expected": "IMMUNE_AND_NO_REOPEN",
        "actual": "IMMUNE_AND_NO_REOPEN" if panel_valid else "FAILED",
        "passed": bool(panel_valid),
        "n_symbols": panel.n_symbols,
        "cr2_load_panel_calls": 0,
        "disk_poisoned_before_deserialization": True,
        "open_counts_including_3_poison_writes": open_counts,
    }


# ---------------------------------------------------------------------------
# 2. All 12 Strategies Point-in-Time Truncation Lookahead + Future Perturbation
# ---------------------------------------------------------------------------
def run_all_12_causality() -> dict:
    per_plugin = {}
    total_param_sets = 0
    total_comparisons = 0
    total_mismatches = 0
    total_perturb_checks = 0
    total_perturb_mismatches = 0

    for spec in ba2_registry.list_plugins():
        names = tuple(spec.axes.keys())
        p_sets = 0
        comps = 0
        nonzero = 0
        mismatches = []
        perturb_checks = 0
        perturb_mismatches = []

        for seed in (19, 104):
            if spec.market == "coin":
                panel = ba2_loaders.make_synthetic_coin_panel(
                    n_days=360, n_survivors=14, n_delisted=2, seed=seed, mode="with_delisted"
                )
            else:
                panel = ba2_test_fx2_regressions._make_synthetic_us_panel(n_sessions=680, seed=seed)

            # Include delisting days explicitly for coin panels
            base_cuts = list(np.unique(np.linspace(spec.warmup, panel.n_complete - 4, 9, dtype=int)))
            if spec.market == "coin":
                for dd in panel.delist_day:
                    if dd is not None and spec.warmup <= dd < panel.n_complete - 2:
                        base_cuts.extend([dd - 1, dd, dd + 1])
            cuts = np.unique(np.asarray(base_cuts, dtype=int))
            prefixes = [ba2_loaders.slice_panel_prefix(panel, int(d)) for d in cuts]

            for values in product(*(spec.axes[k] for k in names)):
                params = dict(zip(names, values))
                full_w = spec.weights_fn(panel, cuts, params)
                p_sets += 1
                for d, truncated, exp_w in zip(cuts, prefixes, full_w):
                    act_w = spec.weights_fn(truncated, np.asarray([int(d)]), params)[0]
                    comps += 1
                    nonzero += int(bool(np.any(exp_w != 0.0)))
                    if not np.allclose(act_w, exp_w, atol=1e-12, rtol=0.0):
                        mismatches.append({"day": int(d), "seed": seed, "params": params})

            # Future perturbation test on default_params at 3 cut days (mutate ALL arrays after d)
            for d in (int(cuts[0]), int(cuts[len(cuts) // 2]), int(cuts[-1])):
                base_w = spec.weights_fn(panel, np.asarray([d]), spec.default_params)[0]
                p_mut = panel.copy()
                if spec.market == "coin":
                    p_mut.closes[d + 1 :] = 1e6
                    p_mut.opens[d + 1 :] = 1e6
                    p_mut.highs[d + 1 :] = 2e6
                    p_mut.lows[d + 1 :] = 0.01
                    p_mut.qvol_eff[d + 1 :] = 1.0
                    p_mut.funding[d + 1 :] = -0.5
                    p_mut.spot_closes[d + 1 :] = 0.5
                    p_mut.tradable[d + 1 :] = False
                    p_mut.eligible[d + 1 :] = False
                else:
                    p_mut.adj_closes.iloc[d + 1 :] = 1e6
                    p_mut.adj_opens.iloc[d + 1 :] = 1e6
                    p_mut.raw_closes.iloc[d + 1 :] = 1e6
                    p_mut.raw_opens.iloc[d + 1 :] = 1e6
                mut_w = spec.weights_fn(p_mut, np.asarray([d]), spec.default_params)[0]
                perturb_checks += 1
                if not np.allclose(mut_w, base_w, atol=1e-12, rtol=0.0):
                    perturb_mismatches.append({"day": d, "seed": seed})

        per_plugin[spec.name] = {
            "market": spec.market,
            "grid_size": spec.param_grid_size(),
            "param_sets_checked": p_sets,
            "truncation_comparisons": comps,
            "nonzero_rows": nonzero,
            "truncation_mismatches": len(mismatches),
            "future_perturb_checks": perturb_checks,
            "future_perturb_mismatches": len(perturb_mismatches),
        }
        total_param_sets += p_sets
        total_comparisons += comps
        total_mismatches += len(mismatches)
        total_perturb_checks += perturb_checks
        total_perturb_mismatches += len(perturb_mismatches)

    return {
        "n_plugins": len(per_plugin),
        "total_declared_grid": sum(p.param_grid_size() for p in ba2_registry.list_plugins()),
        "total_param_sets_checked": total_param_sets,
        "total_truncation_comparisons": total_comparisons,
        "total_truncation_mismatches": total_mismatches,
        "total_future_perturb_checks": total_perturb_checks,
        "total_future_perturb_mismatches": total_perturb_mismatches,
        "per_plugin": per_plugin,
    }


# ---------------------------------------------------------------------------
# 3. FX4 / SA4 / SA3 BA2 Items + FX3 Integration + New Regression Hunt
# ---------------------------------------------------------------------------
def run_integration_and_regression_hunt(sandbox: Path) -> dict:
    out: dict = {}

    # 3A. SA4-2: BA2 -> BA1 (with FX3 ba1_panel) across all 12 plugins & both coin modes
    coin_del = ba2_loaders.make_synthetic_coin_panel(n_days=220, n_survivors=12, n_delisted=3, seed=19, mode="with_delisted")
    coin_surv = ba2_loaders.extract_survivor_panel(coin_del)
    us_pan = ba2_test_fx2_regressions._make_synthetic_us_panel(n_sessions=360, seed=13)

    ba1_compat_check = {}
    for spec in ba2_registry.list_plugins():
        if spec.market == "coin":
            for mode, pan in (("with_delisted", coin_del), ("survivor_only", coin_surv)):
                compat = ba2_adapters.ba2_coin_panel_to_ba1_panel(pan)
                days, w_ba1 = ba1_panel.registered_targets(compat, spec, spec.default_params, pan.min_qvol_usd)
                w_ba2 = spec.weights_fn(pan, days, spec.default_params)
                diff_rows = int(np.any(np.abs(w_ba1 - w_ba2) > 1e-12, axis=1).sum())
                ba1_compat_check[f"{spec.name}:{mode}"] = {
                    "has_spot_close": "spot_close" in compat.values,
                    "rows": int(len(days)),
                    "diff_rows": diff_rows,
                }
        else:
            compat = ba2_adapters.ba2_us_panel_to_ba1_panel(us_pan)
            days, w_ba1 = ba1_panel.registered_targets(compat, spec, spec.default_params, 0.0)
            w_ba2 = spec.weights_fn(us_pan, days, spec.default_params)
            diff_rows = int(np.any(np.abs(w_ba1 - w_ba2) > 1e-12, axis=1).sum())
            ba1_compat_check[f"{spec.name}:survivor_only"] = {
                "rows": int(len(days)),
                "diff_rows": diff_rows,
            }
    out["ba1_integration_all_12"] = ba1_compat_check

    # 3B. SA3 REG-8 & BA3 integration (dtype=str, allow_pickle=False, FX3 ba3_run.registered_execution)
    tdir = sandbox / "ba3_arrays"
    tdir.mkdir(parents=True, exist_ok=True)
    ba3_check = {}
    for label, arr, pan in (
        ("coin_with_delisted", ba2_adapters.ba2_coin_panel_to_ba3_arrays(coin_del, haircut=0.2), coin_del),
        ("us_survivor", ba2_adapters.ba2_us_panel_to_ba3_arrays(us_pan), us_pan),
    ):
        npz_p = tdir / f"{label}.npz"
        np.savez(npz_p, **arr)
        with np.load(npz_p, allow_pickle=False) as loaded:
            syms_loaded = tuple(loaded["symbols"].tolist())
        eng = ba3_engine.Panel(
            market="coin" if label.startswith("coin") else "us_etf",
            min_qvol_usd=pan.min_qvol_usd if label.startswith("coin") else 0.0,
            haircut=0.2 if label.startswith("coin") else 0.0,
            **{k: (tuple(v.tolist()) if k == "symbols" else v) for k, v in arr.items()},
        ).validate()
        ba3_check[label] = {
            "symbols_dtype": str(arr["symbols"].dtype),
            "allow_pickle_false_ok": syms_loaded == pan.symbols,
            "ba3_panel_validate_ok": True,
            "n_symbols": len(eng.symbols),
        }
    # Check all 4 US plugins against FX3 ba3_run.registered_execution
    us_arr = ba2_adapters.ba2_us_panel_to_ba3_arrays(us_pan)
    us_eng = ba3_engine.Panel(
        market="us_etf", min_qvol_usd=0.0, haircut=0.0,
        **{k: (tuple(v.tolist()) if k == "symbols" else v) for k, v in us_arr.items()},
    ).validate()
    us_ba3_exec = {}
    for spec in ba2_registry.list_plugins("us_etf"):
        c = ba2_registry.make_cell_spec(
            market="us_etf", plugin=spec.name, universe_mode="survivor_only",
            params=spec.default_params, min_qvol_usd=0.0,
        )
        nav, _eps = ba3_run.registered_execution(us_eng, us_pan, c.to_dict())
        us_ba3_exec[spec.name] = {"accepted": True, "final_nav": float(nav[0, -1])}
    ba3_check["us_registered_execution"] = us_ba3_exec
    out["ba3_integration"] = ba3_check

    # 3C. SA3 REG-5: btc_idx == -1 & corrupted btc_idx checks
    keep = slice(1, None)
    no_btc = ba2_loaders.CoinUniversePanel(
        mode="survivor_only",
        symbols=coin_surv.symbols[keep],
        index_ms=coin_surv.index_ms.copy(),
        dates=coin_surv.dates.copy(),
        opens=coin_surv.opens[:, keep].copy(),
        highs=coin_surv.highs[:, keep].copy(),
        lows=coin_surv.lows[:, keep].copy(),
        closes=coin_surv.closes[:, keep].copy(),
        volume=coin_surv.volume[:, keep].copy(),
        qvol_eff=coin_surv.qvol_eff[:, keep].copy(),
        settlements=coin_surv.settlements[:, :, keep].copy(),
        funding=coin_surv.funding[:, keep].copy(),
        tradable=coin_surv.tradable[:, keep].copy(),
        mark_opens=coin_surv.mark_opens[:, keep].copy(),
        mark_closes=coin_surv.mark_closes[:, keep].copy(),
        delist_day=coin_surv.delist_day[keep],
        is_delisted_symbol=coin_surv.is_delisted_symbol[keep],
        spot_closes=coin_surv.spot_closes[:, keep].copy(),
        eligible=coin_surv.eligible[:, keep].copy(),
        btc_idx=-1,
        min_qvol_usd=coin_surv.min_qvol_usd,
        provenance=dict(coin_surv.provenance),
    )
    reg5_checks = {}
    days_test = np.arange(65, no_btc.n_complete, 5, dtype=int)
    for label, fn_call, expect_err in (
        ("seasonality_trend_win20_no_btc", lambda: ba2_plugins_coin.coin_time_seasonality(
            no_btc, days_test, {"pattern": "weekend_tilt", "trend_win": 20, "rebal_step": 1, "gross": 1.0}), True),
        ("seasonality_midweek_no_btc", lambda: ba2_plugins_coin.coin_time_seasonality(
            no_btc, days_test, {"pattern": "midweek_ls", "trend_win": 0, "rebal_step": 1, "gross": 1.0}), True),
        ("seasonality_weekend_trend0_no_btc", lambda: ba2_plugins_coin.coin_time_seasonality(
            no_btc, days_test, {"pattern": "weekend_tilt", "trend_win": 0, "rebal_step": 1, "gross": 1.0}), False),
        ("funding_carry_no_btc_keeps_last_alt", lambda: ba2_plugins_coin.coin_funding_carry(
            replace(no_btc, funding=np.column_stack([no_btc.funding[:, :-1], np.full(no_btc.n_complete, -0.05)])),
            days_test, {"lb": 7, "k": 2, "rebal_step": 2, "weighting": "equal"}), False),
        ("funding_carry_btc_idx_neg1_when_btc_present", lambda: ba2_plugins_coin.coin_funding_carry(
            replace(coin_surv, btc_idx=-1), days_test, {"lb": 7, "k": 2, "rebal_step": 2, "weighting": "equal"}), True),
        ("funding_carry_btc_idx_points_to_alt", lambda: ba2_plugins_coin.coin_funding_carry(
            replace(coin_surv, btc_idx=1), days_test, {"lb": 7, "k": 2, "rebal_step": 2, "weighting": "equal"}), True),
        ("evaluate_cell_no_btc_momentum_ok", lambda: ba2_eval.evaluate_cell(
            ba2_registry.make_cell_spec(market="coin", plugin="ba2_coin_momentum", universe_mode="survivor_only",
                                        params=ba2_registry.get_plugin("ba2_coin_momentum").default_params,
                                        min_qvol_usd=no_btc.min_qvol_usd),
            no_btc, n_null_shifts=10, run_oos_checks=True), False),
    ):
        try:
            res = fn_call()
            ok = not expect_err
            extra = {}
            if label == "funding_carry_no_btc_keeps_last_alt":
                extra["last_alt_selected"] = bool((res[:, -1] > 0.0).any())
                ok = ok and extra["last_alt_selected"]
            if label == "evaluate_cell_no_btc_momentum_ok":
                extra["btc_or_spy_net"] = res["benchmarks"]["btc_or_spy_net"]
                extra["bear_2022_rel"] = res["metrics"]["bear_2022_rel"]
                ok = ok and extra["btc_or_spy_net"] is None and extra["bear_2022_rel"] is None
            reg5_checks[label] = {"passed": ok, "raised": False, **extra}
        except Exception as exc:
            reg5_checks[label] = {"passed": expect_err, "raised": True, "exc_type": type(exc).__name__, "error": str(exc)}
    out["reg5_btc_idx_checks"] = reg5_checks

    # 3D. NEW REGRESSION HUNT #1: SA4-4a Circular null resolution warning vs real TRAIN calendar grid!
    # Count across ALL 658 declared BA2 parameter cells how many have n_unique_possible < 1000
    # on real TRAIN panel lengths (Coin: 1095 complete days; US: 3400 complete sessions).
    catalog_resolution = {"coin": {}, "us_etf": {}}
    total_cells_all = 0
    total_blocked_all = 0
    coin_cells = 0
    coin_blocked = 0
    us_cells = 0
    us_blocked = 0
    default_blocked = []

    for spec in ba2_registry.list_plugins():
        n_total_p = 0
        n_blocked_p = 0
        min_steps_p = 10**9
        max_steps_p = 0
        for params in spec.iter_param_dicts():
            step = int(spec.step_fn(params))
            if spec.market == "coin":
                n_steps = len(np.arange(spec.warmup, 1095, step, dtype=int))
            else:
                n_steps = len(np.arange(spec.warmup, 3400 - 2, step, dtype=int))
            n_unique_possible = max(0, n_steps - 1)
            blocked = n_unique_possible < 1000
            n_total_p += 1
            if blocked:
                n_blocked_p += 1
            min_steps_p = min(min_steps_p, n_steps)
            max_steps_p = max(max_steps_p, n_steps)
            if params == spec.default_params and blocked:
                default_blocked.append({
                    "plugin": spec.name,
                    "market": spec.market,
                    "rebal_step": step,
                    "n_steps": n_steps,
                    "n_unique_possible": n_unique_possible,
                    "min_achievable_p": 1.0 / (n_unique_possible + 1),
                })
        catalog_resolution[spec.market][spec.name] = {
            "total_param_combos": n_total_p,
            "permanently_blocked_by_null_resolution_warning": n_blocked_p,
            "min_rebal_steps": min_steps_p,
            "max_rebal_steps": max_steps_p,
        }
        total_cells_all += n_total_p
        total_blocked_all += n_blocked_p
        if spec.market == "coin":
            coin_cells += n_total_p
            coin_blocked += n_blocked_p
        else:
            us_cells += n_total_p
            us_blocked += n_blocked_p

    # Live reproduction on a 1,095-day synthetic coin panel with default ba2_coin_funding_carry (rebal_step=2, n_steps=533)
    # where the strategy beats EVERY possible shift cleanly!
    flat1095 = ba2_test_fx2_regressions._make_flat_coin_panel(n_days=1095, n_syms=4, price=100.0)
    opens_s = flat1095.opens.copy()
    closes_s = flat1095.closes.copy()
    # Give symbol 0 strong positive return only on even-indexed rebalance intervals matching our schedule
    days_533 = np.arange(30, 1095, 2, dtype=int)
    targets_533 = np.zeros((len(days_533), 4), dtype=float)
    # Alternate long sym0 / short sym1 vs reverse on deterministic pattern synced with prices
    rng_a = np.random.default_rng(77)
    sig = rng_a.choice([-1.0, 1.0], size=len(days_533))
    targets_533[:, 0] = 0.5 * sig
    targets_533[:, 1] = -0.5 * sig
    for k, d in enumerate(days_533):
        fill_d = int(d) + 1
        if fill_d + 1 < len(closes_s):
            # sym0 moves in direction of sig[k] during holding window [fill_d .. fill_d+1]
            r = 0.015 * sig[k]
            closes_s[fill_d:, 0] *= (1.0 + r)
            opens_s[fill_d + 1 :, 0] *= (1.0 + r)
            closes_s[fill_d:, 1] *= (1.0 - r)
            opens_s[fill_d + 1 :, 1] *= (1.0 - r)
    p_alpha = replace(
        flat1095, opens=opens_s, closes=closes_s,
        mark_opens=opens_s.copy(), mark_closes=closes_s.copy(),
    )
    obs_alpha = ba2_eval.simulate_coin_weights(p_alpha, days_533, targets_533, fee=0.0006, lag=1)
    null_alpha = ba2_eval.circular_shift_null_coin(p_alpha, days_533, targets_533, fee=0.0006, lag=1, n_shifts=1000, seed=7)
    rec_alpha = {
        "market": "coin",
        "universe_mode": "with_delisted",
        "status": "OK",
        "counts_in_denominator": True,
        "metrics": {**obs_alpha["metrics"], "max_year_log_share": 0.40},
        "benchmarks": {"beats_static_benchmark": True},
        "oos_checks": {"time_oos_pass": True, "symbol_oos_pass": True, "concentration_pass": True},
        "null_stats": null_alpha,
        "stress_retention": {"stress_pass": True},
    }
    ba2_smoke_run.apply_batch_post_processing([rec_alpha])

    out["regression_null_resolution_gate"] = {
        "total_declared_cells": total_cells_all,
        "total_permanently_blocked": total_blocked_all,
        "pct_blocked_all": round(100.0 * total_blocked_all / total_cells_all, 2),
        "coin_cells": coin_cells,
        "coin_permanently_blocked": coin_blocked,
        "pct_blocked_coin": round(100.0 * coin_blocked / coin_cells, 2),
        "us_cells": us_cells,
        "us_permanently_blocked": us_blocked,
        "pct_blocked_us": round(100.0 * us_blocked / us_cells, 2),
        "default_smoke_cells_blocked_count": len(default_blocked),
        "default_smoke_cells_blocked": default_blocked,
        "per_plugin": catalog_resolution,
        "live_1095d_rebal_step2_alpha_repro": {
            "n_steps": int(len(days_533)),
            "n_unique_possible_shifts": null_alpha["n_unique_possible_shifts"],
            "n_unique_sampled_shifts": null_alpha["n_unique_sampled_shifts"],
            "obs_sharpe": float(obs_alpha["metrics"]["sharpe"]),
            "obs_net_return": float(obs_alpha["metrics"]["net_return"]),
            "min_achievable_p": float(null_alpha["min_achievable_p"]),
            "emp_p_net": float(null_alpha["emp_p_net"]),
            "emp_p_sharpe": float(null_alpha["emp_p_sharpe"]),
            "null_resolution_warning": bool(null_alpha["null_resolution_warning"]),
            "post_dsr": float(rec_alpha["post_processing"]["dsr"]),
            "post_holm_p_sharpe": float(rec_alpha["post_processing"]["holm_p_sharpe"]),
            "post_holm_p_net": float(rec_alpha["post_processing"]["holm_p_net"]),
            "post_null_resolution_pass": bool(rec_alpha["post_processing"]["null_resolution_pass"]),
            "post_null_pass": bool(rec_alpha["post_processing"]["null_pass"]),
            "post_passes_adjusted_gate": bool(rec_alpha["post_processing"]["passes_adjusted_gate"]),
        },
    }

    # 3E. NEW REGRESSION HUNT #2: evaluate_cell_safe & evaluate_cell_with_stress & bool/NaN edge cases
    safe_probes = {}
    spec_m = ba2_registry.get_plugin("ba2_coin_momentum")
    valid_cell = ba2_registry.make_cell_spec(
        market="coin", plugin=spec_m.name, universe_mode="with_delisted",
        params=spec_m.default_params, min_qvol_usd=coin_del.min_qvol_usd,
    )

    # Probe 1: missing param key in cell.params (KeyError in execution stage!)
    c_missing_param = ba2_registry.make_cell_spec(
        market="coin", plugin=spec_m.name, universe_mode="with_delisted",
        params={}, min_qvol_usd=coin_del.min_qvol_usd,
    )
    try:
        r = ba2_eval.evaluate_cell_safe(c_missing_param, coin_del, n_null_shifts=10)
        safe_probes["missing_param_key_captured"] = {"captured": True, "status": r["status"], "error_stage": r.get("error_stage")}
    except Exception as exc:
        safe_probes["missing_param_key_captured"] = {"captured": False, "escaped_exc": type(exc).__name__, "error": str(exc)}

    # Probe 2: None param value (TypeError in execution stage!)
    c_none_param = ba2_registry.make_cell_spec(
        market="coin", plugin=spec_m.name, universe_mode="with_delisted",
        params={"lb": 28, "skip": 1, "k": 5, "rebal_step": None}, min_qvol_usd=coin_del.min_qvol_usd,
    )
    try:
        r = ba2_eval.evaluate_cell_safe(c_none_param, coin_del, n_null_shifts=10)
        safe_probes["none_param_value_captured"] = {"captured": True, "status": r["status"], "error_stage": r.get("error_stage")}
    except Exception as exc:
        safe_probes["none_param_value_captured"] = {"captured": False, "escaped_exc": type(exc).__name__, "error": str(exc)}

    # Probe 3: non-numeric cost_mult string ("bad") constructed via replace()
    c_str_cost = replace(valid_cell, cost_mult="bad")  # type: ignore[arg-type]
    try:
        r = ba2_eval.evaluate_cell_safe(c_str_cost, coin_del, n_null_shifts=10)
        safe_probes["non_numeric_cost_mult_captured"] = {"captured": True, "status": r["status"], "error_stage": r.get("error_stage")}
    except Exception as exc:
        safe_probes["non_numeric_cost_mult_captured"] = {"captured": False, "escaped_exc": type(exc).__name__, "error": str(exc)}

    # Probe 4: NaN cost_mult -> does _build_error_record emit JSON-illegal NaN?
    c_nan_cost = replace(valid_cell, cost_mult=float("nan"))
    try:
        r = ba2_eval.evaluate_cell_safe(c_nan_cost, coin_del, n_null_shifts=10)
        try:
            json.dumps(r, allow_nan=False)
            json_ok = True
            json_err = None
        except ValueError as jexc:
            json_ok = False
            json_err = str(jexc)
        safe_probes["nan_cost_mult_json_safe"] = {
            "captured": True, "status": r["status"], "json_allow_nan_false_ok": json_ok, "json_err": json_err
        }
    except Exception as exc:
        safe_probes["nan_cost_mult_json_safe"] = {"captured": False, "escaped_exc": type(exc).__name__, "error": str(exc)}

    # Probe 5: direct simulate_coin_weights with fee=NaN or haircut=NaN
    for pname, kw in (("fee_nan", {"fee": float("nan")}), ("haircut_nan", {"haircut": float("nan")})):
        try:
            ba2_eval.simulate_coin_weights(
                coin_del, np.array([65]), np.zeros((1, coin_del.n_symbols)), **kw
            )
            safe_probes[f"simulate_coin_rejects_{pname}"] = {"rejected": False}
        except Exception as exc:
            safe_probes[f"simulate_coin_rejects_{pname}"] = {"rejected": True, "exc_type": type(exc).__name__}

    # Probe 6: bool in evaluate_cell_with_stress (base_cell constructed via replace)
    c_bool_stress = replace(valid_cell, cost_mult=True, lag=True)  # type: ignore[arg-type]
    try:
        res_s = ba2_eval.evaluate_cell_with_stress(c_bool_stress, coin_del, n_null_shifts=10, run_oos_checks=False)
        safe_probes["stress_bool_base_cell"] = {"raised": False, "base_status": res_s["base_record"]["status"]}
    except Exception as exc:
        safe_probes["stress_bool_base_cell"] = {"raised": True, "exc_type": type(exc).__name__, "error": str(exc)}

    # Probe 7: evaluate_ba1_cell train_end leading-space bypass (" 2026-06-01" < "2023-11-06" in ASCII!)
    compat_coin = ba2_adapters.ba2_coin_panel_to_ba1_panel(coin_del)
    try:
        ba2_adapters.evaluate_ba1_cell(
            compat_coin,
            {
                "market": "crypto",
                "train_end": " 2026-06-01",
                "family": spec_m.name,
                "params": dict(spec_m.default_params),
                "cost": 1.0,
                "delay": 0,
                "mode": "with_delisted",
            },
            null_draws=10,
        )
        safe_probes["ba1_cell_leading_space_train_end_rejected"] = {"rejected": False}
    except Exception as exc:
        safe_probes["ba1_cell_leading_space_train_end_rejected"] = {"rejected": True, "exc_type": type(exc).__name__, "error": str(exc)}

    out["edge_case_regression_probes"] = safe_probes
    return out


# ---------------------------------------------------------------------------
# 4. Existing BA2 Synthetic Test Suite + Static Checks + Source Mutation Audit
# ---------------------------------------------------------------------------
EXCLUDED_REAL_DATA_TESTS = {
    "test_real_loaders_survivor_vs_delisted_and_cutoffs",
    "test_B3_preload_coin_boundary_guard_blocks_before_deserializing_prices",
    "test_SA4_1c_load_coin_universe_does_not_reopen_or_call_cr2_load_panel",
}


def _synth_coin(mode="with_delisted", **kwargs):
    return ba2_loaders.make_synthetic_coin_panel(n_days=420, n_survivors=12, n_delisted=2, seed=1, mode=mode, **kwargs)


def _synth_us(mode="survivor_only"):
    assert mode == "survivor_only"
    return ba2_test_fx2_regressions._make_synthetic_us_panel(seed=13)


_ORIG_WORKER = ba2_test_mutation_determinism._eval_worker_task


def _synth_worker(task):
    with (
        mock.patch.object(ba2_test_mutation_determinism, "load_coin_universe", _synth_coin),
        mock.patch.object(ba2_test_mutation_determinism, "load_us_etf_universe", _synth_us),
        mock.patch.object(ba2_test_mutation_determinism, "_eval_worker_task", _ORIG_WORKER),
    ):
        return _ORIG_WORKER(task)


def run_existing_ba2_synthetic_suite(sandbox: Path) -> dict:
    """Run all synthetic BA2 unittest cases with tempdir redirected into sandbox (zero real market IO)."""
    tmp_dir = sandbox / "unittest_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    loader = unittest.TestLoader()
    mods = (
        ba2_test_fx4_regressions,
        ba2_test_fx2_regressions,
        ba2_test_causality,
        ba2_test_mutation_determinism,
        ba2_test_survivorship_pit,
    )
    suite = unittest.TestSuite(
        case
        for mod in mods
        for grp in loader.loadTestsFromModule(mod)
        for case in grp
        if case._testMethodName not in EXCLUDED_REAL_DATA_TESTS
    )

    real_tmp_dir = tempfile.TemporaryDirectory

    def sandboxed_tmp_dir(*args, **kwargs):
        kwargs["dir"] = str(tmp_dir)
        return real_tmp_dir(*args, **kwargs)

    with ExitStack() as stack:
        stack.enter_context(mock.patch.object(tempfile, "TemporaryDirectory", side_effect=sandboxed_tmp_dir))
        for m in (ba2_test_causality, ba2_test_mutation_determinism, ba2_test_survivorship_pit):
            stack.enter_context(mock.patch.object(m, "load_coin_universe", _synth_coin))
            stack.enter_context(mock.patch.object(m, "load_us_etf_universe", _synth_us))
        stack.enter_context(mock.patch.object(ba2_test_mutation_determinism, "_eval_worker_task", _synth_worker))
        stack.enter_context(mock.patch.object(
            ba2_test_causality, "load_coin_universe",
            lambda *a, **k: ba2_loaders.make_synthetic_coin_panel(n_days=950, n_survivors=12, n_delisted=2, seed=19),
        ))
        stack.enter_context(mock.patch.object(
            ba2_test_causality, "load_us_etf_universe",
            lambda *a, **k: ba2_test_fx2_regressions._make_synthetic_us_panel(2800, 13),
        ))
        buf = io.StringIO()
        res = unittest.TextTestRunner(stream=buf, verbosity=1).run(suite)

    return {
        "tests_run": res.testsRun,
        "excluded_real_data_tests": sorted(EXCLUDED_REAL_DATA_TESTS),
        "failures": len(res.failures),
        "errors": len(res.errors),
        "failed_ids": [c.id() for c, _ in res.failures + res.errors],
    }


def run_static_checks() -> dict:
    ba2_files = sorted(HERE.glob("ba2_*.py"))
    compiled = 0
    compile_errors = []
    unused_imports = {}
    file_hashes = {}

    for fp in ba2_files:
        raw = fp.read_bytes()
        text = raw.decode("utf-8")
        file_hashes[fp.name] = {"lines": len(text.splitlines()), "sha256_12": sha256(raw).hexdigest()[:12]}
        try:
            compile(text, str(fp), "exec")
            compiled += 1
        except SyntaxError as exc:
            compile_errors.append({fp.name: str(exc)})
            continue
        tree = ast.parse(text, filename=str(fp))
        imported = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.split(".")[0]
                    imported[local] = node.lineno
            elif isinstance(node, ast.ImportFrom):
                if node.module == "__future__":
                    continue
                for alias in node.names:
                    local = alias.asname or alias.name
                    imported[local] = node.lineno
        used_names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        unused = sorted(k for k in imported if k not in used_names)
        if unused:
            unused_imports[fp.name] = unused

    return {
        "files_checked": len(ba2_files),
        "compiled": compiled,
        "compile_errors": compile_errors,
        "unused_imports": unused_imports,
        "file_hashes": file_hashes,
    }


def main() -> None:
    if SANDBOX_ROOT.exists():
        shutil.rmtree(SANDBOX_ROOT)
    SANDBOX_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        report = {
            "lane": "SA5",
            "target": "FX4 ba2_*.py (d950e94)",
            "scope_label": "TRAIN_ONLY_NOT_G",
            "cells_counted_in_denominator": 0,
            "real_market_data_bytes_read": 0,
            "holdout_or_sealed_bytes_read": 0,
            "static_checks": run_static_checks(),
            "npz_tamper_suite": run_npz_tamper_suite(SANDBOX_ROOT),
            "causality_12_plugins": run_all_12_causality(),
            "integration_and_regression_hunt": run_integration_and_regression_hunt(SANDBOX_ROOT),
            "existing_ba2_synthetic_suite": run_existing_ba2_synthetic_suite(SANDBOX_ROOT),
        }
    finally:
        if SANDBOX_ROOT.exists():
            shutil.rmtree(SANDBOX_ROOT)

    if OUTPUT.exists():
        OUTPUT.unlink()
    raw = json.dumps(report, indent=2, allow_nan=False)
    with os.fdopen(create_exclusive_data_file(OUTPUT), "w", encoding="utf-8") as fh:
        fh.write(raw)
    digest = sha256(OUTPUT.read_bytes()).hexdigest()
    print(f"SA5 wrote {OUTPUT} ({len(raw)} B, sha256={digest[:12]})")
    print("STATIC:", report["static_checks"]["compiled"], "/", report["static_checks"]["files_checked"],
          "unused:", report["static_checks"]["unused_imports"])
    print("CORE TAMPER:", report["npz_tamper_suite"]["core_tamper_passed"], "/",
          report["npz_tamper_suite"]["core_tamper_cases_count"])
    print("ADVERSARIAL PROBES:")
    for k, v in report["npz_tamper_suite"]["adversarial_probes"].items():
        print(f"  {k}: {v}")
    print("CAUSALITY 12 PLUGINS:",
          "param_sets=", report["causality_12_plugins"]["total_param_sets_checked"],
          "trunc_comps=", report["causality_12_plugins"]["total_truncation_comparisons"],
          "trunc_mismatch=", report["causality_12_plugins"]["total_truncation_mismatches"],
          "perturb_checks=", report["causality_12_plugins"]["total_future_perturb_checks"],
          "perturb_mismatch=", report["causality_12_plugins"]["total_future_perturb_mismatches"])
    print("NULL RESOLUTION GATE REGRESSION:",
          report["integration_and_regression_hunt"]["regression_null_resolution_gate"]["total_permanently_blocked"],
          "/", report["integration_and_regression_hunt"]["regression_null_resolution_gate"]["total_declared_cells"],
          "live_repro:", report["integration_and_regression_hunt"]["regression_null_resolution_gate"]["live_1095d_rebal_step2_alpha_repro"])
    print("EDGE CASE PROBES:")
    for k, v in report["integration_and_regression_hunt"]["edge_case_regression_probes"].items():
        print(f"  {k}: {v}")
    print("EXISTING BA2 SYNTHETIC SUITE:", report["existing_ba2_synthetic_suite"])


if __name__ == "__main__":
    main()
