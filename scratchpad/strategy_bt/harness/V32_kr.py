"""V32 TRAIN-only Korean momentum on a point-in-time panel with delisted names.

Modes: `sanity` (data checks only) and `run` (preregistered replay).
TRAIN ends 2018-10-26 inclusive; loaders filter by date at read time.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from KR1_audit import CUTOFF, INPUT, PRICE_COLUMNS, load_prices  # noqa: E402
from KR1_audit import require_within_trading_data  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

OUT = Path("/home/noroot/CODE/Coin_Trade/trading_data/cache/v32_train")


def stocks():
    cur = load_prices("daily_stocks_current", PRICE_COLUMNS)
    dele = load_prices("daily_stocks_delisted", PRICE_COLUMNS)
    cur["src"] = "current"
    dele["src"] = "delisted"
    df = pd.concat([cur, dele], ignore_index=True)
    return df


def listing():
    path = require_within_trading_data(INPUT / "listing_krx_delisted.parquet")
    frame = pq.read_table(path, columns=["Symbol", "DelistingDate", "Reason", "ToSymbol"],
                          filters=[("DelistingDate", "<=", str(CUTOFF.date())),
                                   ("DelistingDate", ">=", "1996-01-30")]).to_pandas()
    frame["DelistingDate"] = pd.to_datetime(frame.DelistingDate)
    return frame


def sanity():
    df = stocks()
    df = df.sort_values(["code", "date"]).reset_index(drop=True)
    g = df.groupby("code", sort=False)
    df["prev"] = g.close.shift()
    df["gap_days"] = g.date.diff().dt.days
    ok = (df.prev > 0) & (df.close > 0)
    df["ratio"] = np.where(ok, df.close / df.prev, np.nan)
    inv = 1 / df.ratio
    split_down = np.zeros(len(df), bool)   # price fell by an integer factor (unadjusted split?)
    split_up = np.zeros(len(df), bool)     # price rose by an integer factor (reverse split?)
    for k in range(2, 51):
        split_down |= (np.abs(inv / k - 1) < .03) & (k * 1.0 <= inv.fillna(0) / 1.0 + 1e-9) & (inv >= 1.9)
        split_up |= (np.abs(df.ratio / k - 1) < .03) & (df.ratio >= 1.9)
    r = df.ratio - 1
    limit = np.where(df.date < "2015-06-15", .15, .30)
    over_limit = ok & (np.abs(r) > limit + .01) & ~split_down & ~split_up
    big = ok & (np.abs(r) >= .40) & ~split_down & ~split_up
    both = df.change.notna() & ok
    mism = both & (np.abs(df.change - r) > 1e-4)
    sd = df.loc[split_down & ok]
    out = dict(
        cutoff=str(CUTOFF.date()),
        max_date_loaded=str(df.date.max().date()),
        rows=df.src.value_counts().to_dict(),
        codes=df.groupby("src").code.nunique().to_dict(),
        codes_overlap_current_delisted=int(len(set(df.loc[df.src == "current", "code"]) & set(df.loc[df.src == "delisted", "code"]))),
        codes_by_year=df.groupby(df.date.dt.year).code.nunique().astype(int).to_dict(),
        split_like_down_events=int((split_down & ok).sum()),
        split_like_down_codes=int(sd.code.nunique()),
        split_like_up_events=int((split_up & ok).sum()),
        moves_over_limit_not_split=int(over_limit.sum()),
        moves_ge_40pct_not_split=int(big.sum()),
        change_vs_close_mismatch=int(mism.sum()),
        change_missing=int(df.change.isna().sum()),
        zero_or_bad_close=int((df.close <= 0).sum()),
        gaps_over_10_calendar_days=int((df.gap_days > 10).sum()),
        sample_split_like=json.loads(sd.nlargest(5, "ratio", keep="all").head(5)[["code", "date", "prev", "close", "change"]]
                                     .to_json(orient="records", date_format="iso")),
    )
    lst = listing()
    last = df.loc[df.src == "delisted"].groupby("code").date.max()
    lst["last_trade"] = lst.Symbol.map(last)
    lst["has_trades"] = lst.last_trade.notna()
    lst["gap_days_to_delist"] = (lst.DelistingDate - lst.last_trade).dt.days
    out["delisting_records"] = len(lst)
    out["delisting_with_trades_in_train"] = int(lst.has_trades.sum())
    out["delisting_categories"] = lst.Reason.fillna("").str.slice(0, 20).value_counts().head(12).to_dict()
    out["gap_days_to_delist_quantiles"] = lst.gap_days_to_delist.describe().round(1).to_dict()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sanity.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: out[k] for k in out if k not in ("codes_by_year", "sample_split_like")}, ensure_ascii=False, default=str))
    print("codes_by_year sample", {y: out["codes_by_year"][y] for y in list(out["codes_by_year"])[:12]})


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "sanity"
    if mode == "sanity":
        sanity()
    else:
        raise SystemExit("run mode not yet enabled")
