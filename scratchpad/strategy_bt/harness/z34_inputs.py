"""Hash-pinned, TRAIN-bounded K3 worker input snapshots."""
from datetime import date, timedelta
from io import BytesIO
import json

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ba5_common import MAX_INPUT, encode
from k1_view import Panel
from k3_exec import Views

SAMPLES = ("full", "symbol_0", "symbol_1")
FIELDS = ("opens", "closes", "settlements", "tradable", "eligible", "retire")
MASKS = ("tradable", "eligible", "retire")


def pack(market, panels, benches, labels, primary):
    panel = panels["full"][0]
    meta = dict(market=market, dates=panel.dates.strftime("%Y-%m-%d").tolist(),
                timezone=str(panel.dates.tz) if panel.dates.tz else None,
                date_unit=panel.dates.unit, label_unit=labels.index.unit,
                benchmark_units={key: nav.index.unit for key, nav in benches.items()},
                symbols=list(panel.symbols), kind=panel.market, haircut=float(panel.haircut),
                views=list(panels["full"][1].values), primary=primary,
                benchmark_dates={key: nav.index.strftime("%Y-%m-%d").tolist()
                                 for key, nav in benches.items()},
                labels=list(zip(labels.index.strftime("%Y-%m-%d"), labels.tolist(), strict=True)))
    arrays = {}
    for sample in SAMPLES:
        panel, view = panels[sample]
        arrays.update({f"{sample}.{key}": np.asarray(getattr(panel, key),
                       dtype="?" if key in MASKS else "<f8").tobytes() for key in FIELDS})
        arrays.update({f"{sample}.view.{key}": np.asarray(value, dtype="<f8").tobytes()
                       for key, value in view.values.items()})
    arrays.update({f"benchmark.{key}": nav.to_numpy(dtype="<f8").tobytes()
                   for key, nav in benches.items()})
    table = pa.table({key: pa.array([value], type=pa.binary()) for key, value in arrays.items()})
    buffer = BytesIO()
    pq.write_table(table.replace_schema_metadata({b"z8_input": encode(meta)}), buffer, compression="zstd")
    return buffer.getvalue()


def _dates(values, market, timezone=None, unit="us"):
    limit = "2020-11-01"
    if (not 1 <= len(values) <= 6000 or values != sorted(set(values))
            or any(not isinstance(day, str) or date.fromisoformat(day).isoformat() != day
                   or day > limit for day in values)
            or timezone not in (None, "UTC") or unit not in ("s", "ms", "us", "ns")):
        raise ValueError("Z8 input dates exceed TRAIN or are malformed")
    return pd.DatetimeIndex(values, tz=timezone).as_unit(unit)


def unpack(blob, market):
    if len(blob) > MAX_INPUT:
        raise ValueError("oversized K3 input")
    source = pq.ParquetFile(BytesIO(blob))
    if source.metadata.num_rows != 1 or source.num_row_groups != 1:
        raise ValueError("invalid K3 input dimensions")
    meta = json.loads((source.schema_arrow.metadata or {})[b"z8_input"])
    if market != "coin" or meta["market"] != market or meta["primary"] != {"coin": "BTC", "us": "SPY"}[market]:
        raise ValueError("K3 snapshot market mismatch")
    dates = _dates(meta["dates"], market, meta["timezone"], meta["date_unit"])
    if list(dates.date) != [date(2019, 12, 31) + timedelta(days=i) for i in range(307)]:
        raise ValueError("K3 pre-sample axis differs")
    if (meta["dates"][0], meta["dates"][-1]) != ("2019-12-31", "2020-11-01"):
        raise ValueError("K3 snapshot window mismatch")
    expected = ({"ALT_EW", "BTC_CASH_50_50", "BTC"} if market == "coin"
                else {"60_40", "ETF_EW", "SPY"})
    views = ["close", "high", "low", "funding"] if market == "coin" else ["close"]
    if set(meta["benchmark_dates"]) != expected or meta["views"] != views:
        raise ValueError("K3 snapshot benchmark or view fields differ")
    indexes = {key: _dates(values, market, unit=meta["benchmark_units"][key]) for key, values in meta["benchmark_dates"].items()}
    if any(list(index.strftime("%Y-%m-%d")) != meta["dates"][2:-1] for index in indexes.values()):
        raise ValueError("K3 pre-sample benchmark calendar differs")
    dates_label, labels = zip(*meta["labels"], strict=True)
    labels = pd.Series(labels, index=_dates(list(dates_label), market, unit=meta["label_unit"]), dtype=object)
    if list(dates_label) != meta["dates"][:-1]:
        raise ValueError("K3 pre-sample labels calendar differs")
    symbols = tuple(meta["symbols"])
    if not 1 <= len(symbols) <= 1000 or len(set(symbols)) != len(symbols):
        raise ValueError("invalid K3 snapshot symbols")
    names = {f"{sample}.{key}" for sample in SAMPLES
             for key in (*FIELDS, *(f"view.{name}" for name in views))}
    names.update(f"benchmark.{key}" for key in expected)
    if (set(source.schema_arrow.names) != names or len(source.schema_arrow.names) != len(names)
            or any(field.type != pa.binary() for field in source.schema_arrow)):
        raise ValueError("K3 snapshot fields invalid")
    payload = source.read(use_threads=False).to_pylist()[0]
    shape = len(dates), len(symbols)
    panels = {}
    for sample in SAMPLES:
        fields = {key: np.frombuffer(payload[f"{sample}.{key}"], dtype="?" if key in MASKS else "<f8")
                  .reshape((shape[0], 3, shape[1]) if key == "settlements" else shape) for key in FIELDS}
        panel = Panel(meta["kind"], dates, symbols, **fields, haircut=meta["haircut"])
        values = {("signal_close" if key == "close" else key):
                  np.frombuffer(payload[f"{sample}.view.{key}"], dtype="<f8").reshape(shape)
                  for key in views}
        panels[sample] = (panel, Views(panel, values))
    benches = {key: pd.Series(np.frombuffer(payload[f"benchmark.{key}"], dtype="<f8"), index=index)
               for key, index in indexes.items()}
    return panels, benches, labels, meta["primary"]
