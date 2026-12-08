"""RM2 TRAIN-only diagnostic replay of existing Z1 candidates."""
from dataclasses import asdict
from hashlib import sha256
import json

import numpy as np
import pandas as pd

from k3_pilot import FEES, Evaluator, data_for, references, tree_factory
from rm1b_rescore import _read_rel
from rm2_funnel import TrialFamily, replicated_confirmation, resolution, screen
from rm2_null import bootstrap_mean_null
from z1_run import EXCLUDED_YEAR

PINS = {
    "coin": "039a434d5951badbcc6fed282db863999e1185c30455fcbc1970dfad460b808d",
    "us": "13b1de5f15ec7f802ea463b3edb72465d3f685a094c672e174f599976937a83d",
}


def evidence(tape, market):
    dates = tuple(d.strftime("%Y-%m-%d") for d in tape.index)
    return dict(market=market, start=dates[0], end=dates[-1],
                return_calendar_id=sha256(",".join(dates).encode()).hexdigest(),
                daily_returns=np.expm1(tape).tolist())


def slices(tapes, roster, market, paths, part):
    rows, nulls = {}, {}
    for i, cid in enumerate(roster):
        tape = tapes[cid][part]
        rows[cid] = evidence(tape, market)
        nulls[cid] = tuple(bootstrap_mean_null(rows[cid]["daily_returns"], paths=paths, seed=20261208 + i,
                                              method=method)
                           for method in ("stationary", "fixed"))
    return nulls, rows


def run(market):
    raw = _read_rel(f"z1_{market}_20261208.json")
    if sha256(raw).hexdigest() != PINS[market]:
        raise ValueError("unrecognized Z1 TRAIN receipt")
    prior = json.loads(raw)
    candidates = sorted((r for r in prior["cells"] if r["scenario"] == "base"
                         and r["excess_vs_benchmark"] is not None),
                        key=lambda r: (-r["excess_vs_benchmark"], r["v21"]))[:3]
    plateau_ids = {r["v21"] for r in prior["plateaus"]}
    highest_plateau = max(prior["plateaus"], key=lambda r: r["excess_vs_benchmark"], default=None)
    if highest_plateau and highest_plateau["v21"] not in {r["v21"] for r in candidates}:
        candidates.append(highest_plateau)
    total = prior["cells_counted_in_denominator"]
    panels, _, _ = data_for(market)
    benches, labels, primary = references(market)
    start = 253 if market == "us" else 0
    evaluator = Evaluator(market, panels, benches, labels, primary, tree_factory(market),
                          FEES[market], start=start)
    tapes, effects, plateaus, details = {}, {}, {}, {}
    for row in candidates:
        cid = row["v21"]
        nav, _, result = evaluator.run(row["cell"])
        repeat = evaluator.score(nav, result, exclude_year=EXCLUDED_YEAR[market])
        if not np.isclose(repeat["excess_vs_benchmark"], row["excess_vs_benchmark"],
                          atol=1e-12, rtol=0):
            raise ArithmeticError("Z1 score replay mismatch")
        paired = pd.concat([nav.rename("strategy"), benches[primary].rename("benchmark")],
                           axis=1).dropna()
        excess = np.log(paired).diff().iloc[1:].strategy - np.log(paired).diff().iloc[1:].benchmark
        tapes[cid] = (excess.iloc[:len(excess) // 2], excess.iloc[len(excess) // 2:])
        effects[cid] = row["excess_vs_benchmark"]
        plateaus[cid] = 0.75 if cid in plateau_ids else 0.
        details[cid] = dict(cell=row["cell"], effect=effects[cid], plateau=cid in plateau_ids)
    screened = screen(effects, plateaus, limit=3, minimum=1e-12)
    roster = tuple(tapes)
    # Also measure nulls for screen rejects to exercise the real-data path.
    family = TrialFamily(roster, total, True)
    paths = resolution(total, total)["full_paths"]
    primary_slice = slices(tapes, roster, market, paths, 0)
    replication = slices(tapes, roster, market, paths, 1)
    results = replicated_confirmation(family, primary_slice[1], primary_slice, replication)
    confirmation = None
    if screened:
        confirmation = replicated_confirmation(
            TrialFamily(screened, total, True), primary_slice[1],
            *[tuple({cid: group[cid] for cid in screened} for group in evidence_pair)
              for evidence_pair in (primary_slice, replication)])
    return dict(status="TRAIN_ONLY_NOT_G", market=market, g_passes=0, candidates=details,
                screened_confirmation=confirmation,
                screened=screened, new_cells=0, benchmark=primary,
                decisions={cid: ("SCREEN_REJECT" if cid not in screened else
                                 "DRY_RUN_PASS" if confirmation["passed"][cid] else "STAT_REJECT")
                           for cid in roster},
                nulls=[{cid: [asdict(result) for result in pair] for cid, pair in group[0].items()}
                       for group in (primary_slice, replication)], **results)


if __name__ == "__main__":
    import os
    from research_paths import require_trading_data_dir

    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    for market in ("coin", "us"):
        print(json.dumps(run(market), allow_nan=False), flush=True)
