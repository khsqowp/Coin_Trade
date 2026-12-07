"""Re-run synthetic BA1–BA4 integration across the SA10 catalog."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import os
from pathlib import Path
import sys

import ba2_registry
import ba4_registry
from ba4_smoke_fx7 import verify_ba2_grid
from hx_us import SYMBOLS
from research_paths import require_trading_data_dir, require_within_trading_data
from sa10_smoke import (
    AWS_SPRINT, _axes_default, _compare_dirs, _parallel_cli, _run_cli, _sha256,
    _write_coin_parquet, _write_json, _write_us_parquet, smoke_ba3_grid_and_registered,
    smoke_ba4_builtin,
)


def ba1_market(root, work, market):
    coin = market == "crypto"
    inputs = require_within_trading_data(root / "cache/ba1_inputs" / work.name)
    inputs.mkdir(exist_ok=True)
    panel = inputs / f"ba4_fx10_{market}.parquet"
    end = date(2023, 6, 30) if coin else date(2018, 10, 26)
    meta = (_write_coin_parquet(panel, n_days=400, last_day=end, seed=20261210) if coin else
            _write_us_parquet(panel, SYMBOLS, n_days=340, last_day=end, seed=20261211))
    plugin_market = "coin" if coin else "us_etf"
    names = [p.name for p in ba2_registry.list_plugins(plugin_market)]
    names += [p.name for p in ba4_registry.NEW_PLUGINS if p.market == plugin_market]
    config = _write_json(work / f"ba4_fx10_ba1_{market}_config.json", dict(
        market=market, train_end=str(end), min_qvol_usd=1_000_000 if coin else 0,
        universe_modes=["survivor_only", "with_delisted"] if coin else ["survivor_only"],
        survivorship_gap=.05, checkpoint_groups=1, null_draws=1000, families=_axes_default(names),
        scenarios=[dict(cost=cost, delay=lag) for cost, lag in ((1, 0), (2, 0), (1, 1))],
        panel=dict(path=str(panel.relative_to(root)), sha256=meta["sha256"],
                   universe="um" if coin else "us_etf", delisted={
                       symbol: f"external/crypto/binance_delisted/synthetic/{symbol}"
                       for symbol in meta.get("delisted", ())})))
    script = AWS_SPRINT / "ba1_batch.py"
    single, sharded = (work / f"ba1_{market}_{suffix}" for suffix in ("single", "4shard"))
    _run_cli(script, "run", config, single, "--shard", "0/1")
    _run_cli(script, "merge", config, single, "--shard", "0/1")
    _parallel_cli([(script, "run", config, sharded, "--shard", f"{i}/4") for i in range(4)])
    _run_cli(script, "merge", config, sharded, "--shard", "0/4")
    manifest = single / "ba1_merge.json"
    payload = json.loads(manifest.read_bytes())
    parity = _compare_dirs(single, sharded, ("ba1_merge.json", "ba1_part_*.parquet"))
    expected = 180 if coin else 54
    assert payload["cells_counted_in_denominator"] == expected
    assert payload["status_counts"] == {"ok": expected}
    assert parity["byte_match"] and parity["file_count"] == len(names) + 1
    return dict(json=str(manifest.relative_to(root)), sha256=_sha256(manifest)[:12], parity=parity,
                **{key: payload[key] for key in (
                    "cells_counted_in_denominator", "status_counts", "gate_pass_counts")})


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    work = require_within_trading_data(Path(sys.argv[1]))
    if work.parent != root / "cache" or not work.name.startswith("ba4_fx10_"):
        raise ValueError("expected new cache/ba4_fx10_* output")
    work.mkdir()
    jobs = dict(ba1_coin=(ba1_market, root, work, "crypto"),
                ba1_us=(ba1_market, root, work, "us"),
                ba3=(smoke_ba3_grid_and_registered, root, work),
                ba4=(smoke_ba4_builtin, work))
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futures = {name: pool.submit(fn, *args) for name, (fn, *args) in jobs.items()}
        results = {name: future.result() for name, future in futures.items()}
    for result in results["ba3"].values():
        assert result["single_vs_4shard_parity"]["byte_match"]
        assert result["registered_all_ok"] and result["inode_detached_all"]
    assert results["ba4"]["status_counts"] == {"OK": 12}
    assert results["ba4"]["all_1000_unique_shifts"]
    results.update(ba2_grid=verify_ba2_grid(), real_market_cells=0, holdout_or_sealed_bytes=0, spend=0)
    print(_write_json(work / "ba4_fx10_smoke.json", results))


if __name__ == "__main__":
    main()
