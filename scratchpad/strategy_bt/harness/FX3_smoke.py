"""Re-run the SA3 shared-panel smoke with the FX3 input and resume contract."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from unittest.mock import patch

import numpy as np

import sa3_verify as audit


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", default="FX3_smoke_20261207")
    args = parser.parse_args()
    tag = args.run_id
    if Path(tag).name != tag or not tag.startswith("FX3_"):
        parser.error("--run-id must be one FX3_ path component")
    root = audit.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    work, ba1, ba3 = [audit.require_within_trading_data(root / name) for name in (
        f"cache/{tag}", f"cache/ba1_inputs/{tag}", f"cache/ba3_inputs/{tag}")]
    for path in (work, ba1, ba3):
        path.mkdir(parents=True)

    run_command = subprocess.run

    def run_fixture_command(args, **kwargs):
        if Path(args[2]).name == "ba3_run.py":
            config_path = audit.require_within_trading_data(Path(args[4]))
            config = json.loads(config_path.read_bytes())
            if "train_approval" not in config:
                snapshot = audit.require_within_trading_data(Path(config["train_npz"]))
                # The fixture generator declares 180 sessions ending 2023-06-30.
                end = np.datetime64("2023-06-30")
                dates = np.arange(end - np.timedelta64(179, "D"), end + np.timedelta64(1, "D"))
                approval = audit.require_within_trading_data(root / f"cache/ba3_approvals/{tag}.json")
                approval.parent.mkdir(exist_ok=True)
                with approval.open("x") as stream:
                    json.dump(dict(snapshot=str(snapshot.relative_to(root)), market=config["market"],
                                   train_end=config["train_end"], snapshot_sha256=config["train_npz_sha256"],
                                   calendar_sha256=audit.ba3_run.calendar_digest(dates)), stream)
                config["train_approval"] = str(approval)
                config_path.write_text(json.dumps(config))
        return run_command(args, **kwargs)

    with patch.object(audit.subprocess, "run", side_effect=run_fixture_command):
        evidence = audit.run_integration_smoke(work, ba1, ba3)
    shard = evidence["ba1_plus_ba2_coin"]
    assert shard["cells_planned"] == 144 and shard["status_counts"] == {"ok": 144}
    assert shard["single_vs_4shard_json_byte_match"] and shard["single_vs_4shard_parts_byte_match"]
    assert shard["resume_vs_single_json_byte_match"] and shard["resume_reused_completed_parts_and_cleared_pending"]
    assert shard["restart_idempotent_zero_rewrites"] and shard["interrupt_merge_blocked"]
    assert shard["ba2_v1_cell_id_match_all_preview"]
    assert evidence["ba1_ba2_ba3_us_parity"]["parity_pass_1e11"]
    threshold = evidence["ba3_shared_coin_cli"]
    assert threshold["denominator_matches_parquet"] and threshold["all_row_ids_unique"]
    assert not threshold.pop("rerun_same_out_rejected")
    manifest = work / "ba3_sa3_smoke/ba3_run.json"
    before = manifest.read_bytes(), manifest.stat().st_mtime_ns
    run_command([audit.sys.executable, "-B", str(audit.HERE / "ba3_run.py"),
                 "--config", str(ba3 / "sa3_smoke_ba3_coin.json"), "--out", str(manifest.parent)],
                check=True)
    threshold["rerun_preserved_manifest"] = before == (manifest.read_bytes(), manifest.stat().st_mtime_ns)
    assert threshold["rerun_preserved_manifest"]
    output = work / "FX3_smoke.json"
    payload = dict(evidence, scope="SYNTHETIC_ONLY", cells_counted_in_denominator=0,
                   real_market_bytes=0, holdout_or_sealed_bytes=0, spend=0)
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(output, sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    run()
