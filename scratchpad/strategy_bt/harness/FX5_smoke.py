"""BA1+BA2+BA3 integrated smoke (144+ cells, single vs 4-shard byte match) and 658-cell post-processing check.

Strictly synthetic inputs only: 0 bytes real market/holdout/sealed, 0 denominator increase, 0 spend.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

import numpy as np

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ba2_eval
import ba2_registry
import ba2_smoke_run
import sa3_verify as audit


def verify_ba2_658_grid_post_processing() -> dict:
    """Audit all 658 declared BA2 cells through FX6 daily-clock resolution & post-processing."""
    per_plugin = []
    totals = dict(
        declared=0,
        null_resolution_pass=0,
        null_pass=0,
        passes_adjusted_gate=0,
        coin_declared=0,
        coin_adjusted_pass=0,
        us_declared=0,
        us_null_pass=0,
        us_adjusted_pass=0,
        ba1_ba3_clock_min_p_match=0,
    )
    for spec in ba2_registry.list_plugins():
        n_decl = 0
        n_res = 0
        n_null = 0
        n_adj = 0
        min_unique = None
        for params in spec.iter_param_dicts():
            n_decl += 1
            step = int(spec.step_fn(params))
            if spec.market == "coin":
                days = np.arange(spec.warmup, 1095, step, dtype=int)
                final_bar = 1095
            else:
                days = np.arange(spec.warmup, 3400 - 2, step, dtype=int)
                final_bar = 3400 - 1
            info = ba2_eval.compute_circular_null_resolution(
                days, final_bar=final_bar, lag=1, n_shifts=1000
            )
            # Cross-check BA1/BA3 daily-clock span formula: span = (final_bar - lag) - first
            span = (final_bar - 1) - int(days[0])
            ba1_ba3_min_p = max(1.0 / span, 1.0 / 1001.0)
            if abs(ba1_ba3_min_p - info["min_achievable_p"]) < 1e-12:
                totals["ba1_ba3_clock_min_p_match"] += 1

            u = int(info["n_unique_possible_shifts"])
            min_unique = u if min_unique is None else min(min_unique, u)
            rec = {
                "market": spec.market,
                "universe_mode": "with_delisted" if spec.market == "coin" else "survivor_only",
                "status": "OK",
                "counts_in_denominator": True,
                "metrics": {
                    "sharpe": 3.0, "n_obs": 1000, "skew": 0.0,
                    "ex_kurt": 0.0, "max_year_log_share": 0.45,
                },
                "benchmarks": {"beats_static_benchmark": True},
                "oos_checks": {
                    "time_oos_pass": True, "symbol_oos_pass": True, "concentration_pass": True
                },
                "null_stats": {
                    "n_shifts": info["n_shifts_evaluated"],
                    "n_shifts_requested": 1000,
                    "n_unique_possible_shifts": info["n_unique_possible_shifts"],
                    "n_unique_sampled_shifts": info["n_unique_sampled_shifts"],
                    "min_achievable_p": info["min_achievable_p"],
                    "null_resolution_warning": info["null_resolution_warning"],
                    "null_skipped": False,
                    "emp_p_sharpe": info["min_achievable_p"],
                    "emp_p_net": info["min_achievable_p"],
                },
                "stress_retention": {"stress_pass": True},
            }
            ba2_smoke_run.apply_batch_post_processing([rec])
            pp = rec["post_processing"]
            if pp["null_resolution_pass"]:
                n_res += 1
            if pp["null_resolution_pass"] and pp["null_pass"]:
                n_null += 1
            if pp["passes_adjusted_gate"]:
                n_adj += 1

        totals["declared"] += n_decl
        totals["null_resolution_pass"] += n_res
        totals["null_pass"] += n_null
        totals["passes_adjusted_gate"] += n_adj
        if spec.market == "coin":
            totals["coin_declared"] += n_decl
            totals["coin_adjusted_pass"] += n_adj
        else:
            totals["us_declared"] += n_decl
            totals["us_null_pass"] += n_null
            totals["us_adjusted_pass"] += n_adj
        per_plugin.append(dict(
            market=spec.market,
            plugin=spec.name,
            declared=n_decl,
            min_unique_shifts=min_unique,
            null_resolution_pass=n_res,
            null_pass=n_null,
            passes_adjusted_gate=n_adj,
        ))
    assert totals["declared"] == 658
    assert totals["null_resolution_pass"] == 658
    assert totals["null_pass"] == 658
    assert totals["ba1_ba3_clock_min_p_match"] == 658
    return dict(totals=totals, per_plugin=per_plugin)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="FX5_smoke_20261207")
    args = parser.parse_args()
    tag = args.run_id
    if Path(tag).name != tag or not tag.startswith("FX5_"):
        parser.error("--run-id must be one FX5_ path component")
    root = audit.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    work, ba1, ba3 = [audit.require_within_trading_data(root / name) for name in (
        f"cache/{tag}", f"cache/ba1_inputs/{tag}", f"cache/ba3_inputs/{tag}")]
    for path in (work, ba1, ba3):
        path.mkdir(parents=True)

    run_command = subprocess.run

    def run_fixture_command(cmd, **kwargs):
        if Path(cmd[2]).name == "ba3_run.py":
            config_path = audit.require_within_trading_data(Path(cmd[4]))
            config = json.loads(config_path.read_bytes())
            if "train_approval" not in config:
                snapshot = audit.require_within_trading_data(Path(config["train_npz"]))
                end = np.datetime64("2023-06-30")
                dates = np.arange(end - np.timedelta64(179, "D"), end + np.timedelta64(1, "D"))
                approval = audit.require_within_trading_data(root / f"cache/ba3_approvals/{tag}.json")
                approval.parent.mkdir(exist_ok=True)
                with approval.open("x") as stream:
                    json.dump(dict(
                        snapshot=str(snapshot.relative_to(root)),
                        market=config["market"],
                        train_end=config["train_end"],
                        snapshot_sha256=config["train_npz_sha256"],
                        calendar_sha256=audit.ba3_run.calendar_digest(dates),
                    ), stream)
                config["train_approval"] = str(approval)
                config_path.write_text(json.dumps(config))
        return run_command(cmd, **kwargs)

    with patch.object(audit.subprocess, "run", side_effect=run_fixture_command):
        evidence = audit.run_integration_smoke(work, ba1, ba3)

    # Verify BA1 + BA2 coin 144-cell single vs 4-shard byte match
    shard = evidence["ba1_plus_ba2_coin"]
    assert shard["cells_planned"] == 144 and shard["status_counts"] == {"ok": 144}
    assert shard["single_vs_4shard_json_byte_match"] and shard["single_vs_4shard_parts_byte_match"]
    assert shard["resume_vs_single_json_byte_match"] and shard["resume_reused_completed_parts_and_cleared_pending"]
    assert shard["restart_idempotent_zero_rewrites"] and shard["interrupt_merge_blocked"]
    assert shard["ba2_v1_cell_id_match_all_preview"]
    assert evidence["ba1_ba2_ba3_us_parity"]["parity_pass_1e11"]

    # Verify BA3 shared coin CLI (776 cells) single vs 4-shard byte-for-byte match!
    threshold = evidence["ba3_shared_coin_cli"]
    assert threshold["denominator_matches_parquet"] and threshold["all_row_ids_unique"]
    assert not threshold.pop("rerun_same_out_rejected")

    single_dir = work / "ba3_sa3_smoke"
    manifest_path = single_dir / "ba3_run.json"
    cfg_path = ba3 / "sa3_smoke_ba3_coin.json"
    ba3_script = str(audit.HERE / "ba3_run.py")

    # Idempotent rerun of single output
    before = manifest_path.read_bytes(), manifest_path.stat().st_mtime_ns
    run_command([sys.executable, "-B", ba3_script, "--config", str(cfg_path),
                 "--out", str(single_dir)], check=True)
    threshold["rerun_preserved_manifest"] = before == (
        manifest_path.read_bytes(), manifest_path.stat().st_mtime_ns
    )
    assert threshold["rerun_preserved_manifest"]

    # Run 4-shard parallel BA3 on the exact same 776-cell shared coin config
    sharded_dir = work / "ba3_FX5_shared_coin_4shard"
    t0 = time.perf_counter()
    jobs = [
        subprocess.Popen([sys.executable, "-B", ba3_script, "--config", str(cfg_path),
                          "--out", str(sharded_dir), "--shard", f"{i}/4"])
        for i in range(4)
    ]
    assert [j.wait() for j in jobs] == [0] * 4
    run_command([sys.executable, "-B", ba3_script, "--config", str(cfg_path),
                 "--out", str(sharded_dir), "--merge", "4"], check=True)
    ba3_4shard_sec = time.perf_counter() - t0

    single_bytes = manifest_path.read_bytes()
    sharded_bytes = (sharded_dir / "ba3_run.json").read_bytes()
    single_manifest = json.loads(single_bytes)
    sharded_manifest = json.loads(sharded_bytes)
    ba3_json_match = single_bytes == sharded_bytes
    ba3_parts_match = all(
        (single_dir / name).read_bytes() == (sharded_dir / name).read_bytes()
        for name in single_manifest["artifacts"]
    )
    assert ba3_json_match and ba3_parts_match

    # Idempotent re-merge preserves bytes and mtime
    m_before = sharded_bytes, (sharded_dir / "ba3_run.json").stat().st_mtime_ns
    run_command([sys.executable, "-B", ba3_script, "--config", str(cfg_path),
                 "--out", str(sharded_dir), "--merge", "4"], check=True)
    m_after = (sharded_dir / "ba3_run.json").read_bytes(), (sharded_dir / "ba3_run.json").stat().st_mtime_ns
    assert m_before == m_after

    threshold["ba3_4shard_cells"] = sharded_manifest["cells_counted_in_denominator"]
    threshold["ba3_4shard_elapsed_s"] = round(ba3_4shard_sec, 4)
    threshold["ba3_single_vs_4shard_json_byte_match"] = ba3_json_match
    threshold["ba3_single_vs_4shard_parts_byte_match"] = ba3_parts_match
    threshold["ba3_single_vs_4shard_json_sha256"] = sha256(sharded_bytes).hexdigest()
    threshold["ba3_4shard_artifact_count"] = len(sharded_manifest["artifacts"])
    threshold["ba3_4shard_remerge_preserved_manifest"] = True

    # Audit BA2 658 declared grid cells through post-processing
    grid_658 = verify_ba2_658_grid_post_processing()

    output = work / "FX5_smoke.json"
    payload = dict(
        evidence,
        ba2_658_grid_post_processing=grid_658,
        scope="SYNTHETIC_ONLY",
        cells_counted_in_denominator=0,
        real_market_bytes=0,
        holdout_or_sealed_bytes=0,
        spend=0,
    )
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(output, sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    run()
