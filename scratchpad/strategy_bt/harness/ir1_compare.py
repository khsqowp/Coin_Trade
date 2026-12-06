"""Post-run comparison with the published CR2 and CR3 TRAIN results."""
import csv
import hashlib
import json
import os

import numpy as np

from ir1_data import DAYS, FIELDS, data_path, require_trading_data_dir, write_new
from ir1_model import features, residualize
from ir1_run import run_one, summarize


def load_json(name):
    path = data_path(name)
    blob = path.read_bytes()
    return json.loads(blob), hashlib.sha256(blob).hexdigest()


def compare_nav(daily, ref):
    if len(daily) != len(DAYS) or len(ref) != len(DAYS) + 1:
        raise ValueError("unexpected NAV length")
    ref = np.r_[ref[:-2], (1 + ref[-2]) * (1 + ref[-1]) - 1]
    ir = np.array([float(row["return"]) for row in daily])
    ir_nav, ref_nav = (np.cumprod(1 + series) for series in (ir, ref))
    np.testing.assert_allclose(ir_nav, [float(row["nav"]) for row in daily], atol=1e-12, rtol=1e-12)
    diff = ir - ref
    correlations = {str(k): float(np.corrcoef(
        ir[max(0, k):len(ir) + min(0, k)], ref[max(0, -k):len(ir) - max(0, k)])[0, 1])
        for k in (-1, 0, 1)}
    top = np.argsort(np.abs(diff))[-5:][::-1]
    first = np.flatnonzero(np.abs(diff) > .0001)
    return {"ref_net": float(ref_nav[-1] - 1), "daily_correlations_by_ir1_lag": correlations,
            "daily_mae_bp": float(1e4 * np.abs(diff).mean()),
            "max_nav_difference": float(np.abs(ir_nav - ref_nav).max()),
            "max_nav_difference_day": daily[np.argmax(np.abs(ir_nav - ref_nav))]["date"],
            "days_over_one_bp": int(len(first)),
            "first_over_one_bp": daily[first[0]]["date"] if first.size else None,
            "largest_daily_differences": [
                dict(date=daily[i]["date"], ir1=float(ir[i]), reference=float(ref[i]))
                for i in top]}


def counterfactuals(panel, names, signal, halves):
    btc = names.index("BTCUSDT")
    options = {"log_returns": {"log_returns": True},
               "liquidity21_median": {"liquidity": 21, "median_volume": True}}
    if signal == "drawdown":
        options["close_peak_log_returns"] = {"peak": "close", "log_returns": True}
        options["close_peak_median21"] = {"peak": "close", "liquidity": 21, "median_volume": True}
        options["close_peak_median21_log"] = dict(options["close_peak_median21"], log_returns=True)
    results = {}
    for key, opts in options.items():
        raw, controls, beta, eligible = features(panel, btc, signal, **opts)
        results[key] = summarize(*run_one(panel, residualize(raw, controls, beta, eligible), beta, eligible))
    raw, controls, beta, eligible = features(panel, btc, signal)
    score = residualize(raw, controls, beta, eligible)
    results["exact_0000_execution"] = summarize(*run_one(panel, score, beta, eligible, strict_open=True))
    results["cr2_fixed_halves"] = {}
    for key, symbols in halves.items():
        mask = eligible & np.isin(names, symbols)
        results["cr2_fixed_halves"][key] = summarize(
            *run_one(panel, residualize(raw, controls, beta, mask), beta, mask))
    return results


def reference_attribution(row):
    legs = list(row["attribution"]["leg"].values())
    keys = ["direction", "carry", "fees", "net"]
    return {key: float(sum(leg[key] for leg in legs)) for key in keys}


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    prior, ir_sha = load_json("ir1_results_20261206.json")
    cr2, cr2_sha = load_json("CR2_results_btcfix_20261206.json")
    cr3, cr3_sha = load_json("CR3_results_20261206.json")
    k3, k3_sha = load_json("K3_train_20261206.json")
    axis = list(DAYS.strftime("%Y-%m-%d"))
    if cr2["dates"][0][:10] != axis[0] or cr2["dates"][1] != axis[-1]:
        raise ValueError("CR2 reference dates differ")
    if cr3["dates"] != [*axis, axis[-1]] or cr3["cr2_sha256"] != cr2_sha:
        raise ValueError("CR3 lineage or date mismatch")
    if any(k3["sources_sha256"][name] != sha for name, sha in
           (("CR2_results_btcfix_20261206.json", cr2_sha), ("CR3_results_20261206.json", cr3_sha))):
        raise ValueError("K3 lineage differs")
    with np.load(data_path("ir1_panel_full_20261206.npz"), allow_pickle=False) as f:
        if list(f["days"]) != axis or list(f["fields"]) != FIELDS:
            raise ValueError("panel axes differ")
        panel = dict(zip(FIELDS, np.moveaxis(f["values"], 1, 0)))
    output = dict(cells_counted_in_denominator=0, audited_cells=2,
                  hashes=dict(ir1=ir_sha, cr2=cr2_sha, cr3=cr3_sha, k3=k3_sha), cells={})
    for signal in ("funding", "drawdown"):
        row, = [r for r in cr2["rows"] if (r["factor"], r["days"], r["mode"]) == (signal, 2, "neutral")]
        ref = cr3["rows"][f"{signal}-2d"]
        with data_path(f"ir1_{signal}_nav_20261206.csv").open(newline="") as f:
            daily = list(csv.DictReader(f))
        if [x["date"] for x in daily] != axis:
            raise ValueError("IR1 dates differ")
        nav = compare_nav(daily, np.asarray(ref["daily_returns"]))
        if abs(nav["ref_net"] - row["base"]["net"]) > 1e-10:
            raise ValueError("reference return path does not match CR2")
        nav_file = data_path("hx_nav")
        output["cells"][signal] = dict(cr2=row, cr3_attribution=reference_attribution(ref),
              k3_max_absolute_errors=k3["rows"][f"{signal}-2d"]["max_absolute_errors"],
              nav=nav, matching_hx_nav=[p.name for p in nav_file.iterdir()
                  if any(x in p.name.lower() for x in ("cr2", "cr3", "k3", signal))],
              extra=counterfactuals(panel, prior["symbols"], signal, cr2["halves"]))
    write_new("ir1_comparison_20261206.json", lambda f: f.write(
        (json.dumps(output, indent=2, allow_nan=False) + "\n").encode()))


if __name__ == "__main__":
    main()
