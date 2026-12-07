"""Single-instance BA3 driver. See REPORT_BA3_20261207.md for the input contract."""
import argparse
from contextlib import ExitStack
import hashlib
from itertools import islice, product
import json
import math
import os
from pathlib import Path
import platform
import shutil
import sys
from time import perf_counter

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ba3_analysis import (adjustments, beats, circular_null, concentration, dsr,
                          estimate_trials, fine_rules, scalar_metrics,
                          static_benchmarks, survivorship, terrain)
from ba3_engine import AXES, FEE, Panel, metrics, returns, thresholds, validate_dates

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import create_exclusive_data_file, require_trading_data_dir, require_within_trading_data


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
    ("market", pa.string()), ("plugin", pa.string()), ("family_id", pa.string()),
    ("category", pa.string()), ("universe_mode", pa.string()), ("scope_label", pa.string()),
    ("g_eligible", pa.bool_()), ("survivorship_warning", pa.string()),
    ("params", pa.struct([(axis, pa.float64()) for axis in AXES])),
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


def load_panel(path, market, haircut, min_qvol_usd):
    path = require_within_trading_data(path)
    with np.load(path, allow_pickle=False) as raw:
        dates = validate_dates(raw["dates"], market)
        return Panel(market, dates, tuple(raw["symbols"].tolist()),
                     raw["opens"].astype(float), raw["closes"].astype(float),
                     raw["settlements"].astype(float), raw["tradable"].astype(bool),
                     raw["eligible"].astype(bool), raw["retire"].astype(bool),
                     raw["survivors"].astype(bool), haircut, min_qvol_usd).validate()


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


def records(panel, family, mode, block, mult, lag, fold, stage, window, nav, ep):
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
        payload = dict(pair, universe_mode=mode)
        row = dict(payload, cell_id=digest(payload), pair_key=digest(pair),
                   family_id="BA3_"+family, category=family, scope_label="TRAIN_ONLY_NOT_G",
                   g_eligible=False, fee_bps=FEE[panel.market]*mult*1e4,
                   fold=fold, stage=stage, window=window, start=panel.dates[0].item(),
                   end=panel.dates[-1].item(), counts_in_denominator=True)
        row["metrics"] = {k: v[i].item() for k, v in main.items()}
        row["annual"] = [{"year": int(y), "metrics": {k: v[i].item() for k, v in stat.items()}}
                         for y, stat in annual.items()]
        row["max_year_log_share"] = share[i].item()
        row["status"] = "OK" if np.isfinite(main["net_return"][i]) else "FAILED_NAV"
        if mode == "survivor_only":
            row["survivorship_warning"] = "SURVIVOR_ONLY_EXPLORATORY_ONLY"
        if int(row["cell_id"], 16) % 1000 == 0 and row["status"] == "OK":
            row["daily_returns"] = tail[i].astype(np.float32).tolist()
        rows.append(clean(row))
    return rows


def write_rows(writer, rows):
    writer.write_table(pa.Table.from_pylist(rows, schema=ROW))
    return len(rows)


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
                paths[mult, lag] = nav, ep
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


def surface_scan(writer, datasets, family, rules, fold, stage, size):
    train, valid = datasets
    count = 0
    grid = {}
    rng = np.random.default_rng(723)
    sample = []
    for block in batches(rules, size):
        n, (nav, _, rows) = evaluate(writer, train, family, block, fold, stage,
                                     "inner_train_A", SCENARIOS[:1])
        count += n
        n, (_, _, confirm) = evaluate(writer, valid, family, block, fold, stage,
                                      "inner_validation_A", SCENARIOS[:1])
        count += n
        daily = returns(nav)
        for i, (rule, row, other) in enumerate(zip(block, rows, confirm, strict=True)):
            key = tuple(rule)
            grid[key] = (row["metrics"], other["metrics"], row["cell_id"])
            if row["status"] == "OK":
                sample.append((rng.random(), daily[i].copy()))
        sample = sorted(sample, key=lambda x: x[0])[:128]
    return count, grid, [series for _, series in sample]


