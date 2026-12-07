"""SA9 offline synthetic checks. A client sentinel substitutes for every AWS factory exercised."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from fractions import Fraction
from io import BytesIO, StringIO
import itertools
import json
import math
import os
from pathlib import Path
from statistics import NormalDist, fmean, stdev
import sys
from unittest.mock import Mock, patch

def offline(event, args):
    if event.startswith("socket."):
        raise AssertionError("SA9 network fence: " + event)

sys.addaudithook(offline)
assert os.environ["TRADING_DATA_DIR"] == "/home/noroot/CODE/Coin_Trade/trading_data"

import pyarrow as pa
import pyarrow.parquet as pq

import ba5_common as common
import ba5_launch as launch
import ba5_teardown as teardown
import ba5_worker as worker
from ba5_cost import limits, estimate
from ba6_effective_trials import ReturnSample, adjustments, dsr
from ba6_gates import null_p
from ba6_surface import Surface

results = {}

def record(label, expected, observed):
    results[label] = dict(expected=expected, observed=observed, passed=observed == expected)

def rejected(label, operation, expected=True):
    try:
        operation()
    except (ValueError, TypeError, KeyError, SystemExit, RuntimeError):
        record(label, expected, True)
    else:
        record(label, expected, False)

limit = date(2023, 11, 6)
valid_schema = {"date": pa.array([limit], type=pa.date32()), "symbol": ["SYN"]}

def panel(columns, *, stats=True):
    stream = BytesIO()
    pq.write_table(pa.table(columns), stream, write_statistics=stats)
    stream.seek(0)
    return stream

for label, fields in {
    "sealed_extra_column": dict(extra_date=[date(2026, 6, 1)]),
    "unknown_price_column": dict(extra_price=[1]),
    "nested_price": dict(close=[[1.0]]),
    "text_price": dict(close=["1.0"]),
    "integer_symbol": dict(symbol=[1]),
    "timestamp_date": dict(date=pa.array([0], type=pa.timestamp("s"))),
    "null_date": dict(date=pa.array([None], type=pa.date32())),
    "holdout_close_day": dict(date=pa.array([date(2023, 11, 7)], type=pa.date32())),
    "sealed_close_day": dict(date=pa.array([date(2026, 6, 1)], type=pa.date32())),
}.items():
    rejected(label, lambda: common.footer(panel(valid_schema | fields), limit))
rejected("missing_statistics", lambda: common.footer(panel(valid_schema, stats=False), limit))
rejected("missing_required_fields", lambda: common.footer(panel(valid_schema), limit, require_all=True))
rejected("sealed_limit", lambda: common.footer(panel(valid_schema), date(2026, 6, 1)))
rejected("malformed_parquet", lambda: common.footer(BytesIO(b"not parquet"), limit))
rejected("untrusted_footer_date_scan", lambda: common.verify_panel_dates(
    panel(valid_schema | {"date": pa.array([date(2026, 6, 1)], type=pa.date32())}).getvalue(), limit))
for market, end in (("crypto", "2023-11-07"), ("us", "2018-10-27"), ("kr", "2018-10-27"),
                    ("crypto", "20231106"), ("us", "2026-06-01")):
    rejected("cutoff_" + market + "_" + end, lambda: common.train_cutoff(dict(market=market, train_end=end)))
for label, path in (("path_parent", "cache/ba1_inputs/../s.parquet"),
                    ("path_wrong_subdir", "cache/ba5_fake/s.parquet"),
                    ("path_extension", "cache/ba1_inputs/s.csv")):
    rejected(label, lambda: common.panel_snapshot(dict(market="crypto", train_end=str(limit), panel={"path": path})))
for run_id in ("*", "ba5-a*", "ba5-?", "../ba5-a", "BA5-a", "ba5-" + "a" * 49):
    ec2 = Mock()
    rejected("teardown_" + run_id, lambda: teardown.tagged(ec2, run_id))
    ec2.get_paginator.assert_not_called()
with redirect_stderr(StringIO()):
    for flags in (["--execute"], ["--cleanup"], ["--approval-file", "synthetic"]):
        with patch.object(launch, "prepare") as prepare:
            rejected("cli_" + flags[0], lambda: launch.main(["unread", *flags]))
            prepare.assert_not_called()

class ClientBoundary(Exception):
    pass

def boundary(label, module, operation):
    with patch.object(module, "aws_clients", side_effect=ClientBoundary) as factory:
        try:
            operation()
        except ClientBoundary:
            pass
        record(label, 0, factory.call_count)

boundary("controller_direct_no_approval", launch, lambda: launch.execute({"region": "synthetic"}, {}, {}, b"", 0))
with patch.object(worker, "data", return_value="unused"), patch.object(worker.shutil, "disk_usage") as disk:
    disk.return_value.free = 64 * 1024**3
    boundary("worker_no_approval", worker,
             lambda: worker.main(["synthetic", "synthetic", "synthetic", "ba5-syn", "4102444800", "invalid"]))

null = dict(n_shifts=1000, n_unique_sampled_shifts=1000, null_resolution_warning=False,
            null_skipped=False, min_achievable_p=1/1001, emp_p_net=1/1001, emp_p_sharpe=1/1001)
for key, value in (("null_resolution_warning", True), ("null_resolution_warning", None),
                   ("n_unique_sampled_shifts", None), ("n_unique_sampled_shifts", 999),
                   ("n_shifts", 999), ("null_skipped", True), ("emp_p_net", 0.0),
                   ("emp_p_net", 0.0012), ("min_achievable_p", None)):
    record("null_" + key + "_" + str(value), 1.0, null_p({"null_stats": null | {key: value}}))
surface = Surface({"x": [1, 2], "y": [1, 2]})
scores = {point: 2.0 for point in itertools.product(range(2), repeat=2)}
for point in scores:
    record("plateau_corner_" + str(point), False, surface.plateau(point, scores)["pass"])

p_values = {"a": .001, "b": .002, "c": .01, "d": .04}
full, effective = 18, 2
running_full = running_eff = 0.
reference = {}
for rank, (cid, p) in enumerate(sorted(p_values.items(), key=lambda item: item[1])):
    floor = max(effective, len(p_values))
    running_full = max(running_full, min(1, (full-rank)*p))
    running_eff = max(running_eff, min(1, (floor-rank)*p))
    reference[cid] = (min(1, full*p), running_full, min(1, floor*p), running_eff)
record("independent_holm_bonferroni", reference, adjustments(p_values, full, effective))

returns = [.001 + .01 * math.sin(i) for i in range(500)]
for market, ann in (("coin", 365), ("us_etf", 252)):
    sr = fmean(returns) / stdev(returns)
    standardized = [(x - fmean(returns)) / stdev(returns) for x in returns]
    skew = fmean(x**3 for x in standardized)
    kurt = fmean(x**4 for x in standardized)
    for n in (1, 18, 1000000):
        norm = NormalDist()
        gamma = .5772156649015329
        hurdle = 0 if n == 1 else ((1-gamma) * norm.inv_cdf(1-1/n)
            + gamma * norm.inv_cdf(1-1/(n*math.e))) / math.sqrt(len(returns)-1)
        want = norm.cdf((sr-hurdle)*math.sqrt((len(returns)-1)/(1-skew*sr+(kurt-1)*sr**2/4)))
        row = dict(market=market, daily_returns=returns, metrics=dict(sharpe=sr*math.sqrt(ann),
                    n_obs=len(returns), skew=skew, ex_kurt=kurt-3))
        actual = dsr(row, n)
        record(f"dsr_{market}_{n}", True, abs(want-actual) < 1e-7)
        results[f"dsr_{market}_{n}"].update(reference=want, implementation=actual)
sample = ReturnSample(capacity=8)
for cid, calendar, tape in (("a", "x", returns), ("b", "x", [r*2 for r in returns]),
                            ("c", "x", [-r for r in returns]), ("d", "y", returns)):
    sample.add(cid, dict(market="coin", start="2020-01-01", end="2021-12-31",
                         daily_returns=tape, return_calendar_id=calendar))
effective_result = sample.estimate(10)
record("effective_clusters", [["a", "b"], ["c"], ["d"]], effective_result["sample_clusters"])
record("effective_count", 9, effective_result["effective_trials"])
spec = dict(spot_usd_hour="0.30", budget_usd="0.15", overhead_reserve_usd="0.10",
            timeout_seconds=1800, attempts=2)
seconds, modeled = limits(spec)
ref_seconds = min(1800, (Fraction("0.05") * 3600 // Fraction("0.30")) - 2*60 - 120)
record("budget_runtime", ref_seconds, seconds)
record("budget_ceiling", True, Fraction(modeled) == Fraction("0.15"))
record("cost_estimate_first_type", [0.248, 1.854], estimate(3200, 4)[0]["compute_usd"])

def supervisor_case(label, clock, keys, expected_calls, *, attempt_count=2, active=()):
    ec2, store = Mock(), Mock()
    ec2.run_instances.return_value = {"Instances": [{"InstanceId": "i-12345678"}]}
    ec2.describe_instances.return_value = {"Reservations": [{"Instances": [
        {"State": {"Name": "terminated"}}]}]}
    store.keys.side_effect = keys
    with patch.object(launch, "request", return_value={}), patch.object(launch, "tagged", return_value=active):
        try:
            launch.supervise(ec2, store, {"attempts": attempt_count, "run_id": "ba5-syn"},
                             b"", 1000, set(), clock=clock, sleep=Mock())
        except RuntimeError as exc:
            assert str(exc) == "previous instance still active"
    record(label, expected_calls, ec2.run_instances.call_count)

supervisor_case("deadline_119_seconds_left", lambda: 881, [], 0)
supervisor_case("restart_complete_marker", lambda: 800, [[], ["results/done.json"]], 1)
supervisor_case("restart_visible_active", lambda: 800, [[], []], 1, active=[{"id": "synthetic"}])
supervisor_case("restart_deadline_during_discovery", iter([800, 800, 850, 1001]).__next__,
                [[], []], 1)

policies = json.loads(Path(__file__).with_name("ba5_iam_policy.json").read_text())
statements = {item["Sid"]: item["Condition"]
              for item in policies["launcher_identity_policy"]["Statement"]
              if "Sid" in item and "Condition" in item}
record("iam_spot", "spot", statements["ApprovedInstanceType"]["StringEquals"]["ec2:InstanceMarketType"])
record("iam_encryption", "true", statements["RunOwnedLaunchVolumes"]["Bool"]["ec2:Encrypted"])
record("iam_volume_max", "256", statements["RunOwnedLaunchVolumes"]["NumericLessThanEquals"]["ec2:VolumeSize"])
record("iam_trust_source", "ACCOUNT", policies["worker_trust_policy"]["Statement"][0]
       ["Condition"]["StringEquals"]["aws:SourceAccount"])

if __name__ == "__main__":
    print(json.dumps(results, indent=2, sort_keys=True))
