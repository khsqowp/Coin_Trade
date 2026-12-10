"""Reproduce r3 KEEP tapes and bound Holm rejection without a large null run."""
from hashlib import sha256
import json

from ba5_common import atomic, data, encode
from ba6_effective_trials import ReturnSample, adjustments, dsr
from rm2_funnel import resolution, screen
from rm2_null import bootstrap_mean_null
from z12_standalone_run import prepare
from z14_run import relative, restore
from z17_audit import connect, root, source, spec, Deadline
from z17_design import records

PREFIX_PATHS = 4096


def main():
    merge = json.loads(data(root() / "z17_merge.json").read_bytes())
    n = merge["summary"]["cells_counted_in_denominator"]
    keep = [(market, row) for market in ("coin", "us") for row in records("r3", market)
            if row["status"] == "KEEP"]
    if len(keep) > 300:
        result = dict(keep=len(keep), status="not_run_keep_exceeds_local_limit", raw_trials=n)
    elif not keep:
        result = dict(keep=0, status="no_roster", raw_trials=n)
    else:
        result = test_keep(keep, n)
    atomic(data(root() / "z17_stats.json"), encode(result))
    print(result, flush=True)


def test_keep(keep, n):
    runs = {r.grid.market: r for r in prepare(source("r3")[1], spec("r3"), Deadline(1200))}
    test, calibration, effects, refs, differences = {}, {}, {}, {}, []
    with connect() as db:
        for market, row in keep:
            cid = row["base_id"]
            payload, = db.execute("SELECT payload FROM cells WHERE id=?", (cid,)).fetchone()
            cell = json.loads(payload)
            a, b, ref, diff = restore(runs[market], dict(
                row, ordinal=int(cell["source_ref"]),
                scores=relative(json.loads(cell["metrics_json"]), market)))
            calibration[cid], test[cid], refs[cid] = a, b, ref
            effects[cid] = row["margins"][0]
            differences.append(diff)
    clusters = ReturnSample(capacity=len(keep))
    sample = ReturnSample()
    for cid, tape in calibration.items():
        clusters.add(cid, tape)
        sample.add(cid, tape)
    cluster_info = clusters.estimate(n)
    groups = cluster_info["sample_clusters"]
    if cluster_info["sampled_tapes"] != len(keep):
        raise ValueError("KEEP clustering is incomplete")
    reps = [min(group, key=lambda cid: (-effects[cid], cid)) for group in groups]
    roster = screen({cid: effects[cid] for cid in reps}, dict.fromkeys(reps, 1.0),
                    limit=20, minimum=5e-324)
    effective = sample.estimate(n)["effective_trials"]
    paths = resolution(n, effective)["full_paths"]
    return dict(keep=len(keep), clusters=len(groups), raw_trials=n, effective=effective,
                max_replay_delta=max(differences), full_paths=paths, paths_run=PREFIX_PATHS,
                scores=prefix_scores(roster, n, effective, test, refs, paths))


def prefix_scores(roster, n, effective, test, refs, full_paths):
    # RM2 consumes full chunks of 4096 paths, so this prefix is exact.
    observed = {}
    for cid in roster:
        observed[cid] = [bootstrap_mean_null(
            test[cid]["daily_returns"], paths=PREFIX_PATHS, method=method,
            seed=int(sha256(encode([cid, method])).hexdigest()[:16], 16)).exceedances
            for method in ("stationary", "fixed")]
    lower = {cid: (max(tails) + 1) / (full_paths + 1) for cid, tails in observed.items()}
    adjusted = adjustments(lower, n, effective)
    return {cid: dict(reference=refs[cid], exceedances=observed[cid], raw_p_lower=lower[cid],
                      raw_p_prefix=(max(observed[cid])+1)/(PREFIX_PATHS+1),
                      bonferroni_lower=adj[0], holm_lower=adj[1],
                      effective_bonferroni_lower=adj[2], effective_holm_lower=adj[3],
                      holm="FAIL" if adj[1] > .05 + 1e-12 else "UNVERIFIED",
                      dsr=dsr(test[cid], effective))
            for cid, adj in adjusted.items()}


if __name__ == "__main__":
    main()
