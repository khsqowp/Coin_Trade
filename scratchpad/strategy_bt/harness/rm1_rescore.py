"""Replay pinned TRAIN result artifacts. No strategy or benchmark simulator runs."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from rm1_benchmark import BENCHMARKS, BenchmarkSuite, WINDOWS, validate_nav
from rm1_regime import label_regimes, summarize_regimes

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from research_paths import (
    create_exclusive_data_file, require_trading_data_dir, require_within_trading_data,
)

PINS = {
    "CR2_results_btcfix_20261206.json": "f2bb20ec69a0dba447b3cf327406d1e9983f90a1aa89df589b756234cd123c6e",
    "CR3_results_20261206.json": "b11b82abdc65d1880f7da2a840974d6edb8992087401a4bc409270388a0cae5e",
    "ir1_results_20261206.json": "f0d95a3b5bddc1d1fe9dc228475f931df59c1febc58d03a339fe9fb28b384ef4",
    "K5_train_20261207.json": "db9d3c7c88daa2249a8fea05e434662491f573815d51d838d140cb4942553f7b",
    "hx_us_h4_nulltest_20261206.json": "e0333f3ae586ef960659ff2d0476050db7fde5d4a3237303e6eef762e1d234fc",
    "n1_us_roster_v2_analysis_20261206.json": "857e2b77e2dfa5b0086b532e81eac2a16db33cf9eb17bc8b96f59e497520f037",
    "hx_nav/coin_btc_spot.csv": "7f3b1a48cf15a5baaf05dfa52a04f184a893dee006649160b83f0722cf37466f",
    "ir1_funding_nav_20261206.csv": "d8b865b6d8e21b4b531a98bd11c905c69708d0e83e1f670221439433d48786d8",
    "hx_nav/us_spy.csv": "ba847d17e07d47f15933263ba463657d63f252c0d5dcb542954ec394087d4040",
    "hx_nav/us_b25x_purecorr.csv": "47c1d4868e265fc58b43be616685962e9bf38a03247642f33964f02c141e6196",
    "hx_nav/us_h3_lowdur.csv": "2ea85e39c4e2325fd71ca37fe043d82065d006e2e393c8568b1e4c3ba7aae018",
    "hx_nav/us_b01x_volratio.csv": "c7724a54c6c98687efb4787df099237020a4bcd3839dedb2f962fc87d5989de5",
    "hx_nav/us_n1_c4_h8_plus_m2_ew.csv": "0c851b4d00dd11161a632592c796033dcbc9481d7bb35def228d01b3f0ed625a",
}
US_CANDIDATES = {
    "B25X-15": "b25x_purecorr",
    "LOWDUR-315": "h3_lowdur",
    "B01X-18": "b01x_volratio",
}
OUTPUT = "rm1_rescore_20261207.json"


def read_pinned(name):
    expected = PINS[name]
    path = require_within_trading_data(Path(name))
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        raw = stream.read()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"unrecognized TRAIN artifact: {name}")
    return raw


def validate_source_dates(dates, market):
    cutoff = "2023-11-06" if market == "coin" else WINDOWS[market][1]
    if dates.empty or dates.hasnans or dates.max() > pd.Timestamp(cutoff):
        raise ValueError("source exceeds TRAIN boundary or lacks dates")


def load_nav(name, market, column="nav"):
    raw = read_pinned(name)
    frame = pd.read_csv(BytesIO(raw), usecols=["date", column])
    dates = pd.DatetimeIndex(pd.to_datetime(frame["date"], format="%Y-%m-%d"))
    validate_source_dates(dates, market)
    nav = pd.Series(frame[column].to_numpy(dtype=float), index=dates)
    start, end = WINDOWS[market]
    nav = nav.loc[start:end]
    validate_nav(nav, market)
    return nav


def cr3_funding_nav(cr3):
    dates = pd.date_range(*WINDOWS["coin"], freq="D")
    axis = dates.strftime("%Y-%m-%d").tolist()
    values = np.asarray(cr3["rows"]["funding-2d"]["daily_returns"], dtype=float)
    if (cr3["dates"] != [*axis, axis[-1]] or values.shape != (len(dates) + 1,)
            or not np.isfinite(values).all() or (values <= -1).any() or values[0] != 0):
        raise ValueError("CR3 funding dates, anchor or terminal settlement mismatch")
    nav = np.cumprod(1 + values[:-1])
    nav[-1] *= 1 + values[-1]
    return pd.Series(nav, index=dates)


def coin_results(artifacts):
    cr2 = artifacts["CR2_results_btcfix_20261206.json"]
    cr3 = artifacts["CR3_results_20261206.json"]
    ir1 = artifacts["ir1_results_20261206.json"]
    k5 = artifacts["K5_train_20261207.json"]
    start, end = WINDOWS["coin"]
    if (cr3["cr2_sha256"] != PINS["CR2_results_btcfix_20261206.json"]
            or [cr2["dates"][0][:10], cr2["dates"][1]] != [start, end]
            or [ir1["date_start"], ir1["date_end"]] != [start, end]
            or k5["dates"] != [start, end]):
        raise ValueError("coin TRAIN lineage or boundary mismatch")
    funding = cr3_funding_nav(cr3)
    row, = [row for row in cr2["rows"] if (row["factor"], row["days"], row["mode"])
            == ("funding", 2, "neutral")]
    np.testing.assert_allclose(funding.iloc[-1] - 1, row["base"]["net"], rtol=1e-10)
    btc = load_nav("hx_nav/coin_btc_spot.csv", "coin")
    labels = label_regimes(btc, "coin")
    suite = BenchmarkSuite("coin", {}, gross_btc=btc)
    ir_nav = load_nav("ir1_funding_nav_20261206.csv", "coin")
    return {
        "regimes": summarize_regimes(labels),
        "candidates": {
            "CR3 funding-2d": suite.score(funding, labels),
            "IR1 funding-2d": suite.score(ir_nav, labels),
        },
        "prior_gates": cr3["rows"]["funding-2d"]["gates"],
        "aggregate_only": {"IR1 ALT_EW": ir1["baseline"]["alt_equal_weight"],
                           "K5 gates": {key: row["gates"] for key, row in k5["rows"].items()}},
    }


def us_results(artifacts):
    h4 = artifacts["hx_us_h4_nulltest_20261206.json"]
    n1 = artifacts["n1_us_roster_v2_analysis_20261206.json"]
    if h4["train_cutoff"] != WINDOWS["us"][1] or n1["train_cutoff"] != WINDOWS["us"][1]:
        raise ValueError("US TRAIN boundary mismatch")
    spy = load_nav("hx_nav/us_spy.csv", "us")
    labels = label_regimes(spy, "us")
    suite = BenchmarkSuite("us", {"SPY": spy})
    candidates = {name: suite.score(load_nav(f"hx_nav/us_{slug}.csv", "us"), labels)
                  for name, slug in US_CANDIDATES.items()}
    combo = "hx_nav/us_n1_c4_h8_plus_m2_ew.csv"
    candidates["N1C-05"] = {
        scenario: suite.score(load_nav(combo, "us", column), labels)
        for scenario, column in (("base", "nav_base"), ("cost2x", "nav_cost_2x"),
                                 ("delay1", "nav_delay_1bar"))
    }
    return {
        "regimes": summarize_regimes(labels), "candidates": candidates,
        "prior_evidence": {name: h4["candidates"][slug]["nulls"]
                           for name, slug in US_CANDIDATES.items()},
        "aggregate_only": {"N1 60/40": n1["benchmarks"]["BAL_60_40"]},
    }


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    artifacts = {name: json.loads(read_pinned(name)) for name in PINS if name.endswith(".json")}
    result = {
        "status": "TRAIN_ONLY_NOT_G",
        "cells_counted_in_denominator": 0,
        "candidate_paths_rescored": 6,
        "train_windows": WINDOWS,
        "input_sha256": PINS,
        "original_source_cell_counts": {name: item["cells_counted_in_denominator"]
                                        for name, item in artifacts.items()},
        "coin": coin_results(artifacts),
        "us": us_results(artifacts),
        "kr": {"regimes": {"status": "DATA_INSUFFICIENT"},
               "benchmarks": {name: {"status": "DATA_INSUFFICIENT"}
                              for name in BENCHMARKS["kr"]}},
    }
    raw = (json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()
    with os.fdopen(create_exclusive_data_file(Path(OUTPUT)), "wb") as stream:
        stream.write(raw)
    print(OUTPUT)


if __name__ == "__main__":
    main()
