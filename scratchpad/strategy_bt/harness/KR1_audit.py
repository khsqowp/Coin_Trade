"""Audit Korean stock returns before allowing any strategy evaluation."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from research_paths import (
    create_exclusive_data_file,
    require_trading_data_dir,
    require_within_trading_data,
)

CUTOFF = pd.Timestamp("2018-10-26")
INPUT = Path("external/equities/kr")
PRICE_COLUMNS = ["code", "date", "open", "close", "volume", "change"]


def load_prices(name, columns=PRICE_COLUMNS):
    path = require_within_trading_data(INPUT / f"{name}.parquet")
    frame = pq.read_table(path, columns=columns, filters=[("date", "<=", CUTOFF)]).to_pandas()
    if frame.date.isna().any() or (frame.date > CUTOFF).any():
        raise ValueError("TRAIN boundary violation")
    if frame.duplicated(["code", "date"]).any():
        raise ValueError("Duplicate security/date")
    return frame


def attach_returns(frame):
    frame = frame.sort_values(["code", "date"]).copy()
    group = frame.groupby("code", sort=False)
    frame["previous_close"] = group.close.shift()
    frame["gap_days"] = group.date.diff().dt.days
    frame["raw_return"] = frame.close.div(frame.previous_close.where(frame.previous_close > 0)) - 1
    frame["valid_open"] = (frame.open > 0) & (frame.volume > 0)
    return frame


def audit_prices(frame):
    both = np.isfinite(frame.change) & np.isfinite(frame.raw_return)
    delta = (frame.change - frame.raw_return).abs()
    large = both & (frame.raw_return.abs() > 0.30)
    suspect = large & (frame.raw_return.abs() >= 0.40)
    samples = frame.loc[suspect].nlargest(5, "raw_return")
    fields = ["code", "date", "previous_close", "open", "close", "volume", "change", "raw_return"]
    return {
        "rows": len(frame),
        "codes": frame.code.nunique(),
        "first": frame.date.min().date().isoformat(),
        "last": frame.date.max().date().isoformat(),
        "rows_before_2010": int((frame.date < "2010").sum()),
        "codes_before_2010": frame.loc[frame.date < "2010", "code"].nunique(),
        "comparable_returns": int(both.sum()),
        "matches_abs_1e_10": int((both & (delta <= 1e-10)).sum()),
        "max_abs_difference": float(delta[both].max()),
        "missing_change": int(frame.change.isna().sum()),
        "abs_return_gt_30pct": int(large.sum()),
        "abs_return_ge_40pct": int(suspect.sum()),
        "suspect_dates_ge_40pct": frame.loc[suspect, "date"].nunique(),
        "suspect_codes_ge_40pct": frame.loc[suspect, "code"].nunique(),
        "suspects_corrected_to_within_30pct_by_change": int((suspect & (frame.change.abs() <= .30)).sum()),
        "suspects_after_gap_gt_7_calendar_days": int((suspect & (frame.gap_days > 7)).sum()),
        "abs_return_ge_100pct": int((both & (frame.raw_return.abs() >= 1)).sum()),
        "return_le_minus_80pct": int((both & (frame.raw_return <= -.8)).sum()),
        "return_min": float(frame.change.min()),
        "return_max": float(frame.change.max()),
        "zero_volume": int((frame.volume == 0).sum()),
        "zero_open": int((frame.open == 0).sum()),
        "unusable_open": int((~frame.valid_open).sum()),
        "sample_extremes": json.loads(samples[fields].to_json(orient="records", date_format="iso")),
    }


def audit_delisting(delisted):
    path = require_within_trading_data(INPUT / "listing_krx_delisted.parquet")
    columns = ["Symbol", "DelistingDate", "ListingDate", "ParValue", "ListingShares"]
    listing = pq.read_table(path, columns=columns, filters=[
        ("DelistingDate", "<=", CUTOFF.date().isoformat()),
        ("DelistingDate", ">=", "1996-01-30"),
    ]).to_pandas()
    listing["DelistingDate"] = pd.to_datetime(listing.DelistingDate, format="%Y-%m-%d", errors="raise")
    if (listing.DelistingDate > CUTOFF).any():
        raise ValueError("TRAIN boundary violation in listing")
    last = delisted.loc[delisted.valid_open, ["code", "date"]].groupby("code").date.max()
    listing["last_trade"] = listing.Symbol.map(last)
    gap = (listing.DelistingDate - listing.last_trade).dt.days
    return {
        "listing_records_since_first_price_date": len(listing),
        "listing_codes_since_first_price_date": listing.Symbol.nunique(),
        "listing_codes_with_duplicate_records": int((listing.Symbol.value_counts() > 1).sum()),
        "matched_with_usable_open": int(gap.notna().sum()),
        "no_matched_usable_open": int(gap.isna().sum()),
        "last_trade_after_delisting": int((gap < 0).sum()),
        "last_trade_same_day": int((gap == 0).sum()),
        "last_trade_1_to_7_days_before": int(gap.between(1, 7).sum()),
        "last_trade_over_7_days_before": int((gap > 7).sum()),
        "last_trade_over_30_days_before": int((gap > 30).sum()),
        "par_value_present": int(pd.to_numeric(listing.ParValue.str.replace(",", ""), errors="coerce").notna().sum()),
        "listing_shares_present": int(pd.to_numeric(listing.ListingShares.str.replace(",", ""), errors="coerce").notna().sum()),
        "event_history_available": False,
    }


def run():
    current = attach_returns(load_prices("daily_stocks_current"))
    delisted = attach_returns(load_prices("daily_stocks_delisted"))
    indices = load_prices("daily_indices", ["code", "date", "open", "close"])
    kospi = indices[indices.code == "KS11"]
    current_listing = require_within_trading_data(INPUT / "listing_krx_current.parquet")
    overlapping = set(current.code) & set(delisted.code)
    current_keys = current.loc[current.code.isin(overlapping), ["code", "date"]]
    delisted_keys = delisted.loc[delisted.code.isin(overlapping), ["code", "date"]]
    return {
        "status": "NOT_EVALUABLE",
        "train_cutoff": CUTOFF.date().isoformat(),
        "run_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "cells_counted_in_denominator": 0,
        "null_draws": 0,
        "current": audit_prices(current),
        "delisted": audit_prices(delisted),
        "unique_codes_union": len(set(current.code) | set(delisted.code)),
        "overlapping_codes": len(overlapping),
        "overlapping_code_dates": len(current_keys.merge(delisted_keys, on=["code", "date"])),
        "listing_delisted": audit_delisting(delisted),
        "listing_current_schema_only": pq.read_schema(current_listing).names,
        "kospi": {
            "code": "KS11", "rows": len(kospi),
            "first": kospi.date.min().date().isoformat(),
            "last": kospi.date.max().date().isoformat(),
        },
        "blockers": [
            "change carries the same returns as consecutive stored closes",
            "unresolved extreme jumps and missing terminal proceeds",
            "dated share-count and corporate-action histories unavailable",
            "local KS11 coverage starts in 2010",
        ],
    }


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    target = require_within_trading_data(args.out)
    if target.exists():
        raise FileExistsError(target)
    payload = json.dumps(run(), indent=2, allow_nan=False).encode() + b"\n"
    with os.fdopen(create_exclusive_data_file(target), "wb") as stream:
        stream.write(payload)
    print(target, hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    main()
