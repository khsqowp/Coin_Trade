"""SA10 integrated smoke (BA4 36 + BA2 12 + BA3 grid, single vs 4-shard byte match) & 10M leaf extrapolation.

Purely synthetic. Zero real market data, zero holdout/sealed access, zero AWS/network calls.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(HERE), str(AWS_SPRINT), str(ORDERBLOCK)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ba2_loaders
import ba2_registry
import ba3_run
import ba4_registry
from ba4_test import synthetic_us
from hx_us import SYMBOLS as US_SYMBOLS
from research_paths import require_trading_data_dir, require_within_trading_data
from sa3_verify import _write_coin_parquet, _write_us_parquet
from sa8_audit import _make_coin_panel_with_late_listing_and_gap


def _sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, payload: object) -> Path:
    path = require_within_trading_data(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _run_cli(script: Path, *args: object) -> float:
    t0 = perf_counter()
    env = dict(os.environ)
    env["TRADING_DATA_DIR"] = str(require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")))
    subprocess.run([sys.executable, "-B", str(script), *map(str, args)], check=True, env=env)
    return perf_counter() - t0


def _parallel_cli(calls: list[tuple[Path, ...]]) -> float:
    t0 = perf_counter()
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futs = [pool.submit(_run_cli, *call) for call in calls]
        for f in futs:
            f.result()
    return perf_counter() - t0


def _axes_default(names: list[str]) -> dict[str, dict[str, list]]:
    return {
        name: {k: [v] for k, v in ba2_registry.get_plugin(name).default_params.items()}
        for name in names
    }


def _compare_dirs(single_dir: Path, shard_dir: Path, patterns: tuple[str, ...]) -> dict:
    single_files = sorted(p.name for pat in patterns for p in single_dir.glob(pat))
    shard_files = sorted(p.name for pat in patterns for p in shard_dir.glob(pat))
    same_names = single_files == shard_files
    mismatches = []
    hashes = {}
    for name in single_files:
        if name not in shard_files:
            mismatches.append(name)
            continue
        h1 = _sha256(single_dir / name)
        h2 = _sha256(shard_dir / name)
        hashes[name] = h1[:12]
        if h1 != h2:
            mismatches.append(name)
    return {
        "file_count": len(single_files),
        "same_names": same_names,
        "byte_match": same_names and not mismatches,
        "mismatches": mismatches,
        "hashes": hashes,
    }


def smoke_ba1_all_48(root: Path, work: Path) -> dict:
    """Run BA1 CLI single vs 4-shard on ALL 30 coin plugins (BA2 8 + BA4 22) and ALL 18 US plugins (BA2 4 + BA4 14)."""
    inputs = require_within_trading_data(root / "cache/ba1_inputs" / work.name)
    inputs.mkdir(parents=True, exist_ok=True)
    ba1_script = AWS_SPRINT / "ba1_batch.py"

    # 1) Coin: 400 days so even ba4_coin_year_high (warmup=366) runs cleanly!
    coin_pq = inputs / "sa10_coin_400d.parquet"
    coin_meta = _write_coin_parquet(coin_pq, n_days=400, last_day=date(2023, 6, 30), seed=20261210)
    all_coin_names = [p.name for p in ba2_registry.list_plugins("coin")] + [
        p.name for p in ba4_registry.NEW_PLUGINS if p.market == "coin"
    ]
    assert len(all_coin_names) == 30
    coin_cfg = _write_json(work / "sa10_ba1_coin_config.json", {
        "market": "crypto",
        "train_end": "2023-06-30",
        "min_qvol_usd": 1_000_000.0,
        "universe_modes": ["survivor_only", "with_delisted"],
        "survivorship_gap": 0.05,
        "checkpoint_groups": 1,
        "null_draws": 1000,
        "families": _axes_default(all_coin_names),
        "scenarios": [{"cost": 1, "delay": 0}, {"cost": 2, "delay": 0}, {"cost": 1, "delay": 1}],
        "panel": {
            "path": str(coin_pq.relative_to(root)),
            "sha256": coin_meta["sha256"],
            "universe": "um",
            "delisted": {s: f"external/crypto/binance_delisted/sa10/{s}" for s in coin_meta["delisted"]},
        },
    })
    out_c1 = work / "ba1_sa10_coin_single"
    out_c4 = work / "ba1_sa10_coin_4shard"
    if (out_c1 / "ba1_merge.json").exists() and (out_c4 / "ba1_merge.json").exists():
        t_c1, t_c4 = 0.0, 0.0
    else:
        t_c1 = _run_cli(ba1_script, "run", coin_cfg, out_c1, "--shard", "0/1")
        t_c1 += _run_cli(ba1_script, "merge", coin_cfg, out_c1, "--shard", "0/1")
        t_c4 = _parallel_cli([(ba1_script, "run", coin_cfg, out_c4, "--shard", f"{i}/4") for i in range(4)])
        t_c4 += _run_cli(ba1_script, "merge", coin_cfg, out_c4, "--shard", "0/4")

    c1_json = json.loads((out_c1 / "ba1_merge.json").read_bytes())
    c4_json = json.loads((out_c4 / "ba1_merge.json").read_bytes())
    coin_parity = _compare_dirs(out_c1, out_c4, ("ba1_merge.json", "ba1_part_*.parquet"))

    # 2) US ETF: 340 sessions so ALL 18 US plugins (BA2 warmup=253, BA4 warmup<=169) run cleanly!
    us_pq = inputs / "sa10_us_340d.parquet"
    us_meta = _write_us_parquet(us_pq, US_SYMBOLS, n_days=340, last_day=date(2018, 10, 26), seed=20261211)
    all_us_names = [p.name for p in ba2_registry.list_plugins("us_etf")] + [
        p.name for p in ba4_registry.NEW_PLUGINS if p.market == "us_etf"
    ]
    assert len(all_us_names) == 18
    us_cfg = _write_json(work / "sa10_ba1_us_config.json", {
        "market": "us",
        "train_end": "2018-10-26",
        "min_qvol_usd": 0.0,
        "universe_modes": ["survivor_only"],
        "survivorship_gap": 0.05,
        "checkpoint_groups": 1,
        "null_draws": 1000,
        "families": _axes_default(all_us_names),
        "scenarios": [{"cost": 1, "delay": 0}, {"cost": 2, "delay": 0}, {"cost": 1, "delay": 1}],
        "panel": {
            "path": str(us_pq.relative_to(root)),
            "sha256": us_meta["sha256"],
            "universe": "us_etf",
            "delisted": {},
        },
    })
    out_u1 = work / "ba1_sa10_us_single"
    out_u4 = work / "ba1_sa10_us_4shard"
    if (out_u1 / "ba1_merge.json").exists() and (out_u4 / "ba1_merge.json").exists():
        t_u1, t_u4 = 0.0, 0.0
    else:
        t_u1 = _run_cli(ba1_script, "run", us_cfg, out_u1, "--shard", "0/1")
        t_u1 += _run_cli(ba1_script, "merge", us_cfg, out_u1, "--shard", "0/1")
        t_u4 = _parallel_cli([(ba1_script, "run", us_cfg, out_u4, "--shard", f"{i}/4") for i in range(4)])
        t_u4 += _run_cli(ba1_script, "merge", us_cfg, out_u4, "--shard", "0/4")

    u1_json = json.loads((out_u1 / "ba1_merge.json").read_bytes())
    us_parity = _compare_dirs(out_u1, out_u4, ("ba1_merge.json", "ba1_part_*.parquet"))

    # 3) BA5 dry-run plan using our combined 30-plugin coin config (0 AWS calls!)
    ba5_spec = _write_json(work / "sa10_ba5_spec.json", {
        "config": str(coin_cfg),
        "run_id": "ba5-sa10-synthetic",
        "account": "123456789012",
        "region": "us-east-1",
        "bucket": "ba5-example-training",
        "ami": "ami-12345678",
        "subnet": "subnet-12345678",
        "security_group": "sg-12345678",
        "profile": "BA5Worker",
        "device": "/dev/sda1",
        "shards": 4,
        "attempts": 2,
        "disk_gib": 64,
        "instance_type": "c7i.2xlarge",
        "spot_usd_hour": "0.30",
        "budget_usd": "1.00",
        "overhead_reserve_usd": "0.10",
        "timeout_seconds": 1800,
    })
    ba5_plan_path = work / "sa10_ba5_plan.json"
    _run_cli(HERE / "ba5_launch.py", ba5_spec, "--plan-out", ba5_plan_path)
    ba5_plan = json.loads(ba5_plan_path.read_bytes())

    return {
        "coin_30_plugins": {
            "plugin_count": len(all_coin_names),
            "cells_counted": c1_json["cells_counted_in_denominator"],
            "status_counts": c1_json["status_counts"],
            "gate_pass_counts": c1_json["gate_pass_counts"],
            "single_seconds": round(t_c1, 3),
            "shard4_seconds": round(t_c4, 3),
            "single_vs_4shard_parity": coin_parity,
            "merge_json_sha256": _sha256(out_c1 / "ba1_merge.json")[:12],
            "batch_id": c1_json["batch"],
        },
        "us_18_plugins": {
            "plugin_count": len(all_us_names),
            "cells_counted": u1_json["cells_counted_in_denominator"],
            "status_counts": u1_json["status_counts"],
            "gate_pass_counts": u1_json["gate_pass_counts"],
            "single_seconds": round(t_u1, 3),
            "shard4_seconds": round(t_u4, 3),
            "single_vs_4shard_parity": us_parity,
            "merge_json_sha256": _sha256(out_u1 / "ba1_merge.json")[:12],
            "batch_id": u1_json["batch"],
        },
        "ba5_dry_run_plan": {
            "mode": ba5_plan["mode"],
            "planned_cells": ba5_plan["plan"]["planned_cells"],
            "batch_matches_ba1": ba5_plan["plan"]["batch"] == c1_json["batch"],
            "ba4_bundled": {"ba4_registry.py", "ba4_signals.py"} <= {
                Path(s).name for s in ba5_plan["plan"]["sources"]
            },
            "plan_sha256": _sha256(ba5_plan_path)[:12],
        },
    }


def smoke_ba3_grid_and_registered(root: Path, work: Path) -> dict:
    """Run BA3 CLI single vs 4-shard + merge on:
    (a) Coin threshold grid + ALL 11 BA4 long-only coin plugins
    (b) US ETF threshold grid + ALL 18 US plugins (BA2 4 + BA4 14)
    Check byte-for-byte SHA-256 match AND inode detachment!
    """
    ba3_inputs = require_within_trading_data(root / "cache/ba3_inputs" / work.name)
    ba3_inputs.mkdir(parents=True, exist_ok=True)
    ba3_approvals = require_within_trading_data(root / "cache/ba3_approvals")
    ba3_approvals.mkdir(parents=True, exist_ok=True)
    ba3_script = HERE / "ba3_run.py"

    def _run_market(market: str, source, reg_names: list[str], extra_axes: dict) -> dict:
        snap = ba3_inputs / f"sa10_{market}.npz"
        arrays = ba3_run.coin_snapshot_arrays(source) if market == "coin" else ba3_run.us_snapshot_arrays(source)
        if market == "coin":
            arrays.update({k: getattr(source, k) for k in ba3_run.COIN_SIGNAL_FIELDS})
        np.savez(snap, **arrays)
        snap_sha = _sha256(snap)
        cal_sha = ba3_run.calendar_digest(arrays["dates"])
        train_end = str(arrays["dates"][-1])
        appr = _write_json(ba3_approvals / f"sa10_{work.name}_{market}.json", {
            "market": market,
            "snapshot": str(snap.relative_to(root)),
            "snapshot_sha256": snap_sha,
            "train_end": train_end,
            "calendar_sha256": cal_sha,
        })
        cfg = _write_json(work / f"sa10_ba3_{market}_config.json", {
            "market": market,
            "train_npz": str(snap),
            "train_npz_sha256": snap_sha,
            "train_end": train_end,
            "train_approval": str(appr),
            "min_qvol_usd": source.min_qvol_usd if market == "coin" else 0.0,
            "axes": extra_axes,
            "families": ["momentum", "reversal"],
            "folds": 2,
            "coarse_stride": 1,
            "exhaustive": True,
            "registered_families": _axes_default(reg_names),
        })
        out1 = work / f"ba3_sa10_{market}_single"
        out4 = work / f"ba3_sa10_{market}_4shard"
        if (out1 / "ba3_run.json").exists() and (out4 / "ba3_run.json").exists():
            t1, t4 = 0.0, 0.0
        else:
            t1 = _run_cli(ba3_script, "--config", cfg, "--out", out1)
            t4 = _parallel_cli([(ba3_script, "--config", cfg, "--out", out4, "--shard", f"{i}/4") for i in range(4)])
            t4 += _run_cli(ba3_script, "--config", cfg, "--out", out4, "--merge", 4)

        m1 = json.loads((out1 / "ba3_run.json").read_bytes())
        m4 = json.loads((out4 / "ba3_run.json").read_bytes())
        parity = _compare_dirs(out1, out4, ("ba3_run.json", "ba3_cells_*.parquet", "ba3_terrain_*.parquet"))

        # Check inode detachment of merged artifacts vs shard dirs
        inode_detached = True
        shard_parent = out4.with_name(out4.name + "_shards_000004")
        checked_artifacts = 0
        for part in m4["artifacts"]:
            merged = out4 / part
            copies = list(shard_parent.glob(f"ba3_shard_*/{part}"))
            assert len(copies) == 1
            if merged.samefile(copies[0]) or merged.read_bytes() != copies[0].read_bytes():
                inode_detached = False
            checked_artifacts += 1

        # Verify all registered rows status == OK
        reg_rows = []
        for part in m1["artifacts"]:
            if not part.startswith("ba3_cells_"):
                continue
            for r in pq.read_table(out1 / part).to_pylist():
                if r.get("stage") == "registered":
                    reg_rows.append(r)

        return {
            "registered_plugin_count": len(reg_names),
            "total_cells": m1["cells_counted_in_denominator"],
            "exhaustive_cells": m1["exhaustive_cells"],
            "registered_cells": m1["registered_cells"],
            "registered_all_ok": all(r["status"] == "OK" for r in reg_rows),
            "single_seconds": round(t1, 3),
            "shard4_seconds": round(t4, 3),
            "single_vs_4shard_parity": parity,
            "inode_detached_all": inode_detached,
            "checked_artifacts": checked_artifacts,
            "manifest_sha256": _sha256(out1 / "ba3_run.json")[:12],
        }

    coin_src = _make_coin_panel_with_late_listing_and_gap(420)
    coin_lo_names = [p.name for p in ba4_registry.NEW_PLUGINS if p.market == "coin" and p.long_only]
    assert len(coin_lo_names) == 11
    us_src = synthetic_us(340)
    us_all_names = [p.name for p in ba2_registry.list_plugins("us_etf")] + [
        p.name for p in ba4_registry.NEW_PLUGINS if p.market == "us_etf"
    ]
    assert len(us_all_names) == 18
    axes_small = {"entry": [40, 60], "exit": [20, 40], "tp": [0.0, 0.04], "sl": [0.0, 0.02]}

    return {
        "coin_grid_plus_11_ba4_lo": _run_market("coin", coin_src, coin_lo_names, axes_small),
        "us_grid_plus_18_registered": _run_market("us_etf", us_src, us_all_names, axes_small),
    }


def smoke_ba4_builtin(work: Path) -> dict:
    out = work / "ba4_sa10_builtin.json"
    t = 0.0 if out.exists() else _run_cli(HERE / "ba4_batch.py", "--smoke", "--out", out)
    payload = json.loads(out.read_bytes())
    return {
        "seconds": round(t, 3),
        "cells_counted": payload["cells_counted_in_denominator"],
        "status_counts": payload["status_counts"],
        "gate_pass_counts": payload["gate_pass_counts"],
        "all_1000_unique_shifts": all(
            r["null_stats"]["n_unique_sampled_shifts"] == 1000 for r in payload["records"]
        ),
        "sha256": _sha256(out)[:12],
    }


def benchmark_10m_extrapolation(root: Path, work: Path) -> dict:
    """Measure isolated single-worker throughput & peak RSS on 1,095d x 54-symbol synthetic coin panel,
    and extrapolate linearly to 10,000,000 leaves."""
    env = dict(os.environ)
    env["TRADING_DATA_DIR"] = str(root)

    # Subprocess 1: BA1 + BA2 (ba2_coin_funding_carry) & BA1 + BA4 (ba4_coin_vol_breakout), 2 cells each w/ 1000 shifts
    bench_ba1_code = f"""
