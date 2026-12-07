"""BA3 interrupted-resume and cross-core cutoff checks on SA7 fixtures."""
from hashlib import sha256
import json
import os
from unittest.mock import patch

import numpy as np

import sa3_verify as fixtures
import sa6_audit as prior


def ba3_resume(work, smoke, cfg):
    runner = fixtures.ba3_run
    out = work / "ba3_sa7_interrupted"
    args = ["--config", str(cfg), "--out", str(out)]
    original = runner.walk_checkpoint
    calls = 0

    def interrupt(*parameters):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise InterruptedError("SA7 interruption before second fold")
        return original(*parameters)

    with patch.object(runner, "walk_checkpoint", side_effect=interrupt):
        try:
            runner.main(args)
        except InterruptedError:
            pass
        else:
            raise AssertionError("interruption missing")
    assert not (out / "ba3_run.json").exists()
    prior_parts = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in out.glob("*.parquet")}
    assert prior_parts
    runner.main(args)
    assert all((out / key).stat().st_mtime_ns == value[0] and
               (out / key).read_bytes() == value[1] for key, value in prior_parts.items())
    single = smoke / "ba3_sa3_smoke"
    resumed = (out / "ba3_run.json").read_bytes()
    assert resumed == (single / "ba3_run.json").read_bytes()
    manifest = json.loads(resumed)
    names = manifest["artifacts"]
    assert all((out / key).read_bytes() == (single / key).read_bytes() for key in names)
    merged = smoke / "ba3_sa7_shared_coin_4shard"
    partials = merged.with_name(merged.name + "_shards_000004")
    same_inode = sum(any(os.path.samestat((merged / key).stat(), path.stat())
                         for path in partials.glob(f"*/{key}")) for key in names)
    return dict(reused_parts=len(prior_parts), identical_artifacts=len(names),
                identical_manifest=True, hardlinked_artifacts=same_inode,
                count=manifest["cells_counted_in_denominator"])


def null_offsets():
    runner = fixtures.ba3_run
    shape = (1300, 2)
    dates = np.datetime64("2015-01-01") + np.arange(shape[0])
    price = np.full(shape, 100.)
    active = np.ones(shape, dtype=bool)
    panel = runner.Panel("us_etf", dates, ("X", "Y"), price, price,
                         np.zeros((1300, 3, 2)), active, active, ~active,
                         np.ones(2, dtype=bool), 0., 0.).validate()
    days = np.arange(60, 1298, 21)
    tape = np.zeros(panel.opens.shape)
    observed = dict(net_return=0., sharpe=0.)
    return runner.registered_null(panel, tape, days, 0., 1, observed, 252., 7717)


def main():
    root = fixtures.require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    paths = [fixtures.require_within_trading_data(root / path) for path in (
        "cache/sa7_resume_final_20261207", "cache/ba1_inputs/sa7_resume_final_20261207",
        "cache/ba3_inputs/sa7_resume_final_20261207", "cache/sa7_smoke_20261207",
        "cache/ba3_inputs/sa7_smoke_20261207/sa3_smoke_ba3_coin.json",
    )]
    work, ba1, ba3, smoke, cfg = paths
    for directory in (work, ba1, ba3):
        directory.mkdir()
    result = dict(boundaries=prior.boundaries(root, ba1, ba3),
                  resume=ba3_resume(work, smoke, cfg), registered_null=null_offsets())
    output = work / "sa7_resume.json"
    output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(output, sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
