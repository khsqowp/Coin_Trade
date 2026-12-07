"""RM1B re-score: existing TRAIN candidates vs all RM1 benchmarks, per fixed regime.

Replays saved artifacts only (pinned by rm1_rescore.PINS) plus the rm1b_* NAV files, whose
sha256 is pinned in rm1b_nav_manifest_20261207.json. No simulator runs for candidates.
"""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent / "orderblock_loop")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rm1_rescore as R
from rm1_benchmark import WINDOWS, BenchmarkSuite, _btc_paths
from rm1_regime import label_regimes, summarize_regimes
from research_paths import create_exclusive_data_file, require_trading_data_dir, require_within_trading_data
from rm1b_nav import MANIFEST, OUTPUTS, _naive_daily

OUTPUT = "rm1b_rescore_20261207.json"
GROUPS = ("all", "bull", "bear", "sideways")
BTC_NAMES = ("BTC", "BTC_CASH_50_50")


def _read_rel(rel: str) -> bytes:
    path = require_within_trading_data(Path(rel))
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        return stream.read()


def load_rm1b(key: str, manifest: dict) -> pd.Series:
    entry = manifest["series"][key]
    raw = _read_rel(entry["file"])
    if sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError(f"rm1b NAV hash mismatch: {key}")
    frame = pd.read_csv(BytesIO(raw))
    nav = pd.Series(frame["nav"].to_numpy(dtype=float),
                    index=_naive_daily(pd.to_datetime(frame["date"], format="%Y-%m-%d")))
    market = "us" if key.startswith("us") else "coin"
    return nav.loc[WINDOWS[market][0]:]


def paired_log_excess(suite: BenchmarkSuite, name: str, strategy: pd.Series) -> pd.Series:
    """Daily log(strategy) - log(benchmark) on the same sessions BenchmarkSuite scores."""
    bench = suite.gross_btc if name in BTC_NAMES else suite.saved[name]
    start = max(strategy.index[0], bench.index[0], pd.Timestamp(WINDOWS[suite.market][0]))
    end = min(strategy.index[-1], bench.index[-1])
    s, b = strategy.loc[start:end], bench.loc[start:end]
    if name in BTC_NAMES:
        b = _btc_paths(b)[name]
    pair = pd.DataFrame({"s": s, "b": b}).pct_change().iloc[1:]
    return np.log1p(pair["s"]) - np.log1p(pair["b"])


def year_flips(diff: pd.Series) -> list[int]:
    """Calendar years whose removal flips the sign of the full-period log excess."""
    total = float(diff.sum())
    if total == 0:
        return []
    by_year = diff.groupby(diff.index.year).sum()
    return [int(y) for y, part in by_year.items() if np.sign(total - part) != np.sign(total)]


def score_market(suite: BenchmarkSuite, candidates: dict[str, pd.Series], labels: pd.Series) -> dict:
    out = {}
    for cand, nav in candidates.items():
        cand_out = {}
        for bench, res in suite.score(nav, labels).items():
            if res["status"] != "SCORED":
                cand_out[bench] = res
                continue
            g = res["groups"]
            beats = {k: bool(g[k]["relative_return"] > 0) for k in GROUPS[1:] if g[k]["days"] > 0}
            cand_out[bench] = {
                "status": "SCORED", "anchor": res["anchor"], "end": res["end"],
                "groups": {k: {f: g[k][f] for f in ("days", "relative_return", "excess_cagr",
                                                    "excess_sharpe", "mdd_difference")}
                           for k in GROUPS},
                "beats_by_regime": beats,
                "overall_beats": bool(g["all"]["relative_return"] > 0),
                "single_regime_driver": bool(len(beats) == 3 and sum(beats.values()) == 1),
                "sign_flip_years": year_flips(paired_log_excess(suite, bench, nav)),
            }
        out[cand] = cand_out
    return out


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    manifest = json.loads(_read_rel(MANIFEST))
    artifacts = {name: json.loads(R.read_pinned(name)) for name in R.PINS if name.endswith(".json")}

    btc = R.load_nav("hx_nav/coin_btc_spot.csv", "coin")
    coin_suite = BenchmarkSuite("coin", {"ALT_EW": load_rm1b("coin_alt_ew", manifest)}, gross_btc=btc)
    coin_cands = {"CR3 funding-2d": R.cr3_funding_nav(artifacts["CR3_results_20261206.json"]),
                  "IR1 funding-2d": R.load_nav("ir1_funding_nav_20261206.csv", "coin")}

    spy = R.load_nav("hx_nav/us_spy.csv", "us")
    us_suite = BenchmarkSuite("us", {"SPY": spy, "SPY_IEF_60_40": load_rm1b("us_60_40", manifest),
                                     "ETF_EW": load_rm1b("us_etf_ew", manifest)})
    us_cands = {name: R.load_nav(f"hx_nav/us_{slug}.csv", "us") for name, slug in R.US_CANDIDATES.items()}
    combo = "hx_nav/us_n1_c4_h8_plus_m2_ew.csv"
    for label, column in (("N1C-05 base", "nav_base"), ("N1C-05 2x-cost", "nav_cost_2x"),
                          ("N1C-05 +1bar delay", "nav_delay_1bar")):
        us_cands[label] = R.load_nav(combo, "us", column)

    coin_labels = label_regimes(btc, "coin")
    us_labels = label_regimes(spy, "us")
    result = {
        "status": "TRAIN_ONLY_NOT_G", "cells_counted_in_denominator": 0,
        "regimes": {"coin": summarize_regimes(coin_labels), "us": summarize_regimes(us_labels)},
        "coin": score_market(coin_suite, coin_cands, coin_labels),
        "us": score_market(us_suite, us_cands, us_labels),
        "kr": {"status": "DATA_INSUFFICIENT"},
        "rm1b_manifest_sha256": sha256(_read_rel(MANIFEST)).hexdigest(),
    }
    raw = (json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2, default=float) + "\n").encode()
    with os.fdopen(create_exclusive_data_file(Path(OUTPUT)), "wb") as stream:
        stream.write(raw)
    print(OUTPUT)


if __name__ == "__main__":
    main()
