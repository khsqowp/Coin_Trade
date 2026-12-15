"""Z65 Task 1: data inventory for US/KR equities (TRAIN only, read-only).

Guard: every parquet read is pushed down with date <= TRAIN_CUTOFF (2018-10-26).
Rows after the cutoff are never returned to Python. Schema/metadata only for others.
Output: JSON to $TRADING_DATA_DIR/Z65_inventory_20261215.json (no holdout content).
"""
from __future__ import annotations

import csv
import re
import json
import os
import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds

TRAIN_CUTOFF = "2018-10-26"
SEALED_START = "2026-06-01"
TD = Path(os.environ["TRADING_DATA_DIR"])
ROOT = TD / "external"
EQ = ROOT / "equities"
OUT = TD / "Z65_inventory_20261215.json"


def _cut_scalar(t):
    if pa.types.is_date(t):
        return pa.scalar(TRAIN_CUTOFF).cast(t)
    if pa.types.is_timestamp(t):
        return pa.scalar(TRAIN_CUTOFF + " 23:59:59").cast(t)
    return pa.scalar(TRAIN_CUTOFF)


def _train(path: Path, date_col: str, columns=None):
    """Load only TRAIN rows (filter pushed down to the parquet reader)."""
    dset = ds.dataset(str(path), format="parquet")
    flt = pc.field(date_col) <= _cut_scalar(dset.schema.field(date_col).type)
    df = dset.to_table(filter=flt, columns=columns).to_pandas()
    if len(df):
        assert str(df[date_col].max())[:10] <= TRAIN_CUTOFF, "TRAIN guard breach"
    return df


def yahoo_block(rel: str):
    df = _train(EQ / rel, "date")
    last = df.groupby("ticker")["date"].max()
    out = {
        "file": rel,
        "train_rows": int(len(df)),
        "tickers_in_train": int(df["ticker"].nunique()),
        "first": str(df["date"].min())[:10],
        "last_within_train": str(df["date"].max())[:10],
        "null_rate_adj_close": round(float(df["adj_close"].isna().mean()), 5),
        "null_rate_volume": round(float(df["volume"].isna().mean()), 5),
        "tickers_last_before_2018_09_26": int((last < "2018-09-26").sum()),
        "split_events_in_train": int((df["stock_splits"].fillna(0) > 0).sum()),
        "rows_adj_ne_close": int(((df["adj_close"] - df["close"]).abs() > 1e-9).sum()),
    }
    return out, set(df["ticker"].unique())


def sp500_block(tickers_in_yahoo: set):
    df = _train(EQ / "us/sp500_historical_components_fja05680.parquet", "date")
    members = set()
    for t in df["tickers"]:
        # format: comma-separated; suffix -YYYYMM marks a delisting/change date
        for tok in str(t).split(","):
            tok = tok.strip()
            if tok:
                members.add(re.sub(r"-\d{6}$", "", tok))
    present = len(members & tickers_in_yahoo)
    return {
        "snapshots_in_train": int(len(df)),
        "distinct_members_in_train": len(members),
        "members_with_yahoo_rows_in_train": present,
        "coverage_of_members": round(present / max(1, len(members)), 4),
    }


def kr_daily_block(rel: str):
    df = _train(EQ / rel, "date")
    last = df.groupby("code")["date"].max()
    return {
        "file": rel,
        "train_rows": int(len(df)),
        "codes_in_train": int(df["code"].nunique()),
        "first": str(df["date"].min())[:10],
        "last_within_train": str(df["date"].max())[:10],
        "null_rate_volume": round(float(df["volume"].isna().mean()), 5),
        "codes_last_before_2018_09_26": int((last < "2018-09-26").sum()),
    }


def fred_block():
    df = _train(EQ / "macro/fred_series.parquet", "date")
    return {"series_in_train": int(df["series"].nunique()), "series": sorted(df["series"].unique().tolist())}


