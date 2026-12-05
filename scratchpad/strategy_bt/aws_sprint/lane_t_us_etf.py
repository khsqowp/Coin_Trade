"""Frozen PLAN_I Lane T US ETF TRAIN-only runner (NEWI-36, NEWI-09, NEWI-12)."""

from __future__ import annotations

import argparse
import csv
from hashlib import file_digest, sha256
from itertools import product
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

_HERE = Path(__file__).resolve().parent
_ORDERBLOCK_DIR = _HERE.parent / "orderblock_loop"
if _ORDERBLOCK_DIR.is_dir():
    sys.path.insert(0, str(_ORDERBLOCK_DIR))
from research_paths import require_trading_data_dir, require_within_trading_data


EXPECTED_DATA_DIR = Path("/home/noroot/CODE/Coin_Trade/trading_data")
KEY = "cache/orderblock/train_split/2018-10-26/us_design_etf.parquet"
PANEL_BYTES = 1_191_630
PANEL_SHA = "3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2"
PANEL_ROWS = 51_226
FROZEN_FILE = "PREREG_US_LANE_T_20261206.md"
FROZEN_SHA = "11be3796eec84329acd2d3761863e5270008e07800966b50d654437b931c8c92"

SYMBOLS = ("DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT")
SPY_IDX = SYMBOLS.index("SPY")
START = pd.Timestamp("2004-11-18")
CUTOFF = pd.Timestamp("2018-10-26")
BEAR_YEARS = (2008, 2018)
SCENARIOS = {"base": (0.001, 1), "cost_2x": (0.002, 1), "delay_1bar": (0.001, 2)}

NEWI36_BUCKETS = (
    ("SPY", "QQQ"),
    ("TLT",),
    ("GLD",),
    ("IEF", "LQD"),
)
NEWI36_BUCKET_IDX = tuple(tuple(SYMBOLS.index(s) for s in b) for b in NEWI36_BUCKETS)
NEWI36_AXES = ((63, 126, 252), (0.35, 0.40, 0.45, 0.50))
NEWI36_VOL_WINDOW = 63
NEWI36_REBAL_STEP = 10
NEWI36_WARMUP = 252

NEWI09_AXES = ((10, 20, 40, 60), (1.0, 2.0, 4.0, 8.0))
NEWI09_PCT_WINDOW = 252
NEWI09_REBAL_STEP = 10
NEWI09_WARMUP = 311

NEWI12_AXES = ((20, 30, 45, 60), (10, 15, 21, 30))
NEWI12_TOP_K = 3
NEWI12_WARMUP = 60


def data_path(path: Path) -> Path:
    if os.environ.get("TRADING_DATA_DIR") != str(EXPECTED_DATA_DIR):
        raise ValueError(f"TRADING_DATA_DIR must equal {EXPECTED_DATA_DIR}")
    if EXPECTED_DATA_DIR.is_symlink():
        require_trading_data_dir(str(EXPECTED_DATA_DIR))
        return require_within_trading_data(path)
    if not EXPECTED_DATA_DIR.is_dir() or EXPECTED_DATA_DIR.resolve(strict=True) != EXPECTED_DATA_DIR:
        raise ValueError("invalid regular trading_data root")
    target = path if path.is_absolute() else EXPECTED_DATA_DIR / path
    current = EXPECTED_DATA_DIR
    for part in target.relative_to(EXPECTED_DATA_DIR).parts:
        if part == "..":
            raise ValueError("parent traversal in data path")
        current = current / part
        if current.is_symlink():
            raise ValueError(f"symlink in data path: {current}")
    return target


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read_regular(path: Path, limit: int) -> bytes:
    opener = lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)
    with open(path, "rb", opener=opener) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError(f"unexpected file type or size: {path.name}")
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise ValueError(f"file exceeded size limit: {path.name}")
    return content


