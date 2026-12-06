"""K2 fixed I37-05 D1 TRAIN replay and fail-closed holdout gate."""
import argparse
import hashlib
import json
import os
import stat
import sys

import numpy as np
import pandas as pd

import coin_roster_runner as v1
import h_d1_panel as d1
from research_paths import require_within_trading_data

SLEEVE = "I37-05"
HOLDOUT_TOKEN = "COIN_HOLDOUT_V3_OK"
PINS = {
    "d1_panel_20261206.json": "40b8b389970bfc312adad6216bb3a35d95521b11aea04851db04bbd116e98032",
    "d1_daily_panels_20261206.npz": "1102ba713479fe78f8a9d6d11d95cac534d34c95c872ab9a118dc3d2041bbfc8",
    "external/crypto/binance_delisted/MANIFEST.csv": "11cf502e85e61381e5f576870f921ea4ba65df711692a389e44615f4626e0d2d",
    "aws_sprint/s/raw/MANIFEST.csv": "8094b7b3061f51c919a7c171078b3f163258cdc0748a8f098c95a8c2852b8a8f",
    "cache/hx_coin/daily_panels_v1.meta.json": "64778bcf9f35bac1ccf1d5b3a7d0d4f7a2121f14e219ed0b50d6440650fd44b9",
}
PANEL_FIELDS = ("opens", "closes", "highs", "lows", "volume", "qvol_eff", "settlements", "funding")


def checked_file(root, rel):
    path = require_within_trading_data(root / rel)
    if not path.is_file():
        raise ValueError(f"Missing regular input: {rel}")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != PINS[rel]:
        raise ValueError(f"SHA-256 mismatch: {rel}")
    return path


def restore_panel(source, market, baseline_meta, cohorts):
    def read(field):
        return source[f"{market}_{field}"]

    symbols = tuple(read("symbols").tolist())
    base_symbols = d1.H.UM_SYMBOLS if market == "um" else d1.H.SPOT_SYMBOLS
    injected = tuple(sorted(cohorts))
    expected_count = 34 if market == "um" else 64
    if symbols != base_symbols + injected or len(set(symbols)) != expected_count:
        raise ValueError(f"Unexpected D1 cohort: {market}")
    index = read("index_ms")
    if index[-1] != d1.STOP or not np.all(np.diff(index) == d1.DAY):
        raise ValueError("Unexpected D1 TRAIN boundary")
    panel = d1.H.CryptoPanel(
        universe=market, symbols=symbols, index_ms=index,
        dates=pd.to_datetime(index, unit="ms", utc=True),
        btc_2022=baseline_meta["btc_2022"], btc_2018=baseline_meta["btc_2018"],
        **{field: read(field) for field in PANEL_FIELDS},
    )
    ends = tuple(None if i == -1 else int(i) for i in read("delist_day"))
    return d1.H10.DynamicPanel(panel, read("tradable"), read("mark_opens"), read("mark_closes"),
                               ends, injected, cohorts)


def load_train_inputs():
    root = v1.trading_data_root()
    verified = {rel: checked_file(root, rel) for rel in PINS}
    reference = json.loads(verified["d1_panel_20261206.json"].read_text())
    meta = json.loads(verified["cache/hx_coin/daily_panels_v1.meta.json"].read_text())
    cohorts, count = d1.manifest_paths(verified["external/crypto/binance_delisted/MANIFEST.csv"].parent)
    if count != reference["verified_archives"]:
        raise ValueError("Unexpected D1 archive count")
    with np.load(verified["d1_daily_panels_20261206.npz"], allow_pickle=False) as source:
        return {
            market: restore_panel(source, market, meta["panels"][market], reference["cohorts"][market])
            for market in cohorts
        }, reference


def evaluate_sleeve(dynamic, forced):
    panel, h10 = dynamic.panel, d1.H10
    spec = v1.ROSTER_SPEC[SLEEVE]
    signals = h10.signals_newi37_dynamic(
        panel.signal_frame(), spec["breakout_days"], spec["exit_days"],
    )
    symbols = signals[-1]
    scores, navs = {}, {}
    for name, (fee, lag) in d1.H.SCENARIOS.items():
        path, events = d1.paired.simulate(dynamic, signals, forced, fee, lag)
        score = h10.lane_p.score(path, panel.dates, symbols, panel.btc_2022)
        nav = d1.H.nav_series(path, panel.dates)
        if nav is None or not np.isfinite(nav).all() or (nav <= 0).any():
            raise ValueError(f"Invalid TRAIN NAV: {SLEEVE}/{name}")
        score["sharpe"] = d1.H.daily_sharpe(nav)
        scores[name], navs[name] = score, nav
        if name == "base":
            scores["base_delist_liquidations"] = events
            scores["base_injected_breakdown"] = h10._injected_trade_breakdown(
                path, symbols, set(dynamic.injected))
    return scores, navs


def assert_d1_match(actual, expected, key="D1"):
    """Absolute tolerance for floats, exact structure and discrete fields."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        if actual.keys() == expected.keys():
            for field in expected:
                assert_d1_match(actual[field], expected[field], f"{key}.{field}")
            return
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(actual) == len(expected):
            for i, (left, right) in enumerate(zip(actual, expected)):
                assert_d1_match(left, right, f"{key}[{i}]")
            return
    elif type(expected) is float and isinstance(actual, (float, int, np.number)):
        if abs(actual - expected) <= 1e-10:
            return
    elif type(actual) is type(expected) and actual == expected:
        return
    raise ValueError(f"D1 regression mismatch: {key}")


def run_train():
    v1.trading_data_root()
    v1.check_frozen_dependencies()
    panels, reference = load_train_inputs()
    dynamic = panels["um"]
    scores, navs = evaluate_sleeve(dynamic, d1.paired.hedge_exits(dynamic))
    expected = reference["results"][SLEEVE]["augmented"]
    assert_d1_match(scores, {key: expected[key] for key in scores}, SLEEVE)
    spot = panels["spot"].panel
    btc = pd.Series(spot.closes[:, spot.symbols.index("BTCUSDT")], index=spot.dates)
    return {
        "status": "TRAIN_ONLY_NOT_G", "holdout_draft_cells": 1, "grid_cells": 0,
        "cells_counted_in_denominator": 0,
        "verified_archives": reference["verified_archives"], "input_sha256": PINS,
        "sleeve_scores": {SLEEVE: scores},
        "annual_diagnostics": {SLEEVE: v1.annual_and_2021_diagnostics(navs["base"], btc)},
    }


def require_holdout_approval():
    root = v1.trading_data_root()
    path = require_within_trading_data(root / "approvals" / HOLDOUT_TOKEN)
    try:
        # Anchor the leaf lookup to a directory descriptor and refuse symlinks
        # even if either approval component changes after path validation.
        directory = os.open(path.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open(
                HOLDOUT_TOKEN, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=directory,
            )
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("holdout blocked: approval token must be a regular file with one directory entry")
                if not 0 < info.st_size <= 65536:
                    raise ValueError("holdout blocked: invalid approval token size")
                raw = stream.read(65537)
                if len(raw) != info.st_size or not raw.strip():
                    raise ValueError("holdout blocked: invalid approval token content")
        finally:
            os.close(directory)
    except FileNotFoundError as exc:
        raise ValueError("holdout blocked: approval token missing") from exc


def run_holdout():
    require_holdout_approval()
    raise ValueError("holdout blocked: K2 is unfrozen and the PIT holdout loader is pending")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("train", "holdout"), required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == "holdout":
            run_holdout()
        print(json.dumps(run_train(), indent=2, allow_nan=False))
    except (ValueError, RuntimeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