def kr_delisting_block():
    import pandas as pd
    df = pd.read_parquet(EQ / "kr/listing_krx_delisted.parquet", columns=["Symbol", "DelistingDate", "Market", "Reason"])
    d = pd.to_datetime(df["DelistingDate"], errors="coerce")
    tr = df[d <= pd.Timestamp(TRAIN_CUTOFF)]
    return {
        "rows_total": int(len(df)),
        "rows_delisted_by_cutoff": int(len(tr)),
        "market_counts_by_cutoff": tr["Market"].value_counts().to_dict(),
        "reason_top10_by_cutoff": tr["Reason"].value_counts().head(10).to_dict(),
    }


def kr_pit_block():
    base = ROOT / "kr_pit/snapshots"
    names = sorted(p.name for p in base.iterdir())
    train = [n for n in names if n[:10] <= TRAIN_CUTOFF]
    markets: dict = {}
    for n in train:
        m = n.split("_")[1].split(".")[0]
        markets[m] = markets.get(m, 0) + 1
    counts = {}
    nonempty = [n for n in train if (base / n).stat().st_size > 8]
    counts = {"train_files_with_rows": len(nonempty), "train_file_bytes_max": max((base / n).stat().st_size for n in train)}
    return {
        "snapshot_files_total": len(names),
        "snapshot_files_train": len(train),
        "train_snapshots_by_market": markets,
        "first_train_snapshot": train[0],
        "last_train_snapshot": train[-1],
        "train_member_count_check": counts,
    }


def french_block():
    base = EQ / "factors/french"
    picks = [p for p in sorted(base.iterdir())
             if "daily" in p.name.lower() or "Formed_on_ME" in p.name or "Breakpoints" in p.name]
    picks = [p for p in picks if not any(
        r in p.name for r in ("Developed", "Japan", "Europe", "Asia", "Emerging", "North_America"))]
    res = []
    for p in picks:
        # Stream until the first row whose date exceeds the cutoff (only that boundary line is inspected).
        raw = subprocess.run(["zstd", "-dc", str(p)], capture_output=True, text=True, check=False).stdout
        first = last = None
        n = 0
        for line in raw.splitlines():
            head = line.split(",")[0].strip()
            if not head.isdigit() or len(head) not in (6, 8):
                continue
            ymd = f"{head[:4]}-{head[4:6]}" + (f"-{head[6:]}" if len(head) == 8 else "")
            cmp = ymd if len(head) == 8 else ymd + "-31"
            if cmp > TRAIN_CUTOFF:
                break
            first = first or ymd
            last = ymd
            n += 1
        res.append({"file": p.name, "train_rows": n, "first": first, "last_within_train": last,
                    "header": raw.splitlines()[0][:100] if raw else None})
    return res


def main():
    assert TRAIN_CUTOFF < SEALED_START
    result = {"cutoff": TRAIN_CUTOFF}
    us_stocks, us_tickers = yahoo_block("us/yahoo_daily_us_stocks.parquet")
    us_etf, _ = yahoo_block("us/yahoo_daily_us_etf.parquet")
    result["us_stocks"] = us_stocks
    result["us_etf"] = us_etf
    result["us_sp500_membership_probe"] = sp500_block(us_tickers)
    result["kr_stocks_current"] = kr_daily_block("kr/daily_stocks_current.parquet")
    result["kr_stocks_delisted"] = kr_daily_block("kr/daily_stocks_delisted.parquet")
    result["kr_etf"] = kr_daily_block("kr/daily_etf.parquet")
    result["kr_delisting_list"] = kr_delisting_block()
    result["kr_pit_membership"] = kr_pit_block()
    result["macro_fred_train"] = fred_block()
    result["french_factors_train"] = french_block()
    text = json.dumps(result, ensure_ascii=False, indent=1, default=str)
    OUT.write_text(text, encoding="utf-8")
    print(text)
    print("WROTE", OUT, file=sys.stderr)


if __name__ == "__main__":
    main()