import json, os, resource, sys
from datetime import date
from pathlib import Path
from time import perf_counter
sys.path.insert(0, {str(HERE)!r})
sys.path.insert(0, {str(AWS_SPRINT)!r})
sys.path.insert(0, {str(ORDERBLOCK)!r})
import ba1_batch, ba1_panel
from sa3_verify import _write_coin_parquet
from research_paths import require_within_trading_data

root = Path(os.environ["TRADING_DATA_DIR"])
inp = require_within_trading_data(root / "cache/ba1_inputs/sa10_bench_10m")
inp.mkdir(parents=True, exist_ok=True)
pq_path = inp / "coin_1095x54.parquet"
meta = _write_coin_parquet(pq_path, n_days=1095, last_day=date(2023, 11, 6), n_surv=46, n_delist=8, seed=99)

def bench_family(fam, params):
    cfg = {{
        "market": "crypto", "train_end": "2023-11-06", "min_qvol_usd": 1_000_000.0,
        "universe_modes": ["survivor_only", "with_delisted"], "survivorship_gap": 0.05,
        "checkpoint_groups": 1, "null_draws": 1000,
        "families": {{fam: params}},
        "scenarios": [{{"cost": 1, "delay": 0}}],
        "panel": {{"path": str(pq_path.relative_to(root)), "sha256": meta["sha256"],
                   "universe": "um", "delisted": {{s: f"external/crypto/binance_delisted/syn/{{s}}" for s in meta["delisted"]}}}},
    }}
    out = require_within_trading_data(Path({str(work)!r}) / f"ba1_bench_v3_{{fam}}")
    out.mkdir(parents=True, exist_ok=True)
    ev = ba1_panel.build_evaluator(cfg)
    bid = ba1_panel.batch_identity(cfg)
    t0 = perf_counter()
    ba1_batch.run_shard(cfg, ev, out, 0, 1, bid)
    sec = perf_counter() - t0
    part_bytes = sum(p.stat().st_size for p in out.glob("ba1_part_*.parquet"))
    rss_mib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    return {{"cells": 2, "seconds": sec, "sec_per_cell": sec / 2.0, "part_bytes": part_bytes, "bytes_per_row": part_bytes / 2.0, "peak_rss_mib": rss_mib}}