def local_median(rule, grid, axes, positions):
    near = []
    for a, value in enumerate(rule):
        idx = positions[a][value]
        for j in (idx-1, idx+1):
            if 0 <= j < len(axes[a]):
                key = rule[:a] + (axes[a][j],) + rule[a+1:]
                near.append(grid[key][0]["sharpe"] if key in grid else None)
    score = grid[rule][0]["sharpe"]
    if score is None or score <= 0 or not near:
        return None
    if any(len(axes[a]) > 1 and positions[a][v] in (0, len(axes[a])-1)
           for a, v in enumerate(rule)):
        return None
    adjacent = np.array([x if x is not None else -np.inf for x in near])
    if np.mean(adjacent >= .5*score) < .7:
        return None
    median = float(np.median(adjacent))
    return median if median > 0 else None


def select_rule(grid, medians, refs, valid_refs):
    passing = []
    for rule, median in medians.items():
        train, valid, _ = grid[rule]
        if (median is not None and train["net_return"] is not None and valid["net_return"] is not None
                and beats(train, refs) and beats(valid, valid_refs)):
            passing.append((-median, rule))
    return min(passing)[1] if passing else None


def save_terrain(writer, family, fold, grid, medians, stage):
    rows = []
    for rule, (m, _, cell_id) in grid.items():
        rows.append(dict(family=family, fold=fold, stage=stage, cell_id=cell_id,
                         **dict(zip(AXES, rule)), sharpe=m["sharpe"],
                         neighbor_median=medians.get(rule), plateau=rule in medians))
        if len(rows) == 4096:
            writer.write_table(pa.Table.from_pylist(rows, schema=writer.schema))
            rows.clear()
    if rows:
        writer.write_table(pa.Table.from_pylist(rows, schema=writer.schema))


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
            path, stat = paths[mult, lag]
            ann = ANN[view.market]
            observed = scalar_metrics(path, stat, ann)
            ref = static_benchmarks(view, fee, lag, ann)
            checks[f"{mult}/{lag}"] = dict(metrics=observed, benchmarks=ref, passed=beats(observed, ref))
        report[label] = checks
        if label == "time_second_full":
            ann = ANN[view.market]
            observed = checks["1.0/1"]["metrics"]
            with np.errstate(divide="ignore", invalid="ignore"):
                report["max_year_log_share"] = concentration(nav, view.dates)[0]
            report["annual"] = {}
            relative = "BTCUSDT" if view.market == "coin" else ("SPY" if view.market == "us_etf" else "KS11")
            if relative in view.symbols:
                i = view.symbols.index(relative)
                tape = np.zeros_like(view.opens)
                tape[:, i] = view.eligible[:, i]
                from ba3_engine import fixed_weights
                bench, _ = fixed_weights(view, tape[None, :, :], FEE[view.market], 1)
                for year in (2008, 2018, 2021, 2022):
                    mask = view.dates.astype("datetime64[Y]").astype(int) + 1970 == year
                    if mask.any():
                        report["annual"][year] = float(np.prod(1+returns(nav)[0, mask])
                                                       - np.prod(1+returns(bench)[0, mask]))
            if np.isfinite(observed["net_return"]):
                report["null_stats"] = circular_null(view, signal, rule, FEE[view.market], 1,
                                                     observed, ann, 20261207+fold)
                daily = returns(nav)[0]
    return count, report, daily


