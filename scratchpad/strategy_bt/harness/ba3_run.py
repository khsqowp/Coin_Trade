"""Sharded BA3 TRAIN driver. See REPORT_BA3_20261207.md for the input contract."""
import argparse
import hashlib
from itertools import islice, product
import json
import math
import os
from pathlib import Path
import platform
import shutil
import sys
from tempfile import NamedTemporaryFile
from time import perf_counter
from zipfile import ZipFile

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ba3_analysis import (adjustments, beats, circular_null, concentration, dsr,
                          estimate_trials, fine_rules, scalar_metrics,
                          static_benchmarks, survivorship, terrain, true_indices)
from ba3_engine import AXES, FEE, Panel, fixed_weights, metrics, returns, thresholds, validate_dates

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import create_exclusive_data_file, require_trading_data_dir, require_within_trading_data
from FX3_checkpoint import Checkpoints, atomic_json, run_lock, validate_artifacts
from FX5_shards import import_phases, produce, reconcile_rows, shard_dir, shard_spec


INTERFACE = "ba_interface/v1"
SCENARIOS = ((1., 1), (2., 1), (1., 2))
SCORES = {"momentum": (5, 1.), "reversal": (2, -1.)}
ANN = {"coin": 365, "us_etf": 252, "kr": 252}
METRICS = pa.struct([
    ("net_return", pa.float64()), ("sharpe", pa.float64()), ("mdd", pa.float64()),
    ("trades", pa.int64()), ("profit_factor", pa.float64()),
    ("forced_delist_exits", pa.int64()), ("gross_trade_profit", pa.float64()),
    ("gross_trade_loss", pa.float64()),
])
ROW = pa.schema([
    ("interface_version", pa.string()), ("cell_id", pa.string()), ("pair_key", pa.string()),
    ("row_id", pa.string()), ("market", pa.string()), ("plugin", pa.string()), ("family_id", pa.string()),
    ("category", pa.string()), ("universe_mode", pa.string()), ("scope_label", pa.string()),
    ("g_eligible", pa.bool_()), ("survivorship_warning", pa.string()),
    ("params", pa.struct([(axis, pa.float64()) for axis in AXES])),
    ("registered_params_json", pa.string()), ("registered_diagnostics_json", pa.string()),
    ("status", pa.string()), ("cost_mult", pa.float64()), ("fee_bps", pa.float64()),
    ("lag", pa.int16()), ("min_qvol_usd", pa.float64()), ("delist_haircut", pa.float64()),
    ("fold", pa.int16()), ("stage", pa.string()), ("window", pa.string()),
    ("start", pa.date32()), ("end", pa.date32()), ("metrics", METRICS),
    ("annual", pa.list_(pa.struct([("year", pa.int16()), ("metrics", METRICS)]))),
    ("max_year_log_share", pa.float64()),
    ("SURVIVORSHIP_FLAG", pa.bool_()), ("delta_net_return", pa.float64()),
    ("delta_sharpe", pa.float64()), ("delta_mdd", pa.float64()),
    ("counts_in_denominator", pa.bool_()), ("daily_returns", pa.list_(pa.float32())),
])


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode()


def digest(payload):
    return hashlib.sha256(encode(payload)).hexdigest()[:16]


