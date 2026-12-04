"""CR-BASIS-XS-V1: Cross-sectional spot-perp log basis reversal L/S (4h, TRAIN-only)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from cr_common_v1 import (
    LoadedTrainData,
    N_BARS,
    N_EFF_DEFAULT,
    WARMUP_BARS,
)
from cr_engine_v1 import (
    code_bundle_sha256,
    evaluate_family,
    execute_approved_family,
)

FAMILY = "CR-BASIS-XS-V1"


def build_basis_signals(data: LoadedTrainData, window: int) -> dict[str, np.ndarray]:
    """Compute strictly causal trailing W-bar mean of 4h TWAP log basis directly per slice."""
    if window < 1:
        raise ValueError("window must be positive")
    out: dict[str, np.ndarray] = {}
    idx = np.arange(window - 1, N_BARS)
    for sym in data.symbols:
        p = data.panels[sym]
        scores = np.full(N_BARS, np.nan, dtype=np.float64)
        b_win = sliding_window_view(p.basis_4h, window)
        win_ok = np.all(np.isfinite(b_win), axis=1)
        warm_ok = p.um_cum_complete[idx] >= WARMUP_BARS
        valid = win_ok & warm_ok
        if np.any(valid):
            v_pos = np.flatnonzero(valid)
            scores[idx[v_pos]] = np.mean(b_win[v_pos], axis=1)
        out[sym] = scores
    return out


def run_family(
    data: LoadedTrainData, *, n_eff: int = N_EFF_DEFAULT, run_nulls_on_x3_pass: bool = True
) -> dict[str, object]:
    return evaluate_family(
        FAMILY,
        data,
        build_basis_signals,
        reverse_for_basis=True,
        require_price_only_gate=True,
        n_eff=n_eff,
        run_nulls_on_x3_pass=run_nulls_on_x3_pass,
    )


def execute_approved(
    *, code_sha: str, static_approved: bool, code_approved: bool, max_workers: int = 4,
) -> tuple[dict[str, object], Path]:
    return execute_approved_family(
        FAMILY,
        build_basis_signals,
        reverse_for_basis=True,
        require_price_only_gate=True,
        code_sha=code_sha,
        static_approved=static_approved,
        code_approved=code_approved,
        max_workers=max_workers,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=f"{FAMILY} TRAIN-only runner")
    parser.add_argument("--print-sha", action="store_true", help="Print code bundle SHA-256 and exit")
    parser.add_argument("--code-sha", type=str, default="", help="Approved code bundle SHA-256")
    parser.add_argument("--static-approved", action="store_true")
    parser.add_argument("--code-approved", action="store_true")
    parser.add_argument("--max-workers", type=int, default=4)
    args = parser.parse_args()
    if args.print_sha:
        print(code_bundle_sha256())
        return 0
    result, out_path = execute_approved(
        code_sha=args.code_sha,
        static_approved=args.static_approved,
        code_approved=args.code_approved,
        max_workers=args.max_workers,
    )
    print(json.dumps({"family": FAMILY, "discard": result["discard"],
                      "discard_detail": result["discard_detail"],
                      "selected_candidate": result["selected_candidate"],
                      "result_path": str(out_path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
