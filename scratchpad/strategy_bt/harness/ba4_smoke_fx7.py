"""Run BA1/BA2/BA3/BA4 CLI smoke on generated TRAIN-shaped fixtures only."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pyarrow.parquet as pq

from ba2_eval import compute_circular_null_resolution
from ba2_registry import get_plugin, list_plugins
from ba2_smoke_run import apply_batch_post_processing
from ba3_run import COIN_SIGNAL_FIELDS, calendar_digest, coin_snapshot_arrays, us_snapshot_arrays
from ba4_test import synthetic_us
from research_paths import require_trading_data_dir, require_within_trading_data
from sa3_verify import _write_coin_parquet
from sa8_audit import _make_coin_panel_with_late_listing_and_gap

HERE = Path(__file__).resolve().parent


def write_json(path, payload):
    with require_within_trading_data(path).open("x") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return path


def axes(families):
    return {name: {key: [value] for key, value in get_plugin(name).default_params.items()}
            for name in families}


def run_cli(script, *args):
    subprocess.run([sys.executable, "-B", str(script), *map(str, args)], check=True)


def parallel(calls):
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        for future in [pool.submit(run_cli, *call) for call in calls]:
            future.result()


def verify_ba2_grid():
    rows = []
    for plugin in list_plugins():
        coin = plugin.market == "coin"
        stop, final_bar = (1095, 1095) if coin else (3398, 3399)
        for params in plugin.iter_param_dicts():
            days = np.arange(plugin.warmup, stop, plugin.step_fn(params))
            ns = compute_circular_null_resolution(days, final_bar=final_bar)
            floor = ns["min_achievable_p"]
            rows.append(dict(market=plugin.market, status="OK",
                universe_mode="with_delisted" if coin else "survivor_only",
                metrics=dict(sharpe=3., n_obs=1000, max_year_log_share=.45),
                benchmarks=dict(beats_static_benchmark=True),
                oos_checks=dict(time_oos_pass=True, symbol_oos_pass=True, concentration_pass=True),
                stress_retention=dict(stress_pass=True),
                null_stats=dict(ns, n_shifts=ns["n_shifts_evaluated"], null_skipped=False,
                                emp_p_net=floor, emp_p_sharpe=floor)))
    result = {}
    for name in ("coin", "us_etf", "global"):
        scope = deepcopy([r for r in rows if name in (r["market"], "global")])
        n = apply_batch_post_processing(scope)
        assert n == {"coin": 462, "us_etf": 196, "global": 658}[name]
        gates = {key: sum(r["post_processing"][key] for r in scope) for key in
                 ("null_resolution_pass", "null_pass", "passes_adjusted_gate")}
        first = min(r["post_processing"]["holm_p_net"] for r in scope)
        assert first == n / 1001 and gates["null_resolution_pass"] == n and not gates["null_pass"]
        result[name] = dict(cells=n, first_holm_p=first, **gates)
    return result


def smoke_ba5(work, ba1_config, batch):
    settings = write_json(work / "ba4_fx7_ba5_spec.json", dict(
        config=str(ba1_config), run_id="ba5-fx7-synthetic", account="123456789012",
        region="us-east-1", bucket="ba5-example-training", ami="ami-12345678",
        subnet="subnet-12345678", security_group="sg-12345678", profile="BA5Worker",
        device="/dev/sda1", shards=2, attempts=2, disk_gib=64,
        instance_type="c7i.2xlarge", spot_usd_hour="0.30", budget_usd="1.00",
        overhead_reserve_usd="0.10", timeout_seconds=1800))
    path = work / "ba4_fx7_ba5_plan.json"
    run_cli(HERE / "ba5_launch.py", settings, "--plan-out", path)
    report = json.loads(path.read_bytes())
    plan = report["plan"]
    assert report["mode"] == "dry-run" and plan["planned_cells"] == 18 and plan["batch"] == batch
    assert {"ba4_registry.py", "ba4_signals.py"} <= {Path(name).name for name in plan["sources"]}
    return dict(json=str(path.relative_to(work.parent)), sha256=sha256(path.read_bytes()).hexdigest(),
                planned=plan["planned_cells"], mode=report["mode"])


def smoke_ba1(cache, work):
    inputs = require_within_trading_data(cache / "ba1_inputs" / work.name)
    inputs.mkdir()
    source = inputs / "ba4_fx7_coin.parquet"
    meta = _write_coin_parquet(source, n_days=220, last_day=date(2023, 6, 30))
    config = write_json(work / "ba4_fx7_ba1_config.json", dict(
        market="crypto", train_end="2023-06-30", min_qvol_usd=1_000_000,
        universe_modes=["survivor_only", "with_delisted"], survivorship_gap=.05,
        checkpoint_groups=1, null_draws=1000,
        families=axes(["ba2_coin_funding_carry", "ba4_coin_btc_rotation", "ba4_coin_vol_breakout"]),
        scenarios=[dict(cost=cost, delay=lag) for cost, lag in ((1, 0), (2, 0), (1, 1))],
        panel=dict(path=str(source.relative_to(cache.parent)), sha256=meta["sha256"],
                   universe="um", delisted={
            name: f"external/crypto/binance_delisted/synthetic/{name}" for name in meta["delisted"]})))
    script = HERE.parent / "aws_sprint/ba1_batch.py"
    out = work / "ba1_fx7_combined"
    parallel([(script, "run", config, out, "--shard", f"{index}/2") for index in range(2)])
    run_cli(script, "merge", config, out, "--shard", "0/2")
    result = out / "ba1_merge.json"
    content = json.loads(result.read_bytes())
    assert content["status_counts"] == {"ok": 18}, content["status_counts"]
    evidence = []
    for path in sorted(out.glob("ba1_part_*.parquet")):
        for item in pq.read_table(path, columns=["evidence"]).column(0).to_pylist():
            evidence.append(json.loads(item))
    assert len(evidence) == 18 and all(e["null_resolution_warning"] for e in evidence)
    return result, dict(cells=content["cells_counted_in_denominator"],
                        status_counts=content["status_counts"], gate_pass_counts=content["gate_pass_counts"],
                        ba5=smoke_ba5(work, config, content["batch"]))


def smoke_ba3(cache, work, market, source, families):
    inputs = require_within_trading_data(cache / "ba3_inputs" / work.name)
    inputs.mkdir(exist_ok=True)
    snapshot = inputs / f"ba4_fx7_{market}.npz"
    arrays = coin_snapshot_arrays(source) if market == "coin" else us_snapshot_arrays(source)
    if market == "coin":
        arrays.update({name: getattr(source, name) for name in COIN_SIGNAL_FIELDS})
    with snapshot.open("xb") as handle:
        np.savez(handle, **arrays)
    snapshot_pin = sha256(snapshot.read_bytes()).hexdigest()
    root = require_trading_data_dir(os.environ["TRADING_DATA_DIR"])
    tag = work.name + "_" + market
    approval = write_json(cache / "ba3_approvals" / f"{tag}.json", dict(
        market=market, snapshot=str(snapshot.relative_to(root)), snapshot_sha256=snapshot_pin,
        train_end=str(arrays["dates"][-1]), calendar_sha256=calendar_digest(arrays["dates"])))
    config = write_json(work / f"ba4_fx7_ba3_{market}_config.json", dict(
        market=market, train_npz=str(snapshot), train_npz_sha256=snapshot_pin,
        train_end=str(arrays["dates"][-1]), train_approval=str(approval),
        min_qvol_usd=source.min_qvol_usd if market == "coin" else 0,
        registered_families=axes(families)))
    out = work / f"ba3_fx7_{market}"
    prefix = (HERE / "ba3_run.py", "--config", config, "--out", out)
    parallel([(*prefix, "--shard", f"{index}/2") for index in range(2)])
    run_cli(*prefix, "--merge", 2)
    result = out / "ba3_run.json"
    content = json.loads(result.read_bytes())
    assert content["cells_counted_in_denominator"] == 6
    rows = []
    for part in content["artifacts"]:
        merged = out / part
        copies = list(out.with_name(out.name + "_shards_000002").glob(f"ba3_shard_*/{part}"))
        assert len(copies) == 1 and not merged.samefile(copies[0])
        assert merged.read_bytes() == copies[0].read_bytes()
        rows.extend(pq.read_table(merged).to_pylist())
    assert all(row["status"] == "OK" for row in rows), [(row["plugin"], row["status"]) for row in rows]
    diagnostics = [json.loads(row["registered_diagnostics_json"]) for row in rows]
    assert all(row["null"]["draws"] == 1000 for row in diagnostics)
    gates = {key: sum(row["gates"][key] for row in diagnostics) for key in diagnostics[0]["gates"]}
    return result, dict(cells=len(rows), gates=gates, independently_copied_artifacts=len(content["artifacts"]))


def main():
    cache = require_within_trading_data(Path("cache"))
    work = require_within_trading_data(Path(sys.argv[1]))
    if work.parent != cache or not work.name.startswith("ba4_fx7_"):
        raise ValueError("expected new cache/ba4_fx7_* output")
    work.mkdir()
    ba4 = work / "ba4_fx7_builtin.json"
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = dict(
            ba1_ba2_ba4=pool.submit(smoke_ba1, cache, work),
            ba3_ba4_coin=pool.submit(smoke_ba3, cache, work, "coin",
                _make_coin_panel_with_late_listing_and_gap(),
                ["ba4_coin_vol_breakout", "ba4_coin_range_compression"]),
            ba3_ba4_us=pool.submit(smoke_ba3, cache, work, "us_etf", synthetic_us(),
                ["ba2_us_vol_scaling", "ba4_us_etf_downside_adjusted"]),
            ba4=pool.submit(run_cli, HERE / "ba4_batch.py", "--smoke", "--out", ba4))
        ba4_results = {}
        for name, job in jobs.items():
            result = job.result()
            if result is None:
                payload = json.loads(ba4.read_bytes())
                assert payload["status_counts"] == {"OK": 12}
                assert all(r["null_stats"]["n_unique_sampled_shifts"] == 1000 for r in payload["records"])
                result = ba4, {key: payload[key] for key in ("status_counts", "gate_pass_counts")}
            path, info = result
            ba4_results[name] = dict(info, json=str(path.relative_to(cache)),
                                     sha256=sha256(path.read_bytes()).hexdigest())
    info = dict(scope="SYNTHETIC_ONLY", real_market_cells=0, cells_counted_in_denominator=0,
                holdout_or_sealed_bytes=0, spend=0, ba2_grid=verify_ba2_grid(), runs=ba4_results)
    print(write_json(work / "ba4_fx7_smoke.json", info))


if __name__ == "__main__":
    main()
