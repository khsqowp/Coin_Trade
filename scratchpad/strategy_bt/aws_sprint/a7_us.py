"""A7 US ETF frozen TRAIN diagnostics."""

import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

import numpy as np

from f_stage1 import data_path, digest, write_output
from lane_n import INPUTS, TREASURY, read_train
from lane_q import evaluate
from newi35 import CUTOFF, KEY, SYMBOLS, aligned_prices, read_panel, read_regular

PREREG = "PREREG_A7_20261206.md"
PREREG_SHA = "8b9eac7621a06e403e0a5dcc9862cf75c6b257ea834c343fe1816763635ae2bf"
KEYS = (KEY, TREASURY)
YIELDS = ("3_mo", "2_yr", "5_yr", "10_yr")
NINE = [SYMBOLS.index(ticker) for ticker in ("EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "QQQ", "SPY", "TLT")]
CURVE_GRID = ((21, 42, 63, 126), (0.25, 0.5, 0.75, 1.0, 1.25, 1.5))
VOL_GRID = ((10, 20, 40, 60), (21, 42, 63, 126, 189, 252))
RESERVED = 48


def pinned_snapshot(root, key):
    size, checksum, _ = INPUTS[key]
    content = read_regular(data_path(root / key), size)
    if len(content) != size or sha256(content).hexdigest() != checksum:
        raise ValueError(f"pinned input size or SHA-256 mismatch: {key}")
    return content


def verify_inputs(root):
    content = read_regular(data_path(root / "MANIFEST.csv"), 8192)
    reader = csv.reader(StringIO(content.decode("utf-8")), strict=True)
    if next(reader, None) != ["key", "size_bytes", "sha256"]:
        raise ValueError("unexpected manifest header")
    expected = {(f"raw/{key}", str(INPUTS[key][0]), INPUTS[key][1]) for key in KEYS}
    entries = [tuple(row) for row in reader]
    if len(entries) != len(expected) or set(entries) != expected:
        raise ValueError("manifest must contain the exact pinned entries")
    return {key: pinned_snapshot(root, key) for key in KEYS}, sha256(content).hexdigest()


def available_yields(frame, dates):
    if frame["date"].duplicated().any():
        raise ValueError("duplicate Treasury dates")
    values = frame.set_index("date")[list(YIELDS)].astype(float)
    if (values.notna() & ~np.isfinite(values)).any().any():
        raise ValueError("non-finite Treasury yield")
    aligned = values.reindex(dates)
    missing = aligned.isna().any(axis=1)
    return aligned.mask(missing).ffill(limit=3).shift(1), int(missing.sum())


def signal_days(length):
    return np.arange(252, length - 2, 10)


def curve_targets(yields, days, lookback, threshold):
    y3m, y2, y5, y10 = (yields[column] for column in YIELDS)
    components = yields.assign(
        slope_2y=y10 - y2,
        slope_3m=y10 - y3m,
        curvature=2 * y5 - y2 - y10,
        policy=-y2.diff(lookback),
    )[["slope_2y", "slope_3m", "curvature", "policy"]]
    window = components.rolling(126, min_periods=126)
    std = window.std(ddof=1).iloc[days].to_numpy()
    centered = (components - window.mean()).iloc[days].to_numpy()
    if not np.isfinite(centered).all() or not np.isfinite(std).all() or (std <= 0).any():
        raise ValueError("incomplete or degenerate Treasury signal window")
    score = (centered / std).mean(axis=1)
    if not np.isfinite(score).all():
        raise ValueError("invalid Treasury score")
    targets = np.zeros((len(days), len(SYMBOLS)))
    expansion = score >= threshold
    defense = score <= -threshold
    for mask, pair in [(expansion, ("SPY", "QQQ")), (defense, ("IEF", "GLD")),
                       (~(expansion | defense), ("TLT", "IEF"))]:
        targets[np.ix_(mask, [SYMBOLS.index(ticker) for ticker in pair])] = 0.5
    return targets


def vol_targets(closes, days, window, lookback):
    log_prices = np.log(closes.iloc[:, NINE])
    variance = log_prices.diff().rolling(window, min_periods=window).var(ddof=1).iloc[days].to_numpy()
    trend = log_prices.diff(lookback).iloc[days].to_numpy()
    if not np.isfinite(variance).all() or (variance <= 0).any() or not np.isfinite(trend).all():
        raise ValueError("incomplete or degenerate ETF signal window")
    weights = np.where(trend > 0, 1.5, 0.5) / variance
    targets = np.zeros((len(days), len(SYMBOLS)))
    targets[:, NINE] = weights / weights.sum(axis=1, keepdims=True)
    return targets


def run(opens, closes, treasury):
    days = signal_days(len(closes))
    if not len(days):
        raise ValueError("not enough sessions for the A7 warmup")
    yields, gaps = available_yields(treasury, closes.index)
    families = {}
    specs = (
        ("NEWG-US-01", CURVE_GRID, ("policy_lookback", "threshold"),
         lambda lookback, threshold: curve_targets(yields, days, lookback, threshold)),
        ("NEWG-US-07", VOL_GRID, ("variance_window", "trend_lookback"),
         lambda window, lookback: vol_targets(closes, days, window, lookback)),
    )
    for family, grid, names, targets in specs:
        cells, winner, nav = evaluate(opens, closes, grid, names, days, targets, (2008, 2018))
        families[family] = dict(settings=len(cells), cells=cells, winner=winner, winner_base_daily_nav=nav)
    quality = dict(sessions=len(closes), joint_treasury_gap_sessions=gaps,
                   unavailable_treasury_sessions_after_lag=int(yields.isna().any(axis=1).sum()))
    return families, quality


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        root, out = data_path(args.data_root), data_path(args.out)
        expected = data_path(Path("aws_sprint/a7/raw"))
        if (root != expected or not root.is_dir() or not out.parent.is_dir()
                or out.suffix != ".json" or out.exists() or out.is_relative_to(root)):
            raise ValueError("require A7 raw root and a new JSON output outside raw")
        source = Path(__file__).resolve()
        if digest(source.with_name(PREREG)) != PREREG_SHA:
            raise ValueError("frozen preregistration SHA-256 mismatch")
        snapshots, manifest_sha = verify_inputs(root)
        opens, closes = aligned_prices(read_panel(snapshots[KEY]))
        treasury = read_train(snapshots[TREASURY], TREASURY, list(YIELDS))
        families, quality = run(opens, closes, treasury)
        code = (source.name, "lane_q.py", "lane_n.py", "newi35.py", "f_stage1.py")
        report = dict(
            lane="A7", scope="TRAIN_ONLY_NOT_G", prereg_sha256=PREREG_SHA,
            manifest_sha256=manifest_sha, train_cutoff=CUTOFF.date().isoformat(),
            partial_final_year=True, denominator_reserved=RESERVED, families=families,
            data_quality=quality, code_sha256={name: digest(source.with_name(name)) for name in code},
            input_manifest={f"raw/{key}": dict(size_bytes=INPUTS[key][0], sha256=INPUTS[key][1]) for key in KEYS},
        )
        write_output(out, json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (OSError, RuntimeError, ValueError, KeyError, csv.Error) as exc:
        parser.exit(2, f"A7: {exc}\n")


if __name__ == "__main__":
    main()
