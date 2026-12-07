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

import sa3_verify as audit

def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="sa7_smoke_20261207")
    args = parser.parse_args()
    tag = args.run_id
    if Path(tag).name != tag or not tag.startswith("sa7_"):
        parser.error("--run-id must be one sa7_ path component")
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
    sharded_dir = work / "ba3_sa7_shared_coin_4shard"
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


    output = work / "sa7_smoke.json"
    payload = dict(
        evidence,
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