res = {{
    "ba1_ba2_funding_carry": bench_family("ba2_coin_funding_carry", {{"lb": [14], "k": [3], "rebal_step": [2], "weighting": ["equal"]}}),
    "ba1_ba4_vol_breakout": bench_family("ba4_coin_vol_breakout", {{"lb": [21], "k": [2], "rebal_step": [5]}}),
}}
print(json.dumps(res))
"""
    p1 = subprocess.run([sys.executable, "-B", "-c", bench_ba1_code], capture_output=True, text=True, check=True, env=env)
    b1 = json.loads(p1.stdout.strip().splitlines()[-1])

    # Subprocess 2: BA3 vectorized threshold benchmark on 1,095d x 54 symbols (2,048 cells)
    bench_ba3_code = f"""
import json, os, resource, sys
from pathlib import Path
from time import perf_counter
import numpy as np
sys.path.insert(0, {str(HERE)!r})
sys.path.insert(0, {str(ORDERBLOCK)!r})
import ba3_run
from research_paths import require_within_trading_data

out = require_within_trading_data(Path({str(work)!r}) / "ba3_bench_10m_v3")
out.mkdir(parents=True, exist_ok=True)
panel = ba3_run.synthetic("coin", days=1095, n=54)
score = ba3_run.score_for(panel, "momentum", (21, 1.0))
rules = np.array([[e, x, t, s] for e in np.linspace(30, 75, 8) for x in np.linspace(10, 50, 8) for t in (0., .02, .05, .1) for s in (0., .01, .02, .03, .04, .05, .07, .1)])[:2048]
t0 = perf_counter()
n_rows = 0
with ba3_run.PartWriter(out, "ba3_cells", ba3_run.ROW) as writer:
    for first in range(0, len(rules), 128):
        n, _ = ba3_run.evaluate(writer, (panel, score), "momentum", rules[first:first+128], -1, "bench", "all", ((1., 1),), paired=False)
        n_rows += n