def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, np.generic):
        return clean(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def score_for(panel, family, spec=None):
    lookback, sign = SCORES[family] if spec is None else spec
    score = np.full_like(panel.closes, np.nan)
    score[lookback:] = 50 + 50*np.tanh(sign*10*np.log(panel.closes[lookback:] / panel.closes[:-lookback]))
    score[lookback:][~panel.eligible[:-lookback]] = np.nan
    score[~panel.eligible] = np.nan
    score[-1] = np.nan
    return score


def batches(iterable, size):
    iterator = iter(iterable)
    while block := list(islice(iterator, size)):
        yield np.asarray(block, dtype=float)


def checked_axes(mapping):
    if set(mapping) != set(AXES):
        raise ValueError("provide entry, exit, tp, and sl axes")
    axes = tuple(tuple(float(x) for x in mapping[k]) for k in AXES)
    for i, values in enumerate(axes):
        ceiling = 100 if i < 2 else (1 if i == 3 else np.inf)
        if (not values or tuple(sorted(set(values))) != values
                or any(not np.isfinite(x) or not 0 <= x <= ceiling for x in values)):
            raise ValueError(f"invalid axis {AXES[i]}")
    return axes


def calendar_digest(dates):
    """Hash the independently approved ordered list of UTC session dates."""
    return hashlib.sha256(encode([str(day) for day in dates])).hexdigest()


def valid_sha256(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def approved_calendar(config):
    """Resolve the calendar pin from a separately maintained snapshot approval."""
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    approval = require_within_trading_data(Path(config["train_approval"]))
    allowed = root / "cache/ba3_approvals"
    snapshot = require_within_trading_data(Path(config["train_npz"]))
    if approval.parent != allowed or approval.suffix != ".json":
        raise ValueError("TRAIN approval must be in cache/ba3_approvals")
    record = json.loads(approval.read_bytes())
    expected = dict(snapshot=str(snapshot.relative_to(root)), market=config["market"],
                    train_end=config["train_end"], snapshot_sha256=config["train_npz_sha256"])
    if any(record.get(key) != value for key, value in expected.items()) or not valid_sha256(record.get("calendar_sha256")):
        raise ValueError("TRAIN snapshot and independent approval disagree")
    return record["calendar_sha256"]


def load_panel(path, market, haircut, min_qvol_usd, train_end, sha256, calendar_sha256=None):
    if market not in FEE or market == "kr":
        raise ValueError("KR input requires an asymmetric transaction-cost model")
    path = require_within_trading_data(path)
    allowed = require_within_trading_data(Path("cache/ba3_inputs"))
    if allowed not in path.parents or path.suffix != ".npz":
        raise ValueError("only prepared cache/ba3_inputs TRAIN NPZ is accepted")
    end = validate_dates(["2000-01-01", "2000-01-02", train_end], market)[-1]
    if str(end) != train_end or not valid_sha256(sha256) or not valid_sha256(calendar_sha256):
        raise ValueError("TRAIN snapshot requires separate pinned calendar and snapshot SHA-256 values")
    from ba2_loaders import require_comment_free_npz

    with path.open("rb", buffering=0) as handle:
        require_comment_free_npz(handle)
        original = os.fstat(handle.fileno())
        with ZipFile(handle) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ValueError("duplicate TRAIN NPZ member")
            name_set = set(names)
            if "dates.npy" not in name_set:
                raise ValueError("missing required TRAIN NPZ member: ['dates.npy']")
        handle.seek(0)
        # NPZ members open independently. Inspect only the calendar before hashing the payload.
        with np.load(handle, allow_pickle=False) as raw:
            dates = raw["dates"]
            if dates.dtype.kind not in "UM" or (dates.dtype.kind == "M" and dates.dtype != np.dtype("datetime64[D]")):
                raise ValueError("TRAIN calendar must contain ISO days or datetime64[D]")
            raw_dates = dates
            dates = validate_dates(raw_dates, market)
            if (dates[-1] != end or not np.array_equal(raw_dates.astype(str), dates.astype(str))
                    or calendar_digest(dates) != calendar_sha256):
                raise ValueError("TRAIN snapshot and independently pinned calendar disagree")
            required = {"dates.npy", "symbols.npy", "opens.npy", "closes.npy",
                        "settlements.npy", "tradable.npy", "eligible.npy", "retire.npy", "survivors.npy"}
            if not required <= name_set:
                raise ValueError(f"missing required TRAIN NPZ member: {sorted(required - name_set)}")
            handle.seek(0)
            if hashlib.file_digest(handle, "sha256").hexdigest() != sha256:
                raise ValueError("TRAIN snapshot checksum mismatch")
            # file_digest may bypass Python buffering. Reopen the ZIP on the same descriptor.
        handle.seek(0)
        with np.load(handle, allow_pickle=False) as raw:
            if not np.array_equal(raw["dates"], raw_dates):
                raise ValueError("TRAIN calendar changed during verification")
            symbols = raw["symbols"]
            if symbols.ndim != 1 or symbols.dtype.kind != "U":
                raise ValueError("TRAIN symbols must be a Unicode vector")
            signal_fields = {
                name: raw[name].astype(float) for name in COIN_SIGNAL_FIELDS
                if market == "coin" and f"{name}.npy" in name_set
            }
            if any(values.shape != (len(dates) - 1, len(symbols))
                   for values in signal_fields.values()):
                raise ValueError("invalid registered coin signal field shape")
            panel = Panel(market, dates, tuple(symbols.tolist()),
                         raw["opens"].astype(float), raw["closes"].astype(float),
                         raw["settlements"].astype(float), raw["tradable"].astype(bool),
                         raw["eligible"].astype(bool), raw["retire"].astype(bool),
                         raw["survivors"].astype(bool), haircut, min_qvol_usd,
                         signal_fields).validate()
        current = os.fstat(handle.fileno())
        if (original.st_size, original.st_mtime_ns, original.st_ctime_ns) != (
                current.st_size, current.st_mtime_ns, current.st_ctime_ns):
            raise ValueError("TRAIN snapshot changed during verification")
        return panel


COIN_SIGNAL_FIELDS = ("highs", "lows", "volume", "qvol_eff", "funding", "spot_closes")


def snapshot_arrays(source, adapter):
    arrays = adapter(source)
    return dict(arrays, symbols=np.asarray(source.symbols, dtype=str))


def coin_snapshot_arrays(source):
    from ba2_adapters import ba2_coin_panel_to_ba3_arrays

    arrays = snapshot_arrays(source, ba2_coin_panel_to_ba3_arrays)
    arrays.update({name: getattr(source, name) for name in COIN_SIGNAL_FIELDS})
    return arrays


def us_snapshot_arrays(source):
    from ba2_adapters import ba2_us_panel_to_ba3_arrays

    return snapshot_arrays(source, ba2_us_panel_to_ba3_arrays)


def synthetic(market="coin", days=121, n=8):
    rng = np.random.default_rng(34012)
    shape = (days, n)
    start = "2016-01-01" if market != "coin" else "2020-10-01"
    dates = np.datetime64(start) + np.arange(days)
    opens = 100*np.exp(rng.normal(.0003, .018, shape).cumsum(axis=0))
    closes = opens*np.exp(rng.normal(0, .012, shape))
    settlements = rng.normal(.003, .02, (days, 3, n)) if market == "coin" else np.zeros((days, 3, n))
    tradable = np.ones(shape, dtype=bool)
    retire = np.zeros(shape, dtype=bool)
    survivors = np.ones(n, dtype=bool)
    if market == "coin":
        i = days * 2 // 3
        survivors[-2:] = False
        retire[i, -2] = retire[i+3, -1] = True
        tradable[i:, -2] = tradable[i+3:, -1] = False
        opens[i:, -2], closes[i:, -2] = opens[i, -2], opens[i, -2]
        opens[i+3:, -1], closes[i+3:, -1] = opens[i+3, -1], opens[i+3, -1]
        settlements[i+1:, :, -2] = settlements[i+4:, :, -1] = 0.
    symbols = tuple(f"S{i}" for i in range(n))
    return Panel(market, dates, symbols, opens, closes, settlements,
                 tradable, tradable.copy(), retire, survivors, .3 if market == "coin" else 0.).validate()


def records(panel, family, mode, block, mult, lag, fold, stage, window, nav, ep, registered=None):
    annualizer = ANN[panel.market]
    main = metrics(nav, ep, annualizer)
    tail = returns(nav)
    years = panel.dates.astype("datetime64[Y]").astype(int) + 1970
    annual = {}
    for year in np.unique(years):
        mask = years == year
        annual[year] = metrics(np.cumprod(1+tail[:, mask], axis=1), ep[:, :, mask], annualizer)
    with np.errstate(divide="ignore", invalid="ignore"):
        share = concentration(nav, panel.dates)
    rows = []
    for i, rule in enumerate(block):
        pair = dict(interface_version=INTERFACE, market=panel.market, plugin="ba3_"+family,
                    params=dict(zip(AXES, map(float, rule))), cost_mult=mult, lag=lag,
                    min_qvol_usd=panel.min_qvol_usd, delist_haircut=panel.haircut)
        payload = dict(pair, universe_mode=mode, cell_id=digest(dict(pair, universe_mode=mode)),
                       pair_key=digest(pair), family_id="BA3_"+family, category=family)
        if registered is not None:
            cell, plugin = registered
            payload.update(cell, family_id=plugin.family_id, category=plugin.category,
                           registered_params_json=encode(cell["params"]).decode(), params=None)
        row = dict(payload, scope_label="TRAIN_ONLY_NOT_G", g_eligible=False,
                   fee_bps=FEE[panel.market]*mult*1e4,
                   fold=fold, stage=stage, window=window, start=panel.dates[0].item(),
                   end=panel.dates[-1].item(), counts_in_denominator=True)
        row["row_id"] = hashlib.sha256(encode([
            row["cell_id"], fold, stage, window, str(row["start"]), str(row["end"]), panel.symbols
        ])).hexdigest()[:32]
        row["metrics"] = {k: v[i].item() for k, v in main.items()}
        row["annual"] = [{"year": int(y), "metrics": {k: v[i].item() for k, v in stat.items()}}
                         for y, stat in annual.items()]
        row["max_year_log_share"] = share[i].item()
        row["status"] = "OK" if np.isfinite(main["net_return"][i]) else "FAILED_NAV"
        if mode == "survivor_only":
            row["survivorship_warning"] = "SURVIVOR_ONLY_EXPLORATORY_ONLY"
        if int(row["row_id"], 16) % 1000 == 0 and row["status"] == "OK":
            row["daily_returns"] = tail[i].astype(np.float32).tolist()
        rows.append(clean(row))
    return rows


class PartWriter:
    """Large row groups and independently committed, bounded Parquet parts."""
    def __init__(self, directory, name, schema, group_rows=65536, part_groups=16, replay=False):
        self.directory, self.name, self.schema = directory, name, schema
        self.group_rows, self.part_groups = group_rows, part_groups
        self.buffer = []
        self.buffered = 0
        self.parts = []
        self.writer = None
        self.handle = None
        self.groups = 0
        self.replay = replay

    def __enter__(self):
        return self

    def __exit__(self, error, *_):
        if error is None:
            if self.buffer:
                self.flush()
            self.publish()
        elif self.writer is not None:
            try:
                self.writer.close()
            finally:
                self.handle.close()

    def write_table(self, table):
        while len(table):
            size = min(self.group_rows-self.buffered, len(table))
            self.buffer.append(table.slice(0, size))
            self.buffered += size
            table = table.slice(size)
            if self.buffered == self.group_rows:
                self.flush()

    def flush(self):
        if self.writer is None:
            if shutil.disk_usage(self.directory).free < 40*1024**3:
                raise RuntimeError("less than 40 GiB free")
            name = f"{self.name}_{len(self.parts):06d}.parquet"
            self.target = require_within_trading_data(self.directory / name)
            self.pending = self.target.with_suffix(".pending")
            if self.replay:
                pending = require_within_trading_data(self.pending)
                fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            else:
                fd = create_exclusive_data_file(self.pending)
            self.handle = os.fdopen(fd, "wb")
            self.writer = pq.ParquetWriter(self.handle, self.schema, compression="zstd")
        self.writer.write_table(pa.concat_tables(self.buffer), row_group_size=self.group_rows)
        self.buffer.clear()
        self.buffered = 0
        self.groups += 1
        if self.groups == self.part_groups:
            self.publish()

    def publish(self):
        if self.writer is None:
            return
        self.writer.close()
        self.handle.flush()
        os.fsync(self.handle.fileno())
        self.handle.close()
        self.pending.replace(self.target)
        self.parts.append(self.target)
        self.writer = None
        self.groups = 0


def write_rows(writer, rows):
    writer.write_table(pa.Table.from_pylist(rows, schema=ROW))
    return len(rows)


def registered_execution(panel, plugin_panel, cell, diagnostics=False):
    """Evaluate a v1 long-only weight schedule against a matching prepared BA3 panel."""
    from ba2_registry import get_plugin, make_cell_spec

    panel = panel.validate()
    plugin = get_plugin(cell["plugin"])
    params = cell["params"]
    lag, mult = cell["lag"], cell["cost_mult"]
    if not plugin.long_only or plugin.market != panel.market or cell["market"] != panel.market:
        raise ValueError("BA3 registered execution requires a matching long-only plugin")
    if (type(lag) is not int or lag not in (1, 2) or type(mult) not in (int, float) or mult not in (1., 2.)
            or set(params) != set(plugin.axes)
            or any(encode(v) not in {encode(x) for x in plugin.axes[k]} for k, v in params.items())):
        raise ValueError("invalid registered BA3 axes or scenario")
    mode = "survivor_only" if panel.survivors.all() else "with_delisted"
    expected = make_cell_spec(market=panel.market, plugin=plugin.name, universe_mode=mode,
        params=params, cost_mult=mult, lag=lag, min_qvol_usd=panel.min_qvol_usd,
        delist_haircut=panel.haircut).to_dict()
    if (any(cell.get(k) != v for k, v in expected.items())
            or plugin_panel.mode != mode or mode not in plugin.supported_universe_modes
            or tuple(plugin_panel.symbols) != panel.symbols
            or not np.array_equal(plugin_panel.dates.tz_localize(None).to_numpy().astype("datetime64[D]"), panel.dates)):
        raise ValueError("registered BA3 cell and panel identity disagree")
    if panel.market == "coin":
        if any(day is not None and not 0 <= day < len(panel.dates)
               for day in plugin_panel.delist_day):
            raise ValueError("registered coin delisting outside execution calendar")
        arrays = coin_snapshot_arrays(plugin_panel)
        keys = ("retire", "tradable", "eligible", "opens", "closes", "settlements", "survivors")
        if (plugin_panel.min_qvol_usd != panel.min_qvol_usd
                or any(not np.array_equal(arrays[key], getattr(panel, key)) for key in keys)):
            raise ValueError("registered coin signal and execution panels disagree")
    elif (panel.min_qvol_usd != 0
            or (getattr(plugin_panel, "eligible", None) is not None
                and not np.array_equal(plugin_panel.eligible, panel.eligible))
            or not np.array_equal(plugin_panel.adj_opens.to_numpy(), panel.opens)
            or not np.array_equal(plugin_panel.adj_closes.to_numpy(), panel.closes)):
        raise ValueError("registered ETF signal and execution panels disagree")
    step = plugin.step_fn(params)
    if type(step) is not int or step < 1:
        raise ValueError("invalid registered BA3 rebalance step")
    days = np.arange(plugin.warmup, len(panel.dates)-lag-1, step)
    if not len(days):
        raise ValueError("registered BA3 schedule has no executable signals")
    target = np.asarray(plugin.weights_fn(plugin_panel, days, params), dtype=float)
    if (target.shape != (len(days), len(panel.symbols)) or not np.isfinite(target).all()
            or np.any(target[~panel.eligible[days]] != 0)):
        raise ValueError("registered BA3 plugin returned invalid weights")
    tape = np.full_like(panel.opens, np.nan)
    tape[days] = target
    fee = FEE[panel.market]*mult
    nav, episodes = fixed_weights(panel, tape[None], fee, lag)
    if diagnostics:
        result = registered_diagnostics(panel, plugin_panel, plugin, cell, tape, days, nav, episodes, fee)
        return nav, episodes, result
    return nav, episodes


def registered_diagnostics(panel, source, plugin, cell, tape, days, nav, episodes, fee):
    from ba2_eval import simulate_coin_static_ew, symbol_half_split_coin, symbol_half_split_us, time_oos_split

    lag = cell["lag"]
    ann = ANN[panel.market]
    benchmark_tape = np.full_like(tape, np.nan)
    benchmark_tape[days[0]] = [(.6 if s == "SPY" else .4 if s == "IEF" else 0.)
                              for s in panel.symbols]
    has_static = {"SPY", "IEF"} <= set(panel.symbols)
    observed = scalar_metrics(nav, episodes, ann)
    refs = static_benchmarks(panel.slice(int(days[0]), len(panel.dates), np.arange(len(panel.symbols))),
                             fee, lag, ann)
    gates = dict(benchmark=has_static and beats(observed, refs), time=False,
                 symbols=False, circular=False, all_pass=False)
    if panel.market == "coin":
        bench = simulate_coin_static_ew(source, int(days[0]), fee=fee, lag=lag, haircut=panel.haircut)
        gates["benchmark"] = bool(not bench["failed"] and
                                  observed["net_return"] > bench["metrics"]["net_return"])
        gates["time"] = time_oos_split(nav[0], ann_factor=ann, bench_nav=bench["nav"],
                                       dates=source.dates, event_year=2021)["time_oos_pass"]
        gates["symbols"] = symbol_half_split_coin(
            source, plugin, cell["params"], fee=fee, lag=lag, haircut=panel.haircut)["symbol_oos_pass"]
    elif has_static:
        bench, _ = fixed_weights(panel, benchmark_tape[None], fee, lag)
        temporal = time_oos_split(nav[0], ann_factor=ann, bench_nav=bench[0],
                                  dates=source.dates, event_year=2008)
        gates["time"] = temporal["time_oos_pass"]
        gates["symbols"] = symbol_half_split_us(
            source, plugin, cell["params"], fee=fee, lag=lag)["symbol_oos_pass"]
    null = registered_null(panel, tape, days, fee, lag, observed, ann, int(cell["pair_key"], 16))
    gates["circular"] = bool(null["draws"] == 1000 and not null["null_resolution_warning"] and null["min_p"] <= .05
                             and max(null["p_net"], null["p_sharpe"]) <= .05)
    # The registered CLI currently has no independently sourced delisted US panel.
    return dict(gates=gates, null=null)


def registered_null(panel, tape, days, fee, lag, observed, ann, seed):
    first = int(days[0]) if len(days) else 0
    end = len(panel.dates) - 1 - lag
    take = days < end
    days = days[take]
    span = end - first
    if span < 2 or not len(days):
        return dict(draws=0, unique_offsets=0, possible_shifts=0, min_p=1.,
                    null_resolution_warning=True, p_net=1., p_sharpe=1.)
    possible = span - 1
    rng = np.random.default_rng(seed)
    shifts = (rng.choice(possible, size=1000, replace=False) + 1 if possible >= 1000
              else rng.integers(1, span, size=1000))
    offsets, counts = np.unique(shifts, return_counts=True)
    base_weights = tape[days]
    keys = ("net_return", "sharpe")
    exceed = np.zeros(2, dtype=int)
    for start in range(0, len(offsets), 128):
        group = offsets[start:start+128]
        targets = np.full((len(group), *tape.shape), np.nan)
        for idx, shift in enumerate(group):
            shifted = first + (days - first + int(shift)) % span
            order = np.argsort(shifted)
            s_days, s_weights = shifted[order], base_weights[order]
            if s_days[0] != first:
                s_days = np.r_[first, s_days]
                s_weights = np.vstack((s_weights[-1], s_weights))
            targets[idx, s_days] = np.where(panel.eligible[s_days], s_weights, 0.)
        nav, episodes = fixed_weights(panel, targets, fee, lag)
        null = metrics(nav, episodes, ann)
        weights = counts[start:start+len(group)]
        exceed += [(weights * ((null[k] >= observed[k] - 1e-12)
                               | ~np.isfinite(null[k]))).sum() for k in keys]
    floor = max(1. / span, 1. / (len(shifts) + 1))
    p_net, p_sharpe = np.maximum(floor, (exceed + 1) / (len(shifts) + 1))
    return dict(draws=int(len(shifts)), unique_offsets=int(len(offsets)),
                possible_shifts=int(possible), min_p=float(floor),
                null_resolution_warning=bool(len(offsets) < len(shifts)),
                p_net=float(p_net), p_sharpe=float(p_sharpe))


def registered_axes(panel, name, axes):
    from ba2_registry import get_plugin

    plugin = get_plugin(name)
    mode = "survivor_only" if panel.survivors.all() else "with_delisted"
    keys = sorted(axes)
    if (panel.market not in ("coin", "us_etf")
            or (panel.market == "us_etf" and (not panel.survivors.all() or panel.min_qvol_usd != 0))
            or (panel.market == "coin" and not name.startswith("ba4_coin_"))
            or plugin.market != panel.market or not plugin.long_only
            or mode not in plugin.supported_universe_modes or set(keys) != set(plugin.axes)
            or any(not isinstance(axes[k], list) or not axes[k]
                   or len({encode(v) for v in axes[k]}) != len(axes[k])
                   or not {encode(v) for v in axes[k]} <= {encode(v) for v in plugin.axes[k]}
                   for k in keys)):
        raise ValueError(f"invalid registered BA3 family or axes: {name}")
    missing = (set(plugin.required_fields) & set(COIN_SIGNAL_FIELDS)) - (panel.signal_fields or {}).keys()
    if panel.market == "coin" and missing:
        raise ValueError(f"registered coin snapshot missing signal fields: {sorted(missing)}")
    return plugin, keys, math.prod(len(axes[key]) for key in keys)


def registered_coin_source(panel, dates, mode):
    from ba2_loaders import CoinUniversePanel

    fields = panel.signal_fields or {}
    missing = np.full_like(panel.closes[:-1], np.nan)
    retire = tuple(int(events[0]) - 1 if len(events := np.flatnonzero(column)) else None
                   for column in panel.retire.T)
    btc = panel.symbols.index("BTCUSDT") if "BTCUSDT" in panel.symbols else -1
    return CoinUniversePanel(
        mode, panel.symbols, dates.as_unit("ms").asi8, dates,
        panel.opens, fields.get("highs", missing), fields.get("lows", missing), panel.closes,
        fields.get("volume", missing), fields.get("qvol_eff", missing), panel.settlements,
        fields.get("funding", missing), panel.tradable, panel.opens, panel.closes,
        retire, tuple(~panel.survivors), fields.get("spot_closes", missing),
        panel.eligible[:-1], btc, panel.min_qvol_usd, {"source": "BA3 prepared TRAIN"},
    )


def registered_grid(panel, families, start=0, stop=None):
    """Expand registered long-only axes and retain every planned scenario."""
    import pandas as pd

    from ba2_loaders import UsEtfUniversePanel
    from ba2_registry import make_cell_spec

    panel = panel.validate()
    dates = pd.DatetimeIndex(panel.dates, tz="UTC")
    mode = "survivor_only" if panel.survivors.all() else "with_delisted"
    if panel.market == "coin":
        source = registered_coin_source(panel, dates, mode)
    else:
        opens = pd.DataFrame(panel.opens, index=dates, columns=panel.symbols)
        closes = pd.DataFrame(panel.closes, index=dates, columns=panel.symbols)
        source = UsEtfUniversePanel(mode, panel.symbols, dates, opens, closes, opens, closes,
                                   False, {}, eligible=panel.eligible)
    for name, axes in sorted(families.items()):
        plugin, keys, total = registered_axes(panel, name, axes)
        lengths = tuple(map(len, (axes[key] for key in keys)))
        for ordinal in range(start, total if stop is None else stop):
            indexes = np.unravel_index(ordinal, lengths)
            params = {key: axes[key][i] for key, i in zip(keys, indexes)}
            for mult, lag in SCENARIOS:
                cell = make_cell_spec(market=panel.market, plugin=name, universe_mode=mode,
                    params=params, cost_mult=mult, lag=lag,
                    min_qvol_usd=panel.min_qvol_usd, delist_haircut=panel.haircut).to_dict()
                yield registered_row(panel, source, cell, plugin)


def registered_row(panel, source, cell, plugin):
    mult, lag = cell["cost_mult"], cell["lag"]
    try:
        nav, ep, diagnostics = registered_execution(panel, source, cell, diagnostics=True)
    except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
        if isinstance(exc, KeyError):
            status = "FAILED_MISSING_SYMBOL"
        else:
            status = "FAILED_EXECUTION"
        diagnostics = None
        nav = np.full((1, len(panel.dates)), np.nan)
        ep = np.zeros((4, 1, len(panel.dates)))
    else:
        status = None
    row, = records(panel, plugin.name, source.mode, [(0.,)*4], mult, lag, -1,
                   "registered", "all", nav, ep, registered=(cell, plugin))
    if status is not None:
        row["status"] = status
    else:
        row["registered_diagnostics_json"] = encode(clean(diagnostics)).decode()
    return row


def window(panel, score, start, end, columns):
    return panel.slice(start, end, columns), score[start:end][:, columns]


def evaluate(writer, dataset, family, block, fold, stage, label, scenarios, paired=False, paths=None):
    panel, score = dataset
    completed = 0
    baseline = None
    reference_groups = []
    all_columns = np.arange(len(panel.symbols))
    if paired and not panel.survivors.all():
        reference_groups.append(("with_delisted", panel, score))
        subs = all_columns[panel.survivors]
        reference_groups.append(("survivor_only", panel.slice(0, len(panel.dates), subs), score[:, subs]))
    else:
        mode = "survivor_only" if panel.survivors.all() else "with_delisted"
        reference_groups.append((mode, panel, score))
    for mult, lag in scenarios:
        rows = []
        for mode, view, signal in reference_groups:
            nav, ep = thresholds(view, signal, block, FEE[view.market]*mult, lag)
            result = records(view, family, mode, block, mult, lag, fold, stage, label, nav, ep)
            rows.append(result)
            if paths is not None and len(rows) == 1:
                paths[mult, lag] = nav, ep, result
            if baseline is None:
                baseline = (nav, ep, result)
        if len(rows) == 2:
            for full, surv in zip(*rows, strict=True):
                if full["status"] == surv["status"] == "OK":
                    flag, dn, ds, dm = survivorship(surv["metrics"], full["metrics"])
                    for row in (full, surv):
                        row.update(SURVIVORSHIP_FLAG=flag, delta_net_return=dn, delta_sharpe=ds, delta_mdd=dm)
        for result in rows:
            completed += write_rows(writer, result)
    return completed, baseline


def benchmark(panel, writer, block_size):
    axes = (range(10, 60, 5), range(15, 65, 5), (0., .02, .05, .08, .1), (0., .03))
    score = score_for(panel, "momentum")
    count = 0
    start = perf_counter()
    for block in batches(product(*axes), block_size):
        n, _ = evaluate(writer, (panel, score), "momentum", block, -1, "benchmark",
                        "all", SCENARIOS[:1])
        count += n
    return dict(cells=count, seconds=perf_counter()-start, sessions=len(panel.dates),
                symbols=len(panel.symbols), block_size=block_size)


class Surface:
    """Dense numeric selection state, with no retained per-cell records."""
    def __init__(self, axes):
        self.axes = axes
        self.positions = [{v: i for i, v in enumerate(axis)} for axis in axes]
        self.shape = tuple(map(len, axes))
        self.values = np.full((4, *self.shape), np.nan)
        self.used = np.zeros(self.shape, dtype=bool)
        self.count = 0

    def index(self, rule):
        return tuple(p[v] for p, v in zip(self.positions, rule))

    def sharpe(self, rule):
        try:
            return self.values[0][self.index(rule)]
        except KeyError:
            return np.nan

    def __len__(self):
        return self.count

    def __iter__(self):
        for idx in true_indices(self.used):
            yield tuple(a[i] for a, i in zip(self.axes, idx))


def surface_scan(writer, datasets, family, rules, fold, stage, size, axes):
    train, valid = datasets
    count = 0
    grid = Surface(axes)
    sample = []
    rng = np.random.default_rng(int(digest([family, fold, stage]), 16))
    for block in batches(rules, size):
        n, (nav, _, rows) = evaluate(writer, train, family, block, fold, stage,
                                     "inner_train_A", SCENARIOS[:1])
        count += n
        n, (_, _, confirm) = evaluate(writer, valid, family, block, fold, stage,
                                      "inner_validation_A", SCENARIOS[:1])
        count += n
        for i, (rule, row, other) in enumerate(zip(block, rows, confirm, strict=True)):
            idx = grid.index(rule)
            grid.used[idx] = True
            for j, evidence in enumerate((row, other)):
                grid.values[2*j:2*j+2][(slice(None), *idx)] = [
                    evidence["metrics"][k] for k in ("sharpe", "net_return")]
            if row["status"] == "OK" and row["metrics"]["trades"] > 0:
                priority = rng.random()
                if len(sample) < 256 or priority < sample[-1][0]:
                    sample.append((priority, returns(nav[i:i+1])[0]))
                    sample.sort(key=lambda x: x[0])
                    del sample[256:]
        grid.count += len(block)
    return count, grid, sample


def local_median(rule, fine, coarse):
    idx = fine.index(rule)
    if any(size > 1 and pos in (0, size-1) for pos, size in zip(idx, fine.shape)):
        return None
    score = fine.sharpe(rule)
    if not score > 0:
        return None
    nearby = []
    for axis, size in enumerate(fine.shape):
        if size == 1:
            continue
        for offset in (-1, 1):
            key = rule[:axis] + (fine.axes[axis][idx[axis]+offset],) + rule[axis+1:]
            v = fine.sharpe(key)
            if not np.isfinite(v):
                v = coarse.sharpe(key)
            nearby.append(v if np.isfinite(v) else -np.inf)
    if nearby and np.mean(np.asarray(nearby) >= .5*score) >= .7:
        return float(np.median(nearby))
    return None


def save_terrain(writer, family, fold, grid, median_for, stage, refs, valid_refs):
    rows = []
    best = None
    plateaus = 0
    for rule in grid:
        idx = grid.index(rule)
        median = median_for(rule, idx)
        plateau = median is not None and median > 0.
        if plateau:
            plateaus += 1
            sh, net, valid_sh, valid_net = grid.values[(slice(None), *idx)]
            if (beats(dict(sharpe=sh, net_return=net), refs)
                    and beats(dict(sharpe=valid_sh, net_return=valid_net), valid_refs)):
                choice = (-median, rule)
                best = choice if best is None else min(best, choice)
        rows.append(dict(family=family, fold=fold, stage=stage,
                         **dict(zip(AXES, rule)), sharpe=clean(grid.sharpe(rule)),
                         neighbor_median=median, plateau=plateau))
        if len(rows) == 4096:
            writer.write_table(pa.Table.from_pylist(rows, schema=writer.schema))
            rows.clear()
    if rows:
        writer.write_table(pa.Table.from_pylist(rows, schema=writer.schema))
    return best[1] if best else None, plateaus


def annual_relative(panel, score, rule):
    candidates = {"coin": ("BTCUSDT", "BTC"), "us_etf": ("SPY",), "kr": ("KS11", "069500")}
    relative = next((s for s in candidates[panel.market] if s in panel.symbols), None)
    if relative is None:
        return {}, {}
    tape = np.full_like(panel.opens, np.nan)
    i = panel.symbols.index(relative)
    start = np.flatnonzero(panel.eligible[:-2, i])
    if not len(start):
        return {}, {}
    tape[start[0]] = 0.
    tape[start[0], i] = 1.
    bench, _ = fixed_weights(panel, tape[None, :, :], FEE[panel.market], 1)
    nav, _ = thresholds(panel, score, [rule], FEE[panel.market], 1)
    observed, baseline = returns(nav)[0], returns(bench)[0]
    years = panel.dates.astype("datetime64[Y]").astype(int) + 1970
    def excess(mask):
        return float(np.prod(1+observed[mask]) - np.prod(1+baseline[mask]))

    yearly = {year: excess(years == year) for year in (2008, 2018, 2021, 2022)
              if np.any(years == year)}
    excluded = {year: excess(years != year) for year in (2008, 2021)
                if year in yearly and np.any(years != year)}
    return yearly, excluded


def infer_gate(writer, dataset, family, rule, fold, split):
    panel, score = dataset
    start, middle, end, a, b = split
    columns = np.arange(len(panel.symbols))
    shape = ((start, middle, a, "time_first_symbol_A"), (middle, end, a, "time_second_symbol_A"),
             (middle, end, b, "time_second_symbol_B"), (middle, end, columns, "time_second_full"))
    report = {}
    count = 0
    daily = None
    for lo, hi, cols, label in shape:
        view, signal = window(panel, score, lo, hi, cols)
        paths = {}
        n, (nav, _, _) = evaluate(writer, (view, signal), family, np.asarray([rule]), fold,
                                   "outer", label, SCENARIOS, paired=label == "time_second_full",
                                   paths=paths)
        count += n
        checks = {}
        for mult, lag in SCENARIOS:
            fee = FEE[view.market]*mult
            path, stat, scenario_rows = paths[mult, lag]
            ann = ANN[view.market]
            observed = scalar_metrics(path, stat, ann)
            ref = static_benchmarks(view, fee, lag, ann)
            checks[f"{mult}/{lag}"] = dict(metrics=observed, benchmarks=ref, passed=beats(observed, ref),
                static_60_40_available="static_60_40" in ref,
                survivorship_flags=[row.get("SURVIVORSHIP_FLAG") for row in scenario_rows])
        report[label] = checks
        if label == "time_second_full":
            ann = ANN[view.market]
            observed = checks["1.0/1"]["metrics"]
            with np.errstate(divide="ignore", invalid="ignore"):
                report["max_year_log_share"] = concentration(nav, view.dates)[0]
            paired_flags = [flag for check in checks.values() for flag in check["survivorship_flags"]]
            report["survivorship_pass"] = bool(paired_flags) and all(x is False for x in paired_flags)
            report["survivorship_warning"] = ("SURVIVOR_ONLY_EXPLORATORY_ONLY"
                                              if view.survivors.all() else None)
            report["annual"], report["without_event_year"] = annual_relative(panel, score, rule)
            report["requires_static_60_40"] = panel.market == "us_etf"
            report["missing_bear_years"] = [y for y in (2018, 2022) if y not in report["annual"]]
            if np.isfinite(observed["net_return"]):
                report["null_stats"] = circular_null(view, signal, rule, FEE[view.market], 1,
                                                     observed, ann, int(digest([family, fold, "null"]), 16))
                daily = returns(nav)[0]
    return count, report, daily


def walk(writer, terrain_writer, panel, axes, coarse_axes, scores, size, folds, only_fold=None):
    result = []
    count = 0
    sampled = []
    candidates = []
    n = len(panel.dates)
    boundaries = np.linspace(n//2, n, folds+1, dtype=int)
    rng = np.random.default_rng(20261207)
    groups = (rng.permutation(np.flatnonzero(panel.survivors)),
              rng.permutation(np.flatnonzero(~panel.survivors)))
    a = np.r_[groups[0][::2], groups[1][1::2]]
    b = np.r_[groups[0][1::2], groups[1][::2]]
    if len(b) == 0 or min(np.diff(boundaries).min(), boundaries[0]//2) < 8:
        raise ValueError("walk-forward requires two symbols and at least eight sessions per window")
    for family, score in scores.items():
        for fold, (middle, end) in enumerate(zip(boundaries[:-1], boundaries[1:])):
            if only_fold is not None and fold != only_fold:
                continue
            half = middle//2
            dataset = (window(panel, score, 0, half+1, a), window(panel, score, half, middle, a))
            ann = ANN[panel.market]
            refs = [static_benchmarks(view, FEE[panel.market], 1, ann) for view, _ in dataset]
            nrows, coarse, sample = surface_scan(writer, dataset, family, product(*coarse_axes),
                                                 fold, "coarse", size, coarse_axes)
            count += nrows
            sampled = sorted(sampled + sample, key=lambda x: x[0])[:256]
            shape = coarse.shape
            surface = coarse.values[0]
            adjacent, flags = terrain(surface)
            coarse_rule, coarse_count = save_terrain(terrain_writer, family, fold, coarse,
                lambda _, idx: float(adjacent[idx]) if flags[idx] else None, "coarse", *refs)
            fine_rule, fine_count, fine_length = None, 0, 0
            if coarse_count:
                nrows, fine, sample = surface_scan(writer, dataset, family,
                    fine_rules(axes, true_indices(flags), coarse_axes), fold, "fine", size, axes)
                count += nrows
                sampled = sorted(sampled + sample, key=lambda x: x[0])[:256]
                fine_rule, fine_count = save_terrain(terrain_writer, family, fold, fine,
                    lambda rule, _: local_median(rule, fine, coarse), "fine", *refs)
                fine_length = len(fine)
                del fine
            rule = fine_rule or coarse_rule
            sensitivity = {}
            for i, name in enumerate(AXES):
                levels = (np.take(surface, k, axis=i) for k in range(shape[i]))
                sensitivity[name] = [dict(value=v, median=float(np.median(level[np.isfinite(level)]))
                                          if np.isfinite(level).any() else None)
                                     for v, level in zip(coarse_axes[i], levels)]
            item = dict(family=family, fold=fold, coarse_rules=len(coarse), fine_rules=fine_length,
                        coarse_plateaus=coarse_count, fine_plateaus=fine_count,
                        rule=rule, axis_sensitivity=sensitivity)
            result.append(item)
            if rule is not None:
                nrows, gates, daily = infer_gate(writer, (panel, score), family, rule, fold,
                                               (0, middle, end, a, b))
                count += nrows
                item["gates"] = gates
                if daily is not None:
                    candidates.append((item, daily))
    sample = sampled if only_fold is not None else [series for _, series in sampled]
    return count, result, sample, candidates


def corrections(sampled, candidates, count, prior):
    common = min(map(len, sampled), default=0)
    # Cohort correlation must align dates; only equal-length earliest training windows qualify.
    sample = [x[:common] for x in sampled]
    clusters = estimate_trials(sample) if sample else 0
    estimated = min(count, max(1, math.ceil(count*clusters/max(1, len(sample)))))
    sigma = np.std([x.mean()/max(x.std(ddof=1), 1e-15) for x in sample], ddof=1) if len(sample) > 1 else 0.
    total = count + prior
    nulls = [item["gates"]["null_stats"] for item, _ in candidates]
    p = [1.0 if ns.get("null_resolution_warning", False) else max(ns["emp_p_net"], ns["emp_p_sharpe"])
         for ns in nulls]
    strict_b, strict_h = adjustments(p, total)
    exploratory_b, exploratory_h = adjustments(p, max(len(p), estimated+prior))
    for i, (item, daily) in enumerate(candidates):
        g = item["gates"]
        scenario = ("1.0/1", "2.0/1", "1.0/2")
        g["bonferroni"], g["holm"] = strict_b[i], strict_h[i]
        g["cluster_bonferroni"], g["cluster_holm"] = exploratory_b[i], exploratory_h[i]
        g["dsr"] = dsr(daily, total, sigma)
        g["cluster_dsr"] = dsr(daily, estimated+prior, sigma)
        g["time_oos_pass"] = all(g[k][scenario[0]]["passed"] for k in
                                 ("time_first_symbol_A", "time_second_symbol_A"))
        g["symbol_oos_pass"] = g["time_second_symbol_B"][scenario[0]]["passed"]
        g["benchmark_stress_pass"] = all(g["time_second_full"][s]["passed"] and
            (not g["requires_static_60_40"] or g["time_second_full"][s]["static_60_40_available"])
            for s in scenario)
        excluded = g["without_event_year"]
        g["event_year_exclusion_pass"] = bool(excluded) and all(x > 0 for x in excluded.values())
        g["concentration_pass"] = (g["max_year_log_share"] <= .7)
        g["bear_pass"] = all(g["annual"].get(y, g["annual"].get(str(y), -1)) >= 0 for y in (2018, 2022))
        g["corrected_null_pass"] = strict_b[i] <= .05 and strict_h[i] <= .05 and g["dsr"] >= .95
        g["all_pass"] = all(g[k] for k in ("time_oos_pass", "symbol_oos_pass",
            "benchmark_stress_pass", "concentration_pass", "bear_pass", "corrected_null_pass",
            "survivorship_pass", "event_year_exclusion_pass"))
    return dict(correlation_sample=len(sample), correlation_clusters=clusters,
                estimated_effective_trials=estimated, raw_trials=total,
                historical_trials=prior, daily_sharpe_dispersion=sigma)


def walk_checkpoint(writer, terrain_writer, panel, axes, coarse, scores, size, folds, fold):
    count, items, sample, candidates = walk(writer, terrain_writer, panel, axes, coarse, scores,
                                           size, folds, only_fold=fold)
    return (count, items, [(key, series.tolist()) for key, series in sample],
            [(item["family"], item["fold"], series.tolist()) for item, series in candidates])


def exhaustive_checkpoint(writer, panel, score, family, axes, size, start, stop):
    count = 0
    # Start from the checkpoint ordinal without iterating the completed product.
    lengths = tuple(map(len, axes))
    for first in range(start, stop, size):
        indexes = np.unravel_index(np.arange(first, min(stop, first + size)), lengths)
        coordinates = np.column_stack([np.asarray(axis)[index] for axis, index in zip(axes, indexes)])
        n, _ = evaluate(writer, (panel, score), family, coordinates, -1,
                        "exhaustive", "all", SCENARIOS, paired=True)
        count += n
    return count


def registered_checkpoint(writer, panel, name, grid, size, start, stop):
    count = 0
    rows = registered_grid(panel, {name: grid}, start, stop)
    while block := list(islice(rows, size)):
        count += write_rows(writer, block)
    return count


def phase_plan(panel, config, axes, coarse, scores, size, folds, smoke):
    from functools import partial

    def walk_phase(writer, terrain, family, score, fold):
        return walk_checkpoint(writer, terrain, panel, axes, coarse, {family: score}, size, folds, fold)

    def exhaustive_phase(writer, _, family, score, start, stop):
        return exhaustive_checkpoint(writer, panel, score, family, axes, size, start, stop)

    def registered_phase(writer, _, name, grid, start, stop):
        return registered_checkpoint(writer, panel, name, grid, size, start, stop)

    for family, score in scores.items():
        for fold in range(folds):
            yield "walk", partial(walk_phase, family=family, score=score, fold=fold)
    if config.get("exhaustive", smoke):
        cells = math.prod(map(len, axes)) if axes else 0
        chunk = 65_536
        for family, score in scores.items():
            for start in range(0, cells, chunk):
                yield "exhaustive", partial(exhaustive_phase, family=family, score=score,
                                            start=start, stop=min(start + chunk, cells))
    for name, grid in sorted(config.get("registered_families", {}).items()):
        cells = registered_axes(panel, name, grid)[2]
        chunk = 64
        for start in range(0, cells, chunk):
            yield "registered", partial(registered_phase, name=name, grid=grid,
                                            start=start, stop=min(start + chunk, cells))
    if smoke:
        def control_phase(writer, _):
            n, result, _ = infer_gate(writer, (panel, scores["momentum"]),
                "momentum", (45., 30., 0., 0.), -2,
                (0, 61, 121, np.arange(4), np.arange(4, 8)))
            return n, result

        yield "control", control_phase
        def benchmark_phase(writer, _):
            result = benchmark(synthetic(days=1095, n=54), writer, size)
            del result["seconds"]
            return result

        yield "benchmark", benchmark_phase


def summarize_phases(checkpoints, plan, config):
    count, exhaustive, registered_count = 0, 0, 0
    walk_results, sample, candidate_rows = [], [], []
    control, bench = None, None
    for kind, compute in plan:
        result = checkpoints.phase(compute)
        if kind == "walk":
            n, items, draws, candidates = result
            count += n
            walk_results.extend(items)
            sample = sorted(sample + draws, key=lambda pair: pair[0])[:256]
            candidate_rows.extend(candidates)
        elif kind == "exhaustive":
            exhaustive += result
        elif kind == "registered":
            registered_count += result
        elif kind == "control":
            n, control = result
            count += n
        elif kind == "benchmark":
            bench = result
            count += bench["cells"]
    count += exhaustive + registered_count
    lookup = {(item["family"], item["fold"]): item for item in walk_results}
    candidates = [(lookup[family, fold], np.asarray(series)) for family, fold, series in candidate_rows]
    corrected = corrections([np.asarray(series) for _, series in sample], candidates, count,
                            config.get("prior_trials", 0))
    return dict(cells_counted_in_denominator=count, exhaustive_cells=exhaustive,
                registered_cells=registered_count, walkforward=walk_results,
                multiplicity=corrected, smoke_benchmark=bench, smoke_gate_control=control)


def import_independent_phases(out, plan, identity, count):
    """Detach the validated shard links before publishing a merged manifest."""
    import_phases(out, plan, identity, count)
    for pattern in ("ba3_cells_*.parquet", "ba3_terrain_*.parquet"):
        for path in out.glob(pattern):
            path = require_within_trading_data(path)
            if path.stat().st_nlink < 2:
                continue
            with NamedTemporaryFile(dir=out, prefix="ba3_merge_", delete=False) as handle:
                pending = Path(handle.name)
                try:
                    with path.open("rb") as source:
                        shutil.copyfileobj(source, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                    pending.replace(path)
                finally:
                    pending.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="new ba3_ directory below trading_data")
    parser.add_argument("--config", help="guarded JSON configuration for TRAIN-only NPZ")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--shard", type=shard_spec, metavar="I/N")
    parser.add_argument("--merge", type=int, metavar="N")
    # z3-cli-start
    parser.add_argument("--engine", choices=("legacy", "kernel"), default="legacy")
    # z3-cli-end
    args = parser.parse_args(argv)
    if (args.merge is not None and args.merge < 1) or (args.shard and args.merge is not None):
        parser.error("choose one shard or a positive merge count")
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    out = require_within_trading_data(Path(args.out))
    if not out.name.startswith("ba3_") or out == root:
        parser.error("--out must name a new ba3_ directory")
    if args.smoke == bool(args.config):
        parser.error("choose exactly one of --smoke and --config")
    if shutil.disk_usage(root).free < 40*1024**3:
        raise RuntimeError("less than 40 GiB free")
    if args.smoke:
        panel = synthetic()
        config = dict(axes=dict(entry=[30, 40, 50, 60, 70], exit=[20, 30, 40, 50, 60],
                                tp=[0, .025, .05], sl=[0, .01, .02, .03, .05]),
                      coarse_stride=2, families=list(SCORES), folds=2, block_size=128)
    else:
        with require_within_trading_data(Path(args.config)).open(encoding="utf-8") as f:
            config = json.load(f)
        calendar_sha = approved_calendar(config)
        haircut_raw = config.get("delist_haircut", 0)
        qvol_raw = config.get("min_qvol_usd", 0)
        if isinstance(haircut_raw, bool) or isinstance(qvol_raw, bool):
            raise ValueError("delist_haircut and min_qvol_usd must be numeric, not bool")
        panel = load_panel(Path(config["train_npz"]), config["market"],
                           float(haircut_raw), float(qvol_raw),
                           config["train_end"], config["train_npz_sha256"],
                           calendar_sha)
    registered = config.get("registered_families", {})
    axes = checked_axes(config["axes"]) if "axes" in config else ()
    if not isinstance(registered, dict) or (not axes and not registered):
        raise ValueError("provide threshold axes or registered_families")
    stride = config.get("coarse_stride", 2)
    size = config.get("block_size", 128)
    folds = config.get("folds", 2)
    prior = config.get("prior_trials", 0)
    names = tuple(config.get("families", SCORES if axes else ()))
    catalog = SCORES | config.get("score_specs", {})
    families = {name: catalog[name] for name in names}
    if (any(type(v) is not int for v in (stride, size, folds, prior))
            or min(stride, size, folds) < 1 or prior < 0 or bool(names) != bool(axes)
            or len(names) != len(families)
            or any(type(lb) is not int or not 1 <= lb < len(panel.dates) or type(sign) not in (int, float) or sign not in (-1, 1)
                   for lb, sign in families.values())
            or any(name in SCORES for name in config.get("score_specs", {}))):
        raise ValueError("invalid stride, block size, folds, denominator or family list")
    coarse = tuple(tuple(sorted(set(a[::stride]) | {a[-1]})) for a in axes)
    scores = {family: score_for(panel, family, spec) for family, spec in families.items()}
    terrain_schema = pa.schema([("family", pa.string()), ("fold", pa.int16()),
        ("stage", pa.string()),
        *((a, pa.float64()) for a in AXES), ("sharpe", pa.float64()),
        ("neighbor_median", pa.float64()), ("plateau", pa.bool_())])
    files = [HERE / name for name in ("ba3_run.py", "ba3_analysis.py", "ba3_engine.py", "FX3_checkpoint.py",
                                      "ba2_registry.py", "ba2_loaders.py", "ba2_adapters.py",
                                      "ba2_plugins_us.py", "ba2_eval.py", "FX5_shards.py")]
    if any(name.startswith("ba4_") for name in registered):
        files += [HERE / name for name in ("ba4_registry.py", "ba4_signals.py")]
    # z3-cli-start
    from z3_cli import legacy_source, run_ba3
    if args.engine == "kernel":
        return run_ba3(parser, args, out, panel, config, axes, scores, size)
    # z3-cli-end
    identity = dict(config=config, smoke=args.smoke,
                    calendar_sha256=None if args.smoke else calendar_sha,
                    source={file.name: hashlib.sha256(legacy_source(file)).hexdigest() for file in files},  # z3-cli-original:                     source={file.name: hashlib.sha256(file.read_bytes()).hexdigest() for file in files},
                    numpy=np.__version__, arrow=pa.__version__, machine=platform.machine())
    plan = list(phase_plan(panel, config, axes, coarse, scores, size, folds, args.smoke))

    def checkpoints_at(directory):
        return Checkpoints(directory,
            lambda name: PartWriter(directory, name, ROW, replay=True),
            lambda name: PartWriter(directory, name, terrain_schema, replay=True), clean)

    if args.shard:
        index, count = args.shard
        part = shard_dir(out, index, count)
        part.parent.mkdir(exist_ok=True)
        with run_lock(part, identity):
            produce(checkpoints_at(part), plan, index, count)
            marker = require_within_trading_data(part / "ba3_partial.json")
            payload = dict(identity=identity, index=index, count=count,
                           phases=list(range(index, len(plan), count)))
            if not marker.exists():
                atomic_json(marker, payload)
            elif json.loads(marker.read_bytes()) != payload:
                raise ValueError("BA3 partial identity mismatch")
        print(marker)
        return

    with run_lock(out, identity):
        finished = require_within_trading_data(out / "ba3_run.json")
        if finished.exists():
            manifest = json.loads(finished.read_bytes())
            validate_artifacts(out, manifest["artifacts"])
        else:
            if args.merge is not None:
                import_independent_phases(out, plan, identity, args.merge)
            checkpoints = checkpoints_at(out)
            manifest = summarize_phases(checkpoints, plan, config)
            artifacts = checkpoints.artifacts
            reconcile_rows(out, artifacts, manifest["cells_counted_in_denominator"])
            manifest.update(scope_label="SYNTHETIC_SMOKE" if args.smoke else "TRAIN_ONLY_NOT_G",
                            market=panel.market, train_cutoff=str(panel.dates[-1]),
                            machine=platform.machine(), artifacts=artifacts, config=config)
            atomic_json(finished, clean(manifest))
        print(finished, manifest["cells_counted_in_denominator"])


if __name__ == "__main__":
    main()
