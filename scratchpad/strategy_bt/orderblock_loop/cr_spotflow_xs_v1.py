"""CR-SPOTFLOW-XS-V1: Cross-sectional spot-vs-perp taker flow divergence L/S (4h, TRAIN-only)."""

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

FAMILY = "CR-SPOTFLOW-XS-V1"


def build_spotflow_signals(data: LoadedTrainData, window: int) -> dict[str, np.ndarray]:
    """Compute strictly causal D_{s,i}(W) = I_spot - I_perp directly over each W-bar slice."""
    if window < 1:
        raise ValueError("window must be positive")
    out: dict[str, np.ndarray] = {}
    idx = np.arange(window - 1, N_BARS)
    for sym in data.symbols:
        p = data.panels[sym]
        scores = np.full(N_BARS, np.nan, dtype=np.float64)
        both_ok = p.um_complete & p.spot_complete
        win_ok = np.all(sliding_window_view(both_ok, window), axis=1)
        warm_ok = p.um_cum_complete[idx] >= WARMUP_BARS
        sp_q = np.sum(sliding_window_view(p.spot_qv, window), axis=1)
        um_q = np.sum(sliding_window_view(p.um_qv, window), axis=1)
        valid = win_ok & warm_ok & (sp_q > 0.0) & (um_q > 0.0)
        if np.any(valid):
            v_pos = np.flatnonzero(valid)
            sp_tb = np.sum(sliding_window_view(p.spot_tbq, window)[v_pos], axis=1)
            um_tb = np.sum(sliding_window_view(p.um_tbq, window)[v_pos], axis=1)
            i_sp = np.clip(2.0 * sp_tb / sp_q[v_pos] - 1.0, -1.0, 1.0)
            i_um = np.clip(2.0 * um_tb / um_q[v_pos] - 1.0, -1.0, 1.0)
            scores[idx[v_pos]] = i_sp - i_um
        out[sym] = scores
    return out


def run_family(
    data: LoadedTrainData, *, n_eff: int = N_EFF_DEFAULT, run_nulls_on_x3_pass: bool = True
) -> dict[str, object]:
    return evaluate_family(
        FAMILY,
        data,
        build_spotflow_signals,
        reverse_for_basis=False,
        require_price_only_gate=False,
        n_eff=n_eff,
        run_nulls_on_x3_pass=run_nulls_on_x3_pass,
    )


def execute_approved(
    *, code_sha: str, static_approved: bool, code_approved: bool, max_workers: int = 4,
) -> tuple[dict[str, object], Path]:
    return execute_approved_family(
        FAMILY,
        build_spotflow_signals,
        reverse_for_basis=False,
        require_price_only_gate=False,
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
