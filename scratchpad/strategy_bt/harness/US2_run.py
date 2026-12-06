"""US2 TRAIN-only PIT coverage and missing terminal-value diagnostics."""
import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                            require_within_trading_data)

START = "2005-01-01"
END = "2018-10-26"
SUFFIX = re.compile(r"-((?:19|20)\d{4})$")
US = "external/equities/us/"


def prices(name, columns, ticker=None):
    filters = [("date", "<=", dt.datetime.fromisoformat(END))]
    if ticker:
        filters.append(("ticker", "=", ticker))
    p = require_within_trading_data(US + name)
    f = pq.read_table(p, columns=columns, filters=filters).to_pandas()
    if f.date.gt(END).any():
        raise RuntimeError("TRAIN cutoff violated")
    return f.sort_values(["ticker", "date"])


def membership(days):
    p = require_within_trading_data(US + "sp500_historical_components_fja05680.parquet")
    raw = pq.read_table(p, filters=[("date", "<=", END)]).to_pandas()
    raw.date = pd.to_datetime(raw.date)
    if raw.date.gt(END).any() or raw.date.duplicated().any():
        raise RuntimeError("invalid PIT dates")
    names = raw.tickers.str.split(",").map(lambda xs: sorted({x.strip() for x in xs if x.strip()}))
    table = pd.get_dummies(names.explode()).groupby(level=0).max()
    table.index = raw.date
    return table.sort_index().reindex(days, method="ffill").fillna(False).astype(bool)


def inventory():
    filenames = [
        US + "historicaldata_net/samples/stocks_sample_2022H2.zip",
        "external/equities/us_vendor_samples/historicaldata_2022/stock-sample-2022-07-12.zip",
    ]
    result = {}
    for name in filenames:
        with ZipFile(require_within_trading_data(name)) as z:
            result[name] = [x.filename for x in z.infolist()]
    return result


def build():
    cols = ["ticker", "date", "open", "close", "adj_close", "dividends", "stock_splits"]
    raw = prices("yahoo_daily_us_stocks.parquet", cols)
    spy = prices("yahoo_daily_us_etf.parquet", cols, "SPY").set_index("date").loc[START:]
    days = spy.index.unique()
    pit = membership(days)
    pit = pit.loc[:, pit.any()]
    raw.ticker = raw.ticker.str.replace(".", "-", regex=False)
    valid = np.isfinite(raw[["open", "close", "adj_close"]]).all(axis=1)
    valid &= raw[["open", "close", "adj_close"]].gt(0).all(axis=1)
    raw["adjusted_open"] = (raw.open * raw.adj_close / raw.close).where(valid)
    raw["factor"] = (raw.adj_close / raw.close).where(valid)
    prev = raw.groupby("ticker")[["factor", "close", "adj_close"]].shift()
    div = raw.dividends.gt(0) & prev.factor.notna() & raw.factor.notna()
    split = raw.stock_splits.gt(0) & prev.close.notna() & valid
    expected_div = 1 / (1 - raw.dividends[div] / prev.close[div])
    div_error = (raw.factor[div] / prev.factor[div] / expected_div - 1).abs()
    split_ratio = raw.close[split] / prev.close[split]
    split_log = np.log(split_ratio)
    adjust = dict(
        train_price_tickers=int(raw.loc[valid, "ticker"].nunique()),
        train_rows=len(raw), valid_rows=int(valid.sum()),
        tickers_2005_on=int(raw.loc[valid & raw.date.ge(START), "ticker"].nunique()),
        dividend_events=int(div.sum()),
        dividend_factor_matches_10bp=int(div_error.lt(.001).sum()),
        split_events=int(split.sum()),
        split_close_closer_to_continuous=int(
            (split_log.abs() < (split_log + np.log(raw.stock_splits[split])).abs()).sum()),
        duplicate_ticker_dates=int(raw.duplicated(["ticker", "date"]).sum()),
    )
    if adjust["duplicate_ticker_dates"]:
        raise RuntimeError("ambiguous ticker-date")
    panel = raw.loc[raw.ticker.isin(pit.columns)].pivot(
        index="date", columns="ticker", values="adjusted_open"
    ).reindex(index=days, columns=pit.columns)
    return pit, panel, spy.open * spy.adj_close / spy.close, adjust


def coverage(pit, panel):
    has = panel.notna()
    joined = pit & has
    # Explicit historical identifiers are never collapsed onto a modern ticker.
    tagged = np.array([bool(SUFFIX.search(x)) for x in pit.columns])
    removed = (pit & ~pit.shift(-1, fill_value=True)).any()
    info = {}
    for label, mask in {"all": np.ones(len(pit.columns), bool),
                        "historical_id": tagged, "removed": removed.to_numpy(),
                        "present_at_cutoff": pit.iloc[-1].to_numpy()}.items():
        m, j = pit.loc[:, mask], joined.loc[:, mask]
        den, num = int(m.to_numpy().sum()), int(j.to_numpy().sum())
        info[label] = dict(members=int(m.any().sum()), priced_members=int(j.any().sum()),
                           member_days=den, priced_member_days=num,
                           coverage=num / den if den else None)
    return info


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    pit, panel, spy, adjust = build()
    audit = dict(coverage=coverage(pit, panel), adjustments=adjust,
                 archives=inventory(), start=str(pit.index[0].date()), end=END)
    if sys.argv[1:] == ["--audit"]:
        print(json.dumps(audit, indent=2))
        return
    from US2_scenarios import evaluate
    output = evaluate(pit, panel, spy, audit)
    dest = require_within_trading_data("US2_20261206.json")
    with os.fdopen(create_exclusive_data_file(dest), "w") as stream:
        json.dump(output, stream, allow_nan=False, indent=2)


if __name__ == "__main__":
    main()
