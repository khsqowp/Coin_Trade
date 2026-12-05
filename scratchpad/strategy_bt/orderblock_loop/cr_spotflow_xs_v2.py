"""CR-SPOTFLOW-XS-V2: Cross-sectional spot-vs-perp taker flow divergence L/S (4h, TRAIN-only).

Re-registers the unevaluated V1 economic hypothesis (100% identical signal, 12-setting grid,
execution, costs, funding, null tests, and gate criteria) on top of the frozen V1 common loader
(cr_common_v1.py commit 94794cb, unmodified) with spot_klines_1m lower bound TRAIN_MIN_MONTH="2020-01",
new family ID CR-SPOTFLOW-XS-V2, and updated denominator N_eff=6,248.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from math import isfinite
import os
from pathlib import Path
import stat
from typing import Mapping, Sequence

from cr_common_v1 import (
    HERE,
    LoadedTrainData,
    N_DAYS,
    POLICIES,
    RunInvalid,
    SYMBOLS_30,
    _is_sha256_hex,
    load_train_data,
)
from cr_engine_v1 import (
    _append_ledger_atomic,
    _json_clean,
    _make_run_invalid_result,
    _write_all,
    cross_family_correlation,
    encode_ledger_rows,
    evaluate_family,
)
from cr_spotflow_xs_v1 import build_spotflow_signals
from ledger_writer_lock import open_locked_append_fd
from research_paths import (
    REPO_ROOT,
    create_exclusive_data_file,
    require_trading_data_dir,
    require_within_repository,
    require_within_trading_data,
)

FAMILY = "CR-SPOTFLOW-XS-V2"
N_EFF_V2 = 6248
PREREG_FILENAME_V2 = "PREREG_CR_SPOTFLOW_XS_V2_20261204.md"
PREREG_SHA256_V2 = "a23cc6506aed72b7d4fdd99be5fd40e2b588186f39a0ce6312f2793d79dd8e2b"

BASIS_V1_FAMILY = "CR-BASIS-XS-V1"
BASIS_V1_PREREG_SHA256 = "10b186ec61cbd3c7442fbd9cb66e8d46041530fbb519e3d4690779368bddb626"
BASIS_V1_CODE_SHA256 = "f4779ebba6d5069ce314aeb89d6bd261398e0a6a55558b8381f59fe195053318"
BASIS_V1_RESULT_BYTES_SHA256 = "2a74dfc83d8db7ba19e62f0a651b00a33ec3bc3e82997ab09182fd8ba93fc6a5"

CODE_BUNDLE_FILES_V2: tuple[str, ...] = (
    "scratchpad/strategy_bt/orderblock_loop/cr_common_v1.py",
    "scratchpad/strategy_bt/orderblock_loop/cr_engine_v1.py",
    "scratchpad/strategy_bt/orderblock_loop/cr_spotflow_xs_v1.py",
    "scratchpad/strategy_bt/orderblock_loop/cr_spotflow_xs_v2.py",
    "scratchpad/strategy_bt/orderblock_loop/ledger_writer_lock.py",
    "scratchpad/strategy_bt/orderblock_loop/metrics.py",
    "scratchpad/strategy_bt/orderblock_loop/research_paths.py",
)


def code_bundle_sha256_v2() -> str:
    """Compute PREREG §7 deterministic SHA-256 across the 7 V2 transitive repo modules."""
    entries: list[list[str]] = []
    for rel_path in sorted(CODE_BUNDLE_FILES_V2):
        path = require_within_repository(REPO_ROOT / rel_path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        entries.append([rel_path, digest])
    payload = json.dumps(entries, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def verify_prereg_document_v2() -> tuple[Path, str]:
    """Verify frozen V2 PREREG file inside repository and exact SHA-256."""
    doc_path = require_within_repository(HERE / PREREG_FILENAME_V2)
    actual_sha = hashlib.sha256(doc_path.read_bytes()).hexdigest()
    if actual_sha != PREREG_SHA256_V2:
        raise RunInvalid(
            f"PREREG digest mismatch for {FAMILY}: {actual_sha} != {PREREG_SHA256_V2}"
        )
    return doc_path, actual_sha


def run_family_v2(
    data: LoadedTrainData,
    *,
    n_eff: int = N_EFF_V2,
    run_nulls_on_x3_pass: bool = True,
) -> dict[str, object]:
    """Evaluate CR-SPOTFLOW-XS-V2 on an already-loaded TRAIN dataset."""
    return evaluate_family(
        FAMILY,
        data,
        build_spotflow_signals,
        reverse_for_basis=False,
        require_price_only_gate=False,
        n_eff=n_eff,
        run_nulls_on_x3_pass=run_nulls_on_x3_pass,
    )


def _get_canonical_runs_dir(root: Path) -> Path:
    return require_within_trading_data(root / "cache/orderblock/runs")


def _open_canonical_ledger_fd(*, nonblocking: bool = True) -> int:
    return open_locked_append_fd(nonblocking=nonblocking)


def _load_canonical_train_data(*, max_workers: int = 4) -> LoadedTrainData:
    return load_train_data(SYMBOLS_30, max_workers=max_workers)


def _write_exclusive_json(out_path: Path, json_bytes: bytes) -> None:
    ofd = create_exclusive_data_file(out_path)
    try:
        _write_all(ofd, json_bytes)
        os.fsync(ofd)
    except BaseException as json_exc:
        os.close(ofd)
        try:
            out_path.unlink()
        except OSError as unlink_exc:
            raise RuntimeError(
                f"RESULT_CLEANUP_FAILED ({out_path}): "
                f"write_error={json_exc!r}; unlink_error={unlink_exc!r}"
            ) from json_exc
        raise
    os.close(ofd)


def _create_attempt_marker(marker: Path, *, code_sha: str, prereg_sha: str) -> None:
    safe_marker = require_within_trading_data(marker)
    try:
        mfd = os.open(safe_marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError as exc:
        raise RunInvalid(f"attempt marker already exists: {safe_marker}") from exc
    except OSError as exc:
        raise RunInvalid(f"failed to create attempt marker {safe_marker}: {exc}") from exc
    with os.fdopen(mfd, "w", encoding="utf-8") as mf:
        mf.write(f"{code_sha}\n{prereg_sha}\n")
        mf.flush()
        os.fsync(mf.fileno())


def execute_approved_v2(
    *,
    code_sha: str,
    static_approved: bool,
    code_approved: bool,
    max_workers: int = 4,
) -> tuple[dict[str, object], Path]:
    """Run CR-SPOTFLOW-XS-V2 once under ledger lock, exclusive marker, and N_eff=6,248.

    Pre-lock approval, PREREG digest, code-bundle digest, and marker/result existence checks
    fail closed with zero side effects (zero shared lock acquisition, marker, JSON, or data I/O).
    """
    if static_approved is not True or code_approved is not True:
        raise RunInvalid("independent static pre-review and code review approval required")
    if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
        raise RunInvalid(f"max_workers must be a positive integer, got {max_workers!r}")
    if not _is_sha256_hex(code_sha) or code_sha != code_bundle_sha256_v2():
        raise RunInvalid("code bundle SHA-256 mismatch")
    _, prereg_sha = verify_prereg_document_v2()
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    runs_dir = require_within_trading_data(_get_canonical_runs_dir(root))
    marker = require_within_trading_data(runs_dir / f".{FAMILY}.attempted")
    out_path = require_within_trading_data(runs_dir / f"{FAMILY}-{code_sha[:8]}-result.json")
    if marker.exists() or marker.is_symlink():
        raise RunInvalid(f"attempt marker already exists: {marker}")
    if out_path.exists() or out_path.is_symlink():
        raise RunInvalid(f"result artifact already exists: {out_path}")

    fd = _open_canonical_ledger_fd(nonblocking=True)
    try:
        runs_dir.mkdir(parents=True, exist_ok=True)
        if out_path.exists() or out_path.is_symlink():
            raise RunInvalid(f"result artifact already exists: {out_path}")
        _create_attempt_marker(marker, code_sha=code_sha, prereg_sha=prereg_sha)
        loaded: LoadedTrainData | None = None
        try:
            loaded = _load_canonical_train_data(max_workers=max_workers)
            result = run_family_v2(loaded, n_eff=N_EFF_V2)
        except RunInvalid as exc:
            opened_cnt = loaded.opened_file_count if loaded is not None else exc.opened_file_count
            fp_sha = loaded.input_fingerprint_sha256 if loaded is not None else exc.input_fingerprint_sha256
            fp_status = loaded.input_fingerprint_status if loaded is not None else exc.input_fingerprint_status
            result = _make_run_invalid_result(
                FAMILY,
                str(exc),
                N_EFF_V2,
                opened_file_count=opened_cnt,
                input_fingerprint_sha256=fp_sha,
                input_fingerprint_status=fp_status,
            )
        if code_sha != code_bundle_sha256_v2():
            raise RunInvalid("code drift detected during TRAIN execution")
        json_bytes = (
            json.dumps(
                _json_clean({**result, "code_sha256": code_sha, "prereg_sha256": prereg_sha}),
                indent=2,
                allow_nan=False,
            )
            + "\n"
        ).encode("utf-8")
        ledger_bytes = encode_ledger_rows(result, code_sha=code_sha, prereg_sha=prereg_sha)
        _write_exclusive_json(out_path, json_bytes)
        try:
            _append_ledger_atomic(fd, ledger_bytes)
        except BaseException as commit_exc:
            try:
                out_path.unlink()
            except OSError as unlink_exc:
                raise RuntimeError(
                    f"RESULT_CLEANUP_FAILED ({out_path}): "
                    f"commit_error={commit_exc!r}; unlink_error={unlink_exc!r}"
                ) from commit_exc
            raise
        return result, out_path
    finally:
        os.close(fd)


def _read_regular_data_bytes(path: Path) -> bytes:
    safe = require_within_trading_data(path)
    try:
        fd = os.open(safe, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        raise RunInvalid(f"failed to open result JSON {safe}: {exc}") from exc
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise RunInvalid(f"result JSON is not a regular file: {safe}")
        with os.fdopen(fd, "rb") as stream:
            return stream.read()
    except OSError as exc:
        raise RunInvalid(f"failed to read result JSON {safe}: {exc}") from exc


def _parse_json_int(token: str) -> int | float:
    try:
        return int(token)
    except ValueError:
        # Exceeds Python int_max_str_digits (e.g., 5,000-digit integer): map to +inf so
        # _to_finite_float / _validate_daily_pnl_vec degrades cleanly to undetermined.
        return float("inf")


def _parse_json_object(raw: bytes, label: str) -> dict[str, object]:
    try:
        obj = json.loads(raw.decode("utf-8"), parse_int=_parse_json_int)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise RunInvalid(f"invalid JSON in {label}: {exc}") from exc
    if not isinstance(obj, dict):
        raise RunInvalid(f"expected JSON object in {label}")
    return obj


def _to_finite_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        fx = float(value)
    except OverflowError:
        return None
    return fx if isfinite(fx) else None


def _validate_daily_pnl_vec(vec: object) -> list[float] | None:
    if not isinstance(vec, list) or len(vec) != N_DAYS:
        return None
    cleaned: list[float] = []
    for item in vec:
        fx = _to_finite_float(item)
        if fx is None:
            return None
        cleaned.append(fx)
    return cleaned


def _is_int_pair(val: object) -> bool:
    return (
        isinstance(val, (list, tuple))
        and len(val) == 2
        and not isinstance(val[0], bool)
        and isinstance(val[0], int)
        and not isinstance(val[1], bool)
        and isinstance(val[1], int)
    )


def _sanitize_result_for_corr(res: Mapping[str, object]) -> dict[str, object]:
    """Pre-validate rows and daily_pnl vectors so null/bool/NaN/Inf/huge-int yield undetermined."""
    raw_rows = res.get("rows")
    if not isinstance(raw_rows, list):
        return {"selected_candidate": None, "rows": []}
    sanitized_rows: list[dict[str, object]] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        setting = row.get("setting")
        base = row.get("base")
        if not _is_int_pair(setting) or not isinstance(base, dict):
            continue
        clean_base: dict[str, dict[str, object]] = {}
        finite_cums = True
        for p in POLICIES:
            p_obj = base.get(p)
            if not isinstance(p_obj, dict):
                finite_cums = False
                clean_base[p] = {"cum_net": None, "daily_pnl": None}
                continue
            cum = _to_finite_float(p_obj.get("cum_net"))
            if cum is None:
                finite_cums = False
            clean_base[p] = {
                "cum_net": cum,
                "daily_pnl": _validate_daily_pnl_vec(p_obj.get("daily_pnl")),
            }
        sanitized_rows.append(
            {
                "setting": [setting[0], setting[1]],
                "interior": bool(row.get("interior")),
                "x5_fail": bool(row.get("x5_fail")) or not finite_cums,
                "base": clean_base,
            }
        )
    raw_sel = res.get("selected_candidate")
    clean_sel: list[int] | None = [raw_sel[0], raw_sel[1]] if _is_int_pair(raw_sel) else None
    if clean_sel is not None:
        valid_sel = any(
            r["setting"] == clean_sel and r["interior"] and not r["x5_fail"]
            for r in sanitized_rows
        )
        if not valid_sel:
            clean_sel = None
    return {"selected_candidate": clean_sel, "rows": sanitized_rows}


def validate_and_correlate_with_basis_v1(
    v2_json_path: Path,
    basis_json_path: Path,
    *,
    expected_v2_code_sha: str | None = None,
    expected_v2_bytes_sha: str | None = None,
) -> dict[str, object]:
    """Post-run read-only §6-5 reference diagnostic correlation vs immutable CR-BASIS-XS-V1.

    Failures raise RunInvalid exclusively for this diagnostic step without affecting V2 TRAIN output.
    """
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    basis_raw = _read_regular_data_bytes(basis_json_path)
    basis_sha = hashlib.sha256(basis_raw).hexdigest()
    if basis_sha != BASIS_V1_RESULT_BYTES_SHA256:
        raise RunInvalid(
            f"CR-BASIS-XS-V1 result bytes SHA-256 mismatch: "
            f"{basis_sha} != {BASIS_V1_RESULT_BYTES_SHA256}"
        )
    v2_raw = _read_regular_data_bytes(v2_json_path)
    v2_bytes_sha = hashlib.sha256(v2_raw).hexdigest()
    if expected_v2_bytes_sha is not None:
        if not _is_sha256_hex(expected_v2_bytes_sha) or v2_bytes_sha != expected_v2_bytes_sha:
            raise RunInvalid("CR-SPOTFLOW-XS-V2 result bytes SHA-256 mismatch")

    res_basis = _parse_json_object(basis_raw, "CR-BASIS-XS-V1 result JSON")
    res_v2 = _parse_json_object(v2_raw, "CR-SPOTFLOW-XS-V2 result JSON")

    if res_basis.get("family") != BASIS_V1_FAMILY:
        raise RunInvalid(f"expected {BASIS_V1_FAMILY}, got {res_basis.get('family')!r}")
    if res_basis.get("prereg_sha256") != BASIS_V1_PREREG_SHA256:
        raise RunInvalid("CR-BASIS-XS-V1 prereg_sha256 mismatch")
    if res_basis.get("code_sha256") != BASIS_V1_CODE_SHA256:
        raise RunInvalid("CR-BASIS-XS-V1 code_sha256 mismatch")

    if res_v2.get("family") != FAMILY:
        raise RunInvalid(f"expected {FAMILY}, got {res_v2.get('family')!r}")
    if res_v2.get("prereg_sha256") != PREREG_SHA256_V2:
        raise RunInvalid("CR-SPOTFLOW-XS-V2 prereg_sha256 mismatch")
    target_v2_code = code_bundle_sha256_v2() if expected_v2_code_sha is None else expected_v2_code_sha
    if not _is_sha256_hex(target_v2_code) or res_v2.get("code_sha256") != target_v2_code:
        raise RunInvalid("CR-SPOTFLOW-XS-V2 code_sha256 mismatch")

    sanitized_v2 = _sanitize_result_for_corr(res_v2)
    sanitized_basis = _sanitize_result_for_corr(res_basis)
    corr = cross_family_correlation(sanitized_v2, sanitized_basis)
    sel_v2 = sanitized_v2["selected_candidate"]
    has_candidate = (
        sel_v2 is not None
        and res_v2.get("discard") is None
        and any(r["setting"] == sel_v2 and not r["x5_fail"] for r in sanitized_v2["rows"])
    )
    return {
        "family": FAMILY,
        "reference_family": BASIS_V1_FAMILY,
        "label": "TRAIN_ONLY_NOT_G",
        "review_note": "codex3 미승인",
        "independent_candidate_count": 1 if has_candidate else 0,
        "cluster_mode": "single_family" if has_candidate else "none",
        "v2_result_bytes_sha256": v2_bytes_sha,
        "basis_result_bytes_sha256": basis_sha,
        "reference_correlation": corr,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"{FAMILY} TRAIN-only runner and §6-5 diagnostic")
    parser.add_argument("--print-sha", action="store_true", help="Print V2 7-file bundle SHA-256 and exit")
    parser.add_argument("--code-sha", type=str, default="", help="Approved V2 code bundle SHA-256")
    parser.add_argument("--static-approved", action="store_true")
    parser.add_argument("--code-approved", action="store_true")
    parser.add_argument("--max-workers", type=int, default=4)
    parser.add_argument("--correlate-basis", action="store_true", help="Run §6-5 post-run reference correlation")
    parser.add_argument("--v2-json", type=str, default="", help="Path to CR-SPOTFLOW-XS-V2 result JSON")
    parser.add_argument("--basis-json", type=str, default="", help="Path to CR-BASIS-XS-V1 result JSON")
    parser.add_argument("--v2-code-sha", type=str, default=None, help="Approved V2 code bundle SHA-256")
    parser.add_argument("--v2-bytes-sha", type=str, default=None, help="Optional V2 result JSON bytes SHA-256")
    args = parser.parse_args(argv)

    if args.print_sha:
        print(code_bundle_sha256_v2())
        return 0
    if args.correlate_basis:
        if not args.v2_json or not args.basis_json:
            raise RunInvalid("--correlate-basis requires --v2-json and --basis-json")
        summary = validate_and_correlate_with_basis_v1(
            Path(args.v2_json),
            Path(args.basis_json),
            expected_v2_code_sha=args.v2_code_sha,
            expected_v2_bytes_sha=args.v2_bytes_sha,
        )
        print(json.dumps(_json_clean(summary), indent=2, ensure_ascii=False, allow_nan=False))
        return 0

    result, out_path = execute_approved_v2(
        code_sha=args.code_sha,
        static_approved=args.static_approved,
        code_approved=args.code_approved,
        max_workers=args.max_workers,
    )
    print(
        json.dumps(
            {
                "family": FAMILY,
                "n_eff": result["n_eff"],
                "discard": result["discard"],
                "discard_detail": result["discard_detail"],
                "selected_candidate": result["selected_candidate"],
                "result_path": str(out_path),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
