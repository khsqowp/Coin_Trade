"""KR1b TRAIN runner. Outputs aggregate results without writing input rows."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil

from KR1_audit import create_exclusive_data_file, require_trading_data_dir
from KR1b_panel import CUTOFF, FACTORS, THRESHOLDS, factor_values, load, marks, np, pd, require_within_trading_data
from KR1b_engine import schedule, simulate, targets

FREQUENCIES = ("W-FRI", "M")
NULL_DRAWS = 1000
RANDOM_DRAWS = 200
CELLS = len(FACTORS) * len(FREQUENCIES) * 16
# Six factor runs completed on the abandoned first pass. Reserve the full
# ten-cell block of the interrupted seventh factor as well.
ABORTED_CELLS = 70
DENOMINATOR = CELLS + ABORTED_CELLS


def summary(ret):
    if not ret.size:
        raise ValueError("Empty return distribution")
    vol = ret.std(axis=0)
    nav = np.cumprod(1 + ret, axis=0)
    peak = np.maximum.accumulate(np.maximum(nav, 1), axis=0)
    result = dict(net=nav[-1] - 1, sharpe=np.divide(ret.mean(axis=0) * np.sqrt(252), vol,
                                                   out=np.zeros_like(vol), where=vol > 0),
                  drawdown=(1 - nav / peak).max(axis=0))
    return {key: float(value) for key, value in result.items()} if ret.ndim == 1 else result


def passes(stat, ew, kospi=None):
    return all(stat[k] > bench[k] for bench in (ew, kospi) if bench is not None
               for k in ("net", "sharpe"))


def timing(panel, market, start, stop, fill, book, actual, rng):
    # Calculate each distinct random displacement once, retaining draw multiplicities.
    draws = rng.integers(1, len(book), size=NULL_DRAWS)
    offsets, ids = np.unique(draws, return_inverse=True)
    null_ret, _ = simulate(panel, market, start, stop, fill, book, offsets)
    null = summary(null_ret)
    result = dict(draws=NULL_DRAWS, unique_offsets=len(offsets), possible_offsets=len(book)-1)
    for stat in ("net", "sharpe"):
        exceed = (null[stat] >= actual[stat])
        result[f"p_{stat}"] = (1 + int(exceed[ids].sum())) / (NULL_DRAWS + 1)
        result[f"p95_{stat}"] = float(np.quantile(null[stat][ids], .95))
    return result


def random_entries(panel, market, start, stop, signal, fill, book, actual, rng):
    random_book = np.full((len(book), RANDOM_DRAWS, max(map(len, book))), -1, dtype=np.int32)
    for i, (day, selected) in enumerate(zip(signal, book, strict=True)):
        size = len(selected)
        if size:
            eligible = np.flatnonzero(market[3][day])
            keys = rng.random((RANDOM_DRAWS, len(eligible)))
            picked = np.argpartition(keys, size - 1, axis=1)[:, :size]
            random_book[i, :, :size] = eligible[picked]
    randomized, _ = simulate(panel, market, start, stop, fill, random_book, np.zeros(RANDOM_DRAWS, int))
    null = summary(randomized)
    return dict(draws=RANDOM_DRAWS, **{f"p_{k}": (1 + int((null[k] >= actual[k]).sum())) / (1 + RANDOM_DRAWS)
                                      for k in ("net", "sharpe")})


def concentration(ret, ew, dates):
    with np.errstate(divide="ignore"):
        excess = np.log1p(ret) - np.log1p(ew)
    def shares(periods):
        blocks = pd.Series(excess).groupby(periods).sum()
        positive = blocks.clip(lower=0)
        total = positive.sum()
        if not np.isfinite(total) or total <= 0:
            return None
        return float(positive.max() / total)
    annual = shares(dates.year)
    semiannual = shares(dates.year * 2 + (dates.month > 6))
    return dict(year=annual, half_year=semiannual)


def evaluate(panel):
    dates = panel.dates
    main = dates.searchsorted("2010-01-01")
    middle = main + (len(dates) - main) // 2
    end = len(dates)
    slices = dict(main=(main, end), early=(0, main), first=(main, middle), second=(middle, end))
    all_codes = np.ones(len(panel.codes), bool)
    rng = np.random.default_rng(61206)
    rank = rng.permutation(len(panel.codes))
    halves = [rank % 2 == i for i in range(2)]
    kospi = panel.kospi.pct_change(fill_method=None).to_numpy(copy=True)
    kospi[main] = 0  # Index starts in 2010, so no preceding index close exists.
    if not np.isfinite(kospi[main:]).all():
        raise ValueError("KS11 requires a contiguous 2010–2018 benchmark")
    kospi_stats = {era: summary(kospi[start:stop]) for era, (start, stop) in slices.items() if era != "early"}
    rows = {}
    event_counts = {}
    benchmarks = {}
    for threshold in THRESHOLDS:
        market = marks(panel, threshold)
        over, intra, _, eligible, event = market
        event_counts[threshold] = int(event.sum())
        configs = {name: ("main", 1., 0, all_codes, loss) for name, loss in
                   (("last_close", 0.), ("distress_50", .5), ("distress_100", 1.))}
        if threshold == "limit":
            configs.update(cost_2x=("main", 2., 0, all_codes, 1.),
                           delay_1=("main", 1., 1, all_codes, 1.),
                           first=("first", 1., 0, all_codes, 1.),
                           second=("second", 1., 0, all_codes, 1.),
                           early=("early", 1., 0, all_codes, 1.),
                           half_a=("main", 1., 0, halves[0], 1.),
                           half_b=("main", 1., 0, halves[1], 1.))
        for freq in FREQUENCIES:
            run_specs = {}
            for label, (era, cost, delay, universe, loss) in configs.items():
                start, stop = slices[era]
                signal, fill = schedule(dates, start, stop, freq, delay)
                if era == "early":
                    # 63 observed exchange sessions before early allocations.
                    keep = signal >= 63
                    signal, fill = signal[keep], fill[keep]
                run_specs[label] = (era, cost, universe, loss, start, stop, signal, fill)
            signals = np.unique(np.concatenate([spec[-2] for spec in run_specs.values()]))
            score_idx = {label: np.searchsorted(signals, spec[-2]) for label, spec in run_specs.items()}
            ew_runs = {}
            for label, (era, cost, universe, loss, start, stop, signal, fill) in run_specs.items():
                ew_book = targets(np.zeros(eligible[signal].shape, "f"), eligible[signal], universe, equal=True)
                ew_ret, audit = simulate(panel, market, start, stop, fill, ew_book, np.zeros(1, int), loss, cost)
                ew_runs[label] = ew_ret[:, 0]
                benchmarks[f"{freq}/{threshold}/{label}"] = dict(**summary(ew_ret[:, 0]), execution=audit)
            for factor, scores in factor_values(panel, over, intra, event, signals):
                row = rows.setdefault(f"{freq}/{factor}", {})
                for label, (era, cost, universe, loss, start, stop, signal, fill) in run_specs.items():
                    book = targets(scores[score_idx[label]], eligible[signal], universe)
                    ret, audit = simulate(panel, market, start, stop, fill, book, np.zeros(1, int), loss, cost)
                    ret = ret[:, 0]
                    stat = summary(ret)
                    ew = ew_runs[label]
                    bench = summary(ew)
                    cell = dict(**stat, ew=bench, kospi=kospi_stats.get(era),
                                beats_benchmarks=passes(stat, bench, kospi_stats.get(era)),
                                execution=audit, nonempty_signals=sum(bool(len(a)) for a in book),
                                scheduled_signals=len(book))
                    years = dates[start:stop].year
                    if threshold == "limit" and label in ("distress_100", "early"):
                        cell["concentration"] = concentration(ret, ew, dates[start:stop])
                        cell["yearly"] = {str(y): dict(strategy=summary(ret[years == y])["net"],
                                                       equal_weight=summary(ew[years == y])["net"],
                                                       kospi=(summary(kospi[start:stop][years == y])["net"]
                                                              if era != "early" else None))
                                          for y in np.unique(years)}
                    if threshold == "limit" and label == "early":
                        keep = years != 2008
                        cell["beats_without_2008"] = passes(summary(ret[keep]), summary(ew[keep]))
                    if threshold == "limit" and label == "distress_100":
                        cell["timing"] = timing(panel, market, start, stop, fill, book, stat, rng)
                        cell["random_entries"] = random_entries(panel, market, start, stop, signal,
                                                                fill, book, stat, rng)
                    json.dumps(cell, allow_nan=False)
                    row[f"{threshold}/{label}"] = cell
                print(freq, threshold, factor, flush=True)
        del market, over, intra, eligible, event
    return finalize(panel, rows, benchmarks, event_counts, slices)


def finalize(panel, rows, benchmarks, events, slices):
    for variants in rows.values():
        base = variants["limit/distress_100"]
        p = max(base["timing"]["p_net"], base["timing"]["p_sharpe"])
        def beat(*labels):
            return all(variants[label]["beats_benchmarks"] for label in labels)
        gates = dict(base=beat("limit/last_close"), terminal=beat("limit/distress_50", "limit/distress_100"),
                     thresholds=beat(*(f"{t}/{s}" for t in THRESHOLDS[1:] for s in
                                       ("last_close", "distress_50", "distress_100"))),
                     cost_2x=beat("limit/cost_2x"), delay=beat("limit/delay_1"),
                     halves=beat("limit/half_a", "limit/half_b"), train_eras=beat("limit/first", "limit/second"),
                     early=beat("limit/early"), without_2008=variants["limit/early"]["beats_without_2008"],
                     bear_2018=base["yearly"]["2018"]["strategy"] >= max(base["yearly"]["2018"]["kospi"],
                                                                       base["yearly"]["2018"]["equal_weight"]),
                     concentration=all(v is not None and v <= .70 for v in base["concentration"].values()),
                     timing_5pct=p <= .05, random_entry_5pct=max(base["random_entries"]["p_net"],
                                                                base["random_entries"]["p_sharpe"]) <= .05,
                     bonferroni_local=p <= .05 / DENOMINATOR)
        variants["gates"] = {k: bool(v) for k, v in gates.items()}
    actual = sum(len(v)-1 for v in rows.values())
    if actual != CELLS:
        raise ValueError(f"Unexpected cell accounting {actual} != {CELLS}")
    return dict(status="TRAIN_ONLY_NOT_G", train_cutoff=str(CUTOFF.date()), cells_counted_in_denominator=DENOMINATOR,
                completed_cells=actual, abandoned_attempt_cells=ABORTED_CELLS,
                rules=len(rows), null_draws_per_rule=NULL_DRAWS, random_entry_draws_per_rule=RANDOM_DRAWS, audit=panel.audit, event_counts=events,
                ranges={k: [str(panel.dates[a].date()), str(panel.dates[b-1].date())] for k, (a, b) in slices.items()},
                gate_counts={g: sum(v["gates"][g] for v in rows.values()) for g in next(iter(rows.values()))["gates"]},
                all_gate_pass=sum(all(v["gates"].values()) for v in rows.values()),
                benchmarks=benchmarks, results=rows)


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    target = require_within_trading_data(args.out)
    if target.exists() or not target.parent.is_dir():
        raise ValueError("Output must be new and its parent must exist")
    if shutil.disk_usage(root).free < 40_000_000_000:
        raise RuntimeError("Insufficient disk space")
    payload = json.dumps(evaluate(load()), allow_nan=False, indent=2).encode() + b"\n"
    with os.fdopen(create_exclusive_data_file(target), "wb") as out:
        out.write(payload)
    print(target, hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    main()