def write_output(path: Path, payload: str) -> None:
    if path.exists():
        raise ValueError(f"output already exists: {path}")
    fd, tmp_name = tempfile.mkstemp(prefix=".lane_t_", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_frozen_prereg() -> str:
    frozen = digest(Path(__file__).with_name(FROZEN_FILE))
    if frozen != FROZEN_SHA:
        raise ValueError("frozen preregistration SHA-256 mismatch")
    return frozen


def verify_inputs(root: Path) -> tuple[bytes, str]:
    manifest_bytes = read_regular(data_path(root / "MANIFEST.csv"), 4 * 1024 * 1024)
    reader = csv.DictReader(manifest_bytes.decode("utf-8").splitlines())
    if not {"key", "size_bytes", "sha256"}.issubset(reader.fieldnames or ()):
        raise ValueError("invalid MANIFEST.csv header")
    seen: set[str] = set()
    pinned = None
    for row in reader:
        key = row["key"]
        if not key or key in seen:
            raise ValueError("blank or duplicate manifest key")
        seen.add(key)
        if key == f"raw/{KEY}":
            pinned = (int(row["size_bytes"]), row["sha256"])
    if pinned != (PANEL_BYTES, PANEL_SHA):
        raise ValueError("MANIFEST.csv missing or mismatched pinned ETF object")
    snapshot = read_regular(data_path(root / KEY), PANEL_BYTES)
    if len(snapshot) != PANEL_BYTES or sha256(snapshot).hexdigest() != PANEL_SHA:
        raise ValueError("ETF object fails pinned size or SHA-256")
    return snapshot, sha256(manifest_bytes).hexdigest()


def read_train_panel(snapshot: bytes) -> pd.DataFrame:
    source = pq.ParquetFile(pa.BufferReader(snapshot))
    if (source.metadata.num_rows != PANEL_ROWS
            or source.schema_arrow.field("date").type != pa.timestamp("ns")):
        raise ValueError("unexpected ETF panel row count or timestamp type")
    cols = ["date", "ticker", "open", "close", "adj_close"]
    frame = pq.read_table(
        pa.BufferReader(snapshot), columns=cols,
        filters=[("date", "<=", CUTOFF)], partitioning=None,
    ).to_pandas()
    dates = frame["date"]
    if (len(frame) != PANEL_ROWS or dates.isna().any()
            or (dates > CUTOFF).any() or (dates != dates.dt.normalize()).any()):
        raise ValueError("ETF panel contains null, non-midnight or post-cutoff dates")
    return frame


def _audit_zero_vol_windows(adj_closes: pd.DataFrame) -> dict[str, int]:
    ret = adj_closes.pct_change(fill_method=None)
    counts: dict[str, int] = {}
    for w in (10, 20, 40, 60, 63):
        sd = ret.rolling(w, min_periods=w).std(ddof=1).iloc[w:]
        counts[str(w)] = int((~np.isfinite(sd) | (sd <= 0)).sum().sum())
    r_np = ret.to_numpy(dtype=float)
    bad_bucket = 0
    for t in range(NEWI36_WARMUP, len(adj_closes) - 2, NEWI36_REBAL_STEP):
        win = r_np[t - NEWI36_VOL_WINDOW + 1:t + 1]
        for idx in NEWI36_BUCKET_IDX:
            vols = np.std(win[:, idx], axis=0, ddof=1)
            if not np.isfinite(vols).all() or (vols <= 0).any():
                bad_bucket += 1
                continue
            inv = 1.0 / vols
            u = inv / inv.sum()
            sb = float(np.std(win[:, idx] @ u, ddof=1))
            if not np.isfinite(sb) or sb <= 0:
                bad_bucket += 1
    counts["newi36_buckets"] = bad_bucket
    return counts


def aligned_prices(frame: pd.DataFrame):
    prices = frame[["open", "close", "adj_close"]].to_numpy(dtype=float)
    nonfinite = int((~np.isfinite(prices)).sum())
    nonpos = int((np.isnan(prices) | (prices <= 0)).sum())
    dups = int(frame.duplicated(["date", "ticker"]).sum())
    if set(frame["ticker"]) != set(SYMBOLS) or dups or nonfinite or nonpos:
        raise ValueError("unexpected ticker, duplicate row or invalid ETF price")
    if xcals.__version__ != "4.13.4":
        raise ValueError("expected exchange_calendars 4.13.4")
    sessions = xcals.get_calendar("XNYS", start=START, end=CUTOFF).sessions_in_range(START, CUTOFF)
    active = frame[frame["date"] >= START]
    piv = active.pivot(index="date", columns="ticker", values=["open", "close", "adj_close"])
    if not piv.index.equals(sessions) or piv.isna().any().any():
        raise ValueError("incomplete or unexpected XNYS sessions in common ETF panel")
    raw_opens = piv["open"].loc[:, SYMBOLS]
    raw_closes = piv["close"].loc[:, SYMBOLS]
    adj_closes = piv["adj_close"].loc[:, SYMBOLS]
    adj_opens = raw_opens * (adj_closes / raw_closes)
    ao_arr = adj_opens.to_numpy(dtype=float)
    if not np.isfinite(ao_arr).all() or (ao_arr <= 0).any():
        raise ValueError("non-finite or non-positive adjusted open")
    zero_vol = _audit_zero_vol_windows(adj_closes)
    if any(v > 0 for v in zero_vol.values()):
        raise ValueError(f"non-positive or non-finite volatility window detected: {zero_vol}")
    qa = {
        "physical_rows": PANEL_ROWS,
        "filtered_rows": int(len(frame)),
        "common_sessions": int(len(sessions)),
        "symbols_count": len(SYMBOLS),
        "null_or_nonpositive_prices": nonpos,
        "nonfinite_prices": nonfinite,
        "duplicate_rows": dups,
        "zero_vol_windows": zero_vol,
    }
    return raw_opens, raw_closes, adj_opens, adj_closes, qa


def waterfill_cap(raw: np.ndarray, cap: float) -> np.ndarray:
    if raw.ndim != 1 or len(raw) == 0 or not np.isfinite(raw).all() or (raw <= 0).any():
        raise ValueError("invalid raw scores for water-filling")
    if cap * len(raw) < 1.0 - 1e-12:
        raise ValueError("infeasible bucket cap")
    n = len(raw)
    weights = np.zeros(n, dtype=float)
    free = np.ones(n, dtype=bool)
    remaining = 1.0
    for _ in range(n):
        denom = raw[free].sum()
        if not np.isfinite(denom) or denom <= 0:
            raise ValueError("invalid remaining water-filling denominator")
        proposal = remaining * raw[free] / denom
        over = proposal > cap + 1e-15
        if not over.any():
            weights[free] = proposal
            break
        free_indices = np.flatnonzero(free)
        capped = free_indices[over]
        weights[capped] = cap
        free[capped] = False
        remaining = 1.0 - weights[~free].sum()
    else:
        raise ValueError("water-filling did not converge")
    if ((weights < -1e-15).any() or (weights > cap + 1e-15).any()
            or abs(weights.sum() - 1.0) > 1e-12):
        raise ValueError("water-filling post-condition violation")
    return np.clip(weights, 0.0, cap)


def targets_newi36(
    adj_closes: pd.DataFrame, days: np.ndarray, trend_lookback: int, bucket_cap: float,
) -> np.ndarray:
    cl = adj_closes.to_numpy(dtype=float)
    ret = np.empty_like(cl)
    ret[0] = np.nan
    ret[1:] = cl[1:] / cl[:-1] - 1.0
    out = np.zeros((len(days), len(SYMBOLS)), dtype=float)
    for row_i, t in enumerate(days):
        win = ret[t - NEWI36_VOL_WINDOW + 1:t + 1]
        raw_scores = np.empty(len(NEWI36_BUCKET_IDX), dtype=float)
        intra_weights = []
        for b_i, idx in enumerate(NEWI36_BUCKET_IDX):
            vols = np.std(win[:, idx], axis=0, ddof=1)
            if not np.isfinite(vols).all() or (vols <= 0).any():
                raise ValueError("invalid NEWI-36 ETF volatility")
            inv = 1.0 / vols
            u = inv / inv.sum()
            intra_weights.append(u)
            sigma_b = float(np.std(win[:, idx] @ u, ddof=1))
            if not np.isfinite(sigma_b) or sigma_b <= 0:
                raise ValueError("invalid NEWI-36 bucket volatility")
            mom = cl[t, idx] / cl[t - trend_lookback, idx] - 1.0
            if not np.isfinite(mom).all():
                raise ValueError("non-finite NEWI-36 momentum")
            mult = 1.5 if float(u @ mom) > 0.0 else 0.5
            raw_scores[b_i] = mult / sigma_b
        bucket_w = waterfill_cap(raw_scores, bucket_cap)
        for b_i, idx in enumerate(NEWI36_BUCKET_IDX):
            out[row_i, idx] = bucket_w[b_i] * intra_weights[b_i]
    return out


def targets_newi09(
    adj_closes: pd.DataFrame, days: np.ndarray, vol_window: int, tau: float,
) -> np.ndarray:
    ret = adj_closes.pct_change(fill_method=None)
    rv = ret.rolling(vol_window, min_periods=vol_window).std(ddof=1).to_numpy(dtype=float)
    out = np.zeros((len(days), len(SYMBOLS)), dtype=float)
    for row_i, t in enumerate(days):
        win = rv[t - NEWI09_PCT_WINDOW + 1:t + 1]
        if not np.isfinite(win).all() or (win <= 0).any():
            raise ValueError("invalid NEWI-09 volatility percentile window")
        cur = win[-1]
        less = (win < cur).sum(axis=0)
        equal = (win == cur).sum(axis=0)
        pct = (less + 0.5 * equal) / float(NEWI09_PCT_WINDOW)
        logits = -tau * pct
        shifted = logits - logits.max()
        exps = np.exp(shifted)
        w = exps / exps.sum()
        if not np.isfinite(w).all():
            raise ValueError("non-finite NEWI-09 softmax weights")
        out[row_i] = w
    return out


def targets_newi12(
    raw_opens: pd.DataFrame, raw_closes: pd.DataFrame, adj_closes: pd.DataFrame,
    days: np.ndarray, lookback: int,
) -> np.ndarray:
    ro = raw_opens.to_numpy(dtype=float)
    rc = raw_closes.to_numpy(dtype=float)
    ac = adj_closes.to_numpy(dtype=float)
    r_tot = np.full_like(ac, np.nan)
    r_tot[1:] = np.log(ac[1:] / ac[:-1])
    r_id = np.log(rc / ro)
    spread = r_tot - 2.0 * r_id
    out = np.zeros((len(days), len(SYMBOLS)), dtype=float)
    weight = 1.0 / NEWI12_TOP_K
    for row_i, t in enumerate(days):
        window = spread[t - lookback + 1:t + 1]
        if not np.isfinite(window).all():
            raise ValueError("non-finite NEWI-12 ON-ID spread window")
        score = window.sum(axis=0)
        order = np.argsort(-score, kind="stable")[:NEWI12_TOP_K]
        out[row_i, order] = weight
    return out


def rebalance(current: np.ndarray, target: np.ndarray, fee: float) -> tuple[np.ndarray, float]:
    nav = float(current.sum())
    if not np.isfinite(nav) or nav <= 0:
        raise ValueError("invalid pre-trade NAV")
    weights = current / nav
    remaining = 1.0
    for _ in range(32):
        updated = 1.0 - fee * float(np.abs(remaining * target - weights).sum())
        if abs(updated - remaining) <= 1e-13:
            desired = target * (updated * nav)
            return desired, float(np.abs(desired - current).sum() / nav)
        remaining = updated
    raise ValueError("transaction cost iteration did not converge")


def simulate(
    opens: np.ndarray, closes: np.ndarray, days: np.ndarray, targets: np.ndarray,
    fee: float, lag: int,
) -> tuple[np.ndarray, int, int, float]:
    final = len(opens) - 1
    orders = {
        int(day) + lag: target
        for day, target in zip(days, targets, strict=True)
        if int(day) + lag < final
    }
    if not orders:
        raise ValueError("no trade within the TRAIN window")
    first = min(orders)
    nav = np.ones(len(opens), dtype=float)
    shares = None
    turnover = 0.0
    for i in range(first, final):
        if i in orders:
            target = orders[i]
            if shares is None:
                desired = target / (1.0 + fee)
                traded = float(desired.sum())
            else:
                desired, traded = rebalance(shares * opens[i], target, fee)
            shares = desired / opens[i]
            turnover += traded
        nav[i] = float(shares @ closes[i])
    nav[final] = float((shares @ opens[final]) * (1.0 - fee))
    if not np.isfinite(nav).all() or (nav <= 0).any():
        raise ValueError("invalid strategy NAV")
    ann_turn = (turnover + 1.0) / 2.0 * 252.0 / (len(opens) - first)
    return nav, first, len(orders) - 1, float(ann_turn)


def summarize(nav: np.ndarray, dates: pd.DatetimeIndex) -> dict:
    peaks = np.maximum.accumulate(nav)
    annual_nav = pd.Series(nav, index=dates).groupby(dates.year).last()
    previous = annual_nav.shift(fill_value=1.0)
    gains = (annual_nav - previous).clip(lower=0.0)
    gain_sum = float(gains.sum())
    if gain_sum > 0:
        shares = {int(y): float(v) for y, v in (gains / gain_sum).items()}
        max_share = float(max(shares.values()))
    else:
        shares = None
        max_share = None
    return {
        "net_return": float(nav[-1] - 1.0),
        "max_drawdown": float((1.0 - nav / peaks).max()),
        "annual_return": {int(y): float(v) for y, v in (annual_nav / previous - 1.0).items()},
        "annual_positive_gain_share": shares,
        "max_annual_positive_gain_share": max_share,
    }


def run_scenario(
    opens: np.ndarray, closes: np.ndarray, dates: pd.DatetimeIndex,
    days: np.ndarray, targets: np.ndarray, fee: float, lag: int,
) -> tuple[dict, np.ndarray | None]:
    nav, first, reallocations, turnover = simulate(opens, closes, days, targets, fee, lag)
    bench = np.ones(len(opens), dtype=float)
    units = 1.0 / ((1.0 + fee) * opens[first, SPY_IDX])
    bench[first:-1] = units * closes[first:-1, SPY_IDX]
    bench[-1] = units * opens[-1, SPY_IDX] * (1.0 - fee)
    start = int(days[0])
    result = summarize(nav[start:], dates[start:])
    benchmark = summarize(bench[start:], dates[start:])
    relative = {
        int(year): (
            float(result["annual_return"][year] - benchmark["annual_return"][year])
            if year in result["annual_return"] else None
        )
        for year in BEAR_YEARS
    }
    result.update(
        spy=benchmark,
        bear_relative=relative,
        annualized_turnover=turnover,
        reallocations=reallocations,
        first_fill=dates[first].date().isoformat(),
        last_fill=dates[-1].date().isoformat(),
    )
    is_base = (lag == SCENARIOS["base"][1] and fee == SCENARIOS["base"][0])
    return result, nav[start:] if is_base else None


def assess(cells: list[dict], winner: int, shape: tuple[int, int]) -> dict:
    paths = cells[winner]["paths"]
    net = paths["base"]["net_return"]
    row, col = divmod(winner, shape[1])
    neighbors = [
        cell for i, cell in enumerate(cells)
        if i != winner and max(abs(row - i // shape[1]), abs(col - i % shape[1])) <= 1
    ]
    flatness = sum(cell["paths"]["base"]["net_return"] >= net / 2.0 for cell in neighbors) / len(neighbors)
    relative = paths["base"]["bear_relative"]
    checks = {
        "interior": 0 < row < shape[0] - 1 and 0 < col < shape[1] - 1,
        "positive": net > 0.0,
        "flatness": flatness >= 0.70,
        "cost": paths["cost_2x"]["net_return"] > 0.0,
        "delay": paths["delay_1bar"]["net_return"] > 0.0,
        "bear": all(relative[y] is not None and relative[y] >= 0.0 for y in BEAR_YEARS),
    }
    return {
        "id": cells[winner]["id"],
        "flatness": float(flatness),
        "checks": checks,
        "diagnostic_pass": all(checks.values()),
    }


def evaluate_family(
    prefix: str, adj_opens: pd.DataFrame, adj_closes: pd.DataFrame,
    axes: tuple[tuple, tuple], axis_names: tuple[str, str],
    days_fn, weights_fn,
) -> dict:
    axis0_name, axis1_name = axis_names
    dates = adj_opens.index
    op = adj_opens.to_numpy(dtype=float)
    cl = adj_closes.to_numpy(dtype=float)
    cells, navs, first_days = [], [], []
    for index, (p0, p1) in enumerate(product(*axes), 1):
        days = days_fn(p0, p1)
        targets = weights_fn(days, p0, p1)
        if (targets.shape != (len(days), len(SYMBOLS)) or not np.isfinite(targets).all()
                or (targets < -1e-15).any()
                or not np.allclose(targets.sum(axis=1), 1.0, rtol=0.0, atol=1e-12)):
            raise ValueError(f"invalid allocation targets in {prefix}-{index:02}")
        paths = {}
        for name, (fee, lag) in SCENARIOS.items():
            res, nav = run_scenario(op, cl, dates, days, targets, fee, lag)
            paths[name] = res
            if name == "base":
                navs.append(nav)
                first_days.append(int(days[0]))
        cells.append({"id": f"{prefix}-{index:02}", axis0_name: p0, axis1_name: p1, "paths": paths})
    winner = min(range(len(cells)), key=lambda i: (-cells[i]["paths"]["base"]["net_return"], i))
    shape = (len(axes[0]), len(axes[1]))
    w_start = first_days[winner]
    dated_nav = dict(zip(dates[w_start:].strftime("%Y-%m-%d"), navs[winner].tolist(), strict=True))
    return {
        "settings": len(cells),
        "grid_shape": list(shape),
        "winner": assess(cells, winner, shape),
        "winner_base_daily_nav": dated_nav,
        "cells": cells,
    }


def run_all_families(
    raw_opens: pd.DataFrame, raw_closes: pd.DataFrame,
    adj_opens: pd.DataFrame, adj_closes: pd.DataFrame,
) -> dict:
    n_dates = len(adj_closes)
    days_36 = np.arange(NEWI36_WARMUP, n_dates - 2, NEWI36_REBAL_STEP)
    days_09 = np.arange(NEWI09_WARMUP, n_dates - 2, NEWI09_REBAL_STEP)
    return {
        "NEWI-36": evaluate_family(
            "T36", adj_opens, adj_closes, NEWI36_AXES, ("trend_lookback", "bucket_cap"),
            lambda _lb, _cap: days_36,
            lambda days, lb, cap: targets_newi36(adj_closes, days, lb, cap),
        ),
        "NEWI-09": evaluate_family(
            "T09", adj_opens, adj_closes, NEWI09_AXES, ("vol_window", "tau"),
            lambda _w, _tau: days_09,
            lambda days, w, tau: targets_newi09(adj_closes, days, w, tau),
        ),
        "NEWI-12": evaluate_family(
            "T12", adj_opens, adj_closes, NEWI12_AXES, ("lookback", "rebal_step"),
            lambda _lb, step: np.arange(NEWI12_WARMUP, n_dates - 2, step),
            lambda days, lb, _step: targets_newi12(raw_opens, raw_closes, adj_closes, days, lb),
        ),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        root, out = data_path(args.data_root), data_path(args.out)
        if (not root.is_dir() or out.suffix != ".json" or out.exists()
                or not out.parent.is_dir() or out.is_relative_to(root)):
            raise ValueError("require existing raw root and a new JSON path outside raw")
        frozen = check_frozen_prereg()
        snapshot, manifest_sha = verify_inputs(root)
        raw_opens, raw_closes, adj_opens, adj_closes, qa = aligned_prices(read_train_panel(snapshot))
        families = run_all_families(raw_opens, raw_closes, adj_opens, adj_closes)
        report = {
            "lane": "T",
            "scope": "TRAIN_ONLY_NOT_G",
            "prereg_file": FROZEN_FILE,
            "prereg_sha256": frozen,
            "code_sha256": digest(Path(__file__)),
            "manifest_sha256": manifest_sha,
            "input_manifest": {f"raw/{KEY}": {"bytes": PANEL_BYTES, "sha256": PANEL_SHA}},
            "train_start": START.date().isoformat(),
            "train_cutoff": CUTOFF.date().isoformat(),
            "partial_final_year": True,
            "denominator_reserved": sum(fam["settings"] for fam in families.values()),
            "data_quality": qa,
            "families": families,
        }
        write_output(out, json.dumps(report, indent=2, allow_nan=False) + "\n")
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        parser.exit(2, f"LANE-T: {exc}\n")


if __name__ == "__main__":
    main()