sec = perf_counter() - t0
part_bytes = sum(p.stat().st_size for p in out.glob("ba3_cells_*.parquet"))
rss_mib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
print(json.dumps({{"cells": n_rows, "seconds": sec, "sec_per_cell": sec / n_rows, "part_bytes": part_bytes, "bytes_per_row": part_bytes / n_rows, "peak_rss_mib": rss_mib}}))
"""
    p2 = subprocess.run([sys.executable, "-B", "-c", bench_ba3_code], capture_output=True, text=True, check=True, env=env)
    b3 = json.loads(p2.stdout.strip().splitlines()[-1])

    N = 10_000_000

    def _extrap(obs: dict, bytes_per_row_override: float | None = None, rows_per_file: int = 49_152) -> dict:
        bpr = bytes_per_row_override if bytes_per_row_override is not None else obs["bytes_per_row"]
        worker_hours = (obs["sec_per_cell"] * N) / 3600.0
        return {
            "observed_cells": obs["cells"],
            "observed_seconds": round(obs["seconds"], 3),
            "sec_per_cell": round(obs["sec_per_cell"], 6),
            "observed_peak_rss_mib": round(obs["peak_rss_mib"], 1),
            "bytes_per_row": round(bpr, 2),
            "extrap_10m_worker_hours": round(worker_hours, 2),
            "extrap_10m_16_workers_days": round(worker_hours / (16.0 * 24.0), 2),
            "extrap_10m_disk_gib": round((bpr * N) / (1024.0 ** 3), 2),
            "extrap_10m_part_files": math.ceil(N / rows_per_file),
        }

    # For BA1 realistic bytes/row at scale, use amortized bytes/row from our 180-cell coin smoke (measured accurately below)
    return {
        "panel_shape": "1095d x 54 symbols (synthetic coin)",
        "ba1_ba2_funding_carry": _extrap(b1["ba1_ba2_funding_carry"]),
        "ba1_ba4_vol_breakout": _extrap(b1["ba1_ba4_vol_breakout"]),
        "ba3_vectorized_threshold": _extrap(b3, rows_per_file=200_000),
        "multiplicity_at_10m": {
            "bonferroni_alpha": 0.05 / N,
            "circular_1000_min_p": 1.0 / 1001.0,
            "gap_ratio": (1.0 / 1001.0) / (0.05 / N),
            "min_unique_shifts_needed": int(N / 0.05) - 1,
        },
    }


def main() -> int:
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    work = require_within_trading_data(root / "cache/sa10_smoke_20261207")
    work.mkdir(parents=True, exist_ok=True)

    ba1_res = smoke_ba1_all_48(root, work)
    ba3_res = smoke_ba3_grid_and_registered(root, work)
    ba4_res = smoke_ba4_builtin(work)
    bench_res = benchmark_10m_extrapolation(root, work)

    # Amortized BA1 bytes/row from 180-cell coin run (more accurate than 2-cell Parquet footer overhead)
    c1_dir = work / "ba1_sa10_coin_single"
    c1_part_bytes = sum(p.stat().st_size for p in c1_dir.glob("ba1_part_*.parquet"))
    c1_bpr = c1_part_bytes / 180.0
    bench_res["ba1_amortized_180cell_bytes_per_row"] = round(c1_bpr, 2)
    bench_res["ba1_amortized_10m_disk_gib"] = round((c1_bpr * 10_000_000) / (1024.0 ** 3), 2)

    report = {
        "lane": "SA10",
        "scope": "SYNTHETIC_ONLY",
        "real_market_bytes": 0,
        "holdout_or_sealed_bytes": 0,
        "cells_counted_in_denominator": 0,
        "aws_calls": 0,
        "spend_usd": 0,
        "ba1_all_48_plugins": ba1_res,
        "ba3_grid_and_registered": ba3_res,
        "ba4_builtin_smoke": ba4_res,
        "extrapolation_10m": bench_res,
    }
    out_path = _write_json(work / "sa10_smoke.json", report)
    digest = _sha256(out_path)
    print(f"SA10_SMOKE_OK {out_path} sha256={digest[:12]}")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
