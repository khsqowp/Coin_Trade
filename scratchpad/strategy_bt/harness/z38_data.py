"""Z38 TRAIN inputs and date-first admission for Korean Parquet."""
from unittest.mock import patch

import numpy as np
import pyarrow as pa

import hx_us
import pandas as pd
import pyarrow.parquet as pq

import KR1b_panel as kr
from ba2_loaders import load_us_etf_universe
from ba5_common import data, digest
from k1_view import DataGate

CUTOFF = pd.Timestamp("2018-10-26")
PREREG = "1ff7c0dd43cc89571e0756b3cb28f1caad5be290a0c92667520f7b3a37c7a8fa"


class DataUnavailable(ValueError):
    pass


def safe_groups(reader, date_column, name):
    groups = []
    axis = reader.schema.names.index(date_column)
    for group in range(reader.num_row_groups):
        stats = reader.metadata.row_group(group).column(axis).statistics
        if stats is None or not stats.has_min_max or stats.null_count != 0:
            raise DataUnavailable(f"{name}: unknown date bounds in row group {group}")
        first, last = pd.Timestamp(stats.min), pd.Timestamp(stats.max)
        if pd.isna(first) or pd.isna(last) or first > last:
            raise DataUnavailable(f"{name}: invalid date bounds in row group {group}")
        if last <= CUTOFF:
            groups.append(group)
        elif first <= CUTOFF:
            raise DataUnavailable(f"{name}: row group {group} mixes TRAIN and later dates")
    if not groups:
        raise DataUnavailable(f"{name}: no TRAIN-only groups")
    return groups


def korean_input():
    """Verify every source before allowing KR1b to decode any price payload."""
    from contextlib import ExitStack

    names = ("daily_stocks_current", "daily_stocks_delisted", "daily_indices",
             "listing_krx_delisted")
    with ExitStack() as handles:
        readers = {}
        groups = {}
        for name in names:
            handle = handles.enter_context(data(kr.INPUT / f"{name}.parquet").open("rb"))
            reader = pq.ParquetFile(handle)
            column = "DelistingDate" if name.startswith("listing") else "date"
            groups[name] = safe_groups(reader, column, name)
            readers[name] = reader

        def prices(name, columns):
            return readers[name].read_row_groups(groups[name], columns=columns,
                                                  use_threads=False).to_pandas()

        def listing_read(path, columns, filters):
            frame = prices(path.stem, columns)
            frame = frame[frame.DelistingDate >= "1996-01-30"]
            # KR1b expects Arrow table output from its filtered read.
            from pyarrow import Table
            return Table.from_pandas(frame, preserve_index=False)

        with patch.object(kr, "load_prices", prices), patch.object(kr.pq, "read_table", listing_read):
            panel = kr.load()
        DataGate.calendar("kr_equity", panel.dates)
        return panel


def us_input():
    panel = load_us_etf_universe()
    DataGate.calendar("us_equity", panel.dates)
    if not panel.adj_opens.index.equals(panel.dates) or not panel.adj_closes.index.equals(panel.dates):
        raise DataUnavailable("US price calendars differ")
    return panel


def evidence(root, name):
    path = data(root / f"z24_{name}_evidence.json")
    with path.open("rb") as handle:
        raw = handle.read(32 * 1024**2 + 1)
    if len(raw) > 32 * 1024**2:
        raise ValueError("oversized KEEP evidence")
    import json
    parsed = json.loads(raw)
    if parsed["run"] != name:
        raise ValueError("wrong KEEP run")
    return parsed["rows"], digest(raw)


def admit_pinned_us_dates(reader):
    # The frozen TRAIN exporter deliberately disabled Parquet statistics.
    raw = reader.read(columns=["date"], use_threads=False)["date"].to_pandas()
    dates = pd.DatetimeIndex(raw)
    if dates.isna().any() or (dates != dates.normalize()).any():
        raise DataUnavailable("invalid dates in pinned US panel")
    DataGate.calendar("us_equity", dates.unique().sort_values())


def us_atr(panel):
    snapshot, _ = hx_us.L.verify_inputs(hx_us.ROOT)
    reader = pq.ParquetFile(pa.BufferReader(snapshot))
    admit_pinned_us_dates(reader)
    if not {"high", "low"} <= set(reader.schema.names):
        raise DataUnavailable("pinned US panel has no verifiable TRAIN high/low")
    frame = reader.read(columns=["date", "ticker", "high", "low"],
                                   use_threads=False).to_pandas()
    DataGate.calendar("us_equity", sorted(frame.date.unique()))
    factor = panel.adj_closes / panel.raw_closes
    high, low = (frame.pivot(index="date", columns="ticker", values=key).reindex_like(factor)
                 * factor for key in ("high", "low"))
    if (not np.isfinite(high.to_numpy()).all() or not np.isfinite(low.to_numpy()).all()
            or (low <= 0).any().any() or (high < low).any().any()):
        raise DataUnavailable("invalid adjusted US high/low")
    previous = panel.adj_closes.shift()
    true_range = np.maximum(high - low, np.maximum(abs(high - previous), abs(low - previous)))
    return (true_range.rolling(15).mean() / panel.adj_closes).to_numpy()