def walk(writer, terrain_writer, panel, axes, coarse_axes, scores, size, folds):
    result = []
    count = 0
    sampled = []
    candidates = []
    n = len(panel.dates)
    boundaries = np.linspace(n//2, n, folds+1, dtype=int)
    columns = np.random.default_rng(20261207).permutation(len(panel.symbols))
    a, b = np.array_split(columns, 2)
    if len(b) == 0 or min(np.diff(boundaries).min(), boundaries[0]//2) < 8:
        raise ValueError("walk-forward requires two symbols and at least eight sessions per window")
    for family, score in scores.items():
        for fold, (middle, end) in enumerate(zip(boundaries[:-1], boundaries[1:])):
            half = middle//2
            dataset = (window(panel, score, 0, half+1, a), window(panel, score, half, middle, a))
            ann = ANN[panel.market]
            refs = [static_benchmarks(view, FEE[panel.market], 1, ann) for view, _ in dataset]
            nrows, coarse, sample = surface_scan(writer, dataset, family, product(*coarse_axes),
                                                 fold, "coarse", size)
            count += nrows
            sampled.extend(sample)
            shape = tuple(map(len, coarse_axes))
            surface = np.array([m[0]["sharpe"] for m in coarse.values()], dtype=float).reshape(shape)
            adjacent, flags = terrain(surface)
            coarse_med = {tuple(coarse_axes[i][p] for i, p in enumerate(index)): adjacent[index]
                          for index in np.ndindex(shape) if flags[index]}
            save_terrain(terrain_writer, family, fold, coarse, coarse_med, "coarse")
            nrows, fine, sample = surface_scan(writer, dataset, family,
                fine_rules(axes, np.argwhere(flags), coarse_axes), fold, "fine", size)
            count += nrows
            sampled.extend(sample)
            grid = coarse | fine
            positions = [{v: i for i, v in enumerate(axis)} for axis in axes]
            fine_med = {rule: median for rule in fine
                        if (median := local_median(rule, grid, axes, positions)) is not None}
            save_terrain(terrain_writer, family, fold, fine, fine_med, "fine")
            rule = select_rule(fine, fine_med, *refs) or select_rule(coarse, coarse_med, *refs)
            sensitivity = {}
            for i, name in enumerate(AXES):
                levels = [np.take(surface, k, axis=i) for k in range(shape[i])]
                sensitivity[name] = [dict(value=v, median=float(np.median(level[np.isfinite(level)]))
                                          if np.isfinite(level).any() else None)
                                     for v, level in zip(coarse_axes[i], levels)]
            item = dict(family=family, fold=fold, coarse_rules=len(coarse), fine_rules=len(fine),
                        coarse_plateaus=int(flags.sum()), fine_plateaus=len(fine_med),
                        rule=rule, axis_sensitivity=sensitivity)
            result.append(item)
            if rule is not None:
                nrows, gates, daily = infer_gate(writer, (panel, score), family, rule, fold,
                                               (0, middle, end, a, b))
                count += nrows
                item["gates"] = gates
                if daily is not None:
                    candidates.append((item, daily))
    return count, result, sampled, candidates


def corrections(sampled, candidates, count, prior):
    common = min(map(len, sampled), default=0)
    # Cohort correlation must align dates; only equal-length earliest training windows qualify.
    sample = [x for x in sampled if len(x) == common][:256]
    clusters = estimate_trials(sample) if sample else 0
    estimated = min(count, max(1, math.ceil(count*clusters/max(1, len(sample)))))
    sigma = np.std([x.mean()/max(x.std(ddof=1), 1e-15) for x in sample], ddof=1) if len(sample) > 1 else 0.
    total = count + prior
    p = [max(item["gates"]["null_stats"]["emp_p_"+k] for k in ("net", "sharpe")) for item, _ in candidates]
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
        g["benchmark_stress_pass"] = all(g["time_second_full"][s]["passed"] for s in scenario)
        g["concentration_pass"] = (g["max_year_log_share"] <= .7)
        g["bear_pass"] = all(g["annual"].get(y, -1) >= 0 for y in (2018, 2022))
        g["corrected_null_pass"] = strict_b[i] <= .05 and strict_h[i] <= .05 and g["dsr"] >= .95
        g["all_pass"] = all(g[k] for k in ("time_oos_pass", "symbol_oos_pass",
            "benchmark_stress_pass", "concentration_pass", "bear_pass", "corrected_null_pass"))
    return dict(correlation_sample=len(sample), correlation_clusters=clusters,
                estimated_effective_trials=estimated, raw_trials=total,
                historical_trials=prior, daily_sharpe_dispersion=sigma)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="new ba3_ directory below trading_data")
    parser.add_argument("--config", help="guarded JSON configuration for TRAIN-only NPZ")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args(argv)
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
        panel = load_panel(Path(config["train_npz"]), config["market"],
                           float(config.get("delist_haircut", 0)), float(config.get("min_qvol_usd", 0)))
    axes = checked_axes(config["axes"])
    stride = int(config.get("coarse_stride", 2))
    size = int(config.get("block_size", 128))
    folds = int(config.get("folds", 2))
    prior = int(config.get("prior_trials", 0))
    names = tuple(config.get("families", SCORES))
    catalog = SCORES | config.get("score_specs", {})
    families = {name: catalog[name] for name in names}
    if (min(stride, size, folds) < 1 or prior < 0 or not names
            or len(names) != len(families)
            or any(type(lb) is not int or not 1 <= lb < len(panel.dates) or sign not in (-1, 1)
                   for lb, sign in families.values())
            or any(name in SCORES for name in config.get("score_specs", {}))):
        raise ValueError("invalid stride, block size, folds, denominator or family list")
    coarse = tuple(tuple(sorted(set(a[::stride]) | {a[-1]})) for a in axes)
    scores = {family: score_for(panel, family, spec) for family, spec in families.items()}
    terrain_schema = pa.schema([("family", pa.string()), ("fold", pa.int16()),
        ("stage", pa.string()), ("cell_id", pa.string()),
        *((a, pa.float64()) for a in AXES), ("sharpe", pa.float64()),
        ("neighbor_median", pa.float64()), ("plateau", pa.bool_())])
    out.mkdir(exist_ok=False)
    start = perf_counter()
    with ExitStack() as stack:
        writers = []
        for name, schema in (("ba3_cells.parquet", ROW), ("ba3_terrain.parquet", terrain_schema)):
            fd = create_exclusive_data_file(out / name)
            handle = stack.enter_context(os.fdopen(fd, "wb"))
            writers.append(stack.enter_context(pq.ParquetWriter(handle, schema, compression="zstd")))
        writer, terrain_writer = writers
        count, walk_results, sample, candidates = walk(
            writer, terrain_writer, panel, axes, coarse, scores, size, folds)
        exhaustive = 0
        if config.get("exhaustive", args.smoke):
            for family, score in scores.items():
                for block in batches(product(*axes), size):
                    if shutil.disk_usage(root).free < 40*1024**3:
                        raise RuntimeError("less than 40 GiB free")
                    n, _ = evaluate(writer, (panel, score), family, block, -1, "exhaustive",
                                    "all", SCENARIOS, paired=True)
                    exhaustive += n
        control = None
        if args.smoke:
            n, control, _ = infer_gate(writer, (panel, scores["momentum"]),
                "momentum", (45., 30., 0., 0.), -2,
                (0, 61, 121, np.arange(4), np.arange(4, 8)))
            count += n
        bench = benchmark(synthetic(days=1095, n=54), writer, size) if args.smoke else None
    count += exhaustive + (bench["cells"] if bench else 0)
    if pq.ParquetFile(out / "ba3_cells.parquet").metadata.num_rows != count:
        raise RuntimeError("Parquet row count differs from trial denominator")
    corrected = corrections(sample, candidates, count, prior)
    artifacts = {}
    for name in ("ba3_cells.parquet", "ba3_terrain.parquet"):
        path = require_within_trading_data(out / name)
        with path.open("rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        artifacts[name] = dict(sha256=sha, bytes=path.stat().st_size,
                               rows=pq.ParquetFile(path).metadata.num_rows)
    manifest = dict(scope_label="SYNTHETIC_SMOKE" if args.smoke else "TRAIN_ONLY_NOT_G",
                    market=panel.market, train_cutoff=str(validate_dates(panel.dates, panel.market)[-1]),
                    cells_counted_in_denominator=count, exhaustive_cells=exhaustive,
                    walkforward=walk_results, multiplicity=corrected, smoke_benchmark=bench,
                    smoke_gate_control=control,
                    seconds=perf_counter()-start, machine=platform.machine(),
                    artifacts=artifacts, config=config)
    with os.fdopen(create_exclusive_data_file(out / "ba3_run.json"), "wb") as f:
        f.write(encode(clean(manifest)) + b"\n")
    print(out / "ba3_run.json", count)


if __name__ == "__main__":
    main()
