"""Z33 fixed TRAIN cross-sectional signal diagnostics and RM2 inference."""

from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from ba2_adapters import ba2_coin_panel_to_ba3_arrays
from ba2_eval import holm_adjust
from ba2_loaders import load_coin_universe
from k1_kernel import AccountingKernel
from k1_view import DataGate, Panel
from research_paths import require_within_trading_data
from rm1_benchmark import COIN_FEE
from rm1_regime import label_regimes
import rm2_null
from rm4_position import PositionTarget


WIDE = (*range(7, 29), 35, 42, 60)
GRID = {
    "momentum": WIDE, "risk_momentum": WIDE, "low_vol": WIDE,
    "reversal": range(1, 26), "volume_change": range(2, 27),
    "quote_volume_change": range(2, 27), "funding_carry": range(3, 28),
    "drawdown": WIDE,
}
FAMILY = tuple((name, w) for name, windows in GRID.items() for w in windows)
PATHS = 19_999
SEED = 20261214
MIN_ASSETS = 10
CUMULATIVE = (4_327_751, 5_205_418)
HERE = Path(__file__).resolve().parent
OUTPUT = Path("cache/z33_20261214/z33_report.json")


def positive(values):
    return np.isfinite(values) & (values > 0)


def log_frame(values, valid):
    return pd.DataFrame(np.log(np.where(valid & positive(values), values, np.nan)))


def scores(panel):
    valid = panel.tradable[:-1]
    close = log_frame(panel.closes[:-1], valid)
    change = close.diff()
    volume = log_frame(panel.volume, valid)
    quote = log_frame(panel.qvol_eff, valid)
    funding = pd.DataFrame(np.where(valid & np.isfinite(panel.funding), panel.funding, np.nan))
    for family, w in FAMILY:
        if family in ("momentum", "risk_momentum", "low_vol", "reversal"):
            rolling = change.rolling(w)
            score = rolling.sum()
            if family in ("risk_momentum", "low_vol"):
                vol = rolling.std(ddof=0)
                score = score / vol.where(vol > 0) if family == "risk_momentum" else -vol
            if family == "reversal":
                score = -np.expm1(score)
        elif family == "drawdown":
            score = np.expm1(close - close.rolling(w).max())
        elif family == "funding_carry":
            score = -funding.rolling(w).mean()
        else:
            level = volume if family == "volume_change" else quote
            score = level - level.rolling(w).mean()
        values = score.to_numpy()
        yield np.where(panel.eligible & valid & np.isfinite(values), values, np.nan)


def forward_returns(panel):
    # The synthetic last open has no independent observed market price.
    opens = panel.opens[:-1]
    valid = panel.tradable[:-1] & positive(opens)
    observed = np.where(valid, opens, np.nan)
    return observed[2:] / observed[1:-1] - 1


def centered_rows(matrix, count):
    center = np.nansum(matrix, axis=1) / np.maximum(count, 1)
    return np.where(np.isfinite(matrix), matrix - center[:, None], 0.)


def cross_section(score, returns):
    pair = np.isfinite(score) & np.isfinite(returns)
    x, y = np.where(pair, score, np.nan), np.where(pair, returns, np.nan)
    count = pair.sum(axis=1)
    rx, ry = [centered_rows(rankdata(a, axis=1, nan_policy="omit"), count) for a in (x, y)]
    x, y = centered_rows(x, count), centered_rows(y, count)
    rank_norm = np.linalg.norm(rx, axis=1) * np.linalg.norm(ry, axis=1)
    slope_norm = np.linalg.norm(x, axis=1) * np.sqrt(count)
    ic = np.full(len(count), np.nan)
    slope = ic.copy()
    np.divide((rx * ry).sum(axis=1), rank_norm, out=ic,
              where=(count >= MIN_ASSETS) & (rank_norm > 0))
    np.divide((x * y).sum(axis=1), slope_norm, out=slope,
              where=(count >= MIN_ASSETS) & (slope_norm > 0))
    return ic, slope, count


def newey_west(values, lag=7):
    valid = np.isfinite(values)
    n = int(valid.sum())
    if n < 30 or np.ptp(values[valid]) == 0:
        return None
    mean = values[valid].mean()
    residual = np.where(valid, values - mean, 0.)
    variance = residual @ residual
    for k in range(1, lag + 1):
        variance += 2 * (1 - k / (lag + 1)) * (residual[k:] @ residual[:-k])
    return float(n * mean / np.sqrt(variance)) if variance > 0 else None


def bootstrap_ic(values, seed, paths=PATHS):
    observed = np.flatnonzero(np.isfinite(values))
    if len(observed) < 30:
        return None
    tape = values[observed[0]: observed[-1] + 1]
    valid = np.isfinite(tape)
    if valid.all():
        return asdict(rm2_null.bootstrap_mean_null(tape, paths=paths, seed=seed))
    mean = tape[valid].mean()
    length = rm2_null.auto_block_length(np.where(valid, tape - mean, 0.))
    # For the same blocks, sum(centered IC) >= mean * valid_count iff this sum >= 0.
    shifted = np.where(valid, tape - 2 * mean, 0.)
    prefix = np.r_[0., np.cumsum(np.tile(shifted, 2))]
    rng = np.random.default_rng(seed)
    hits = 0
    for start in range(0, paths, 4096):
        sums = rm2_null._path_sums(prefix, len(tape), min(4096, paths - start),
                                   length, "stationary", rng)
        hits += int(np.count_nonzero(sums >= 0))
    if np.ptp(tape[valid]) == 0:
        hits = paths
    return {"p": (hits + 1) / (paths + 1), "exceedances": hits, "paths": paths,
            "block_length": length, "method": "stationary", "calendar_gaps": int((~valid).sum())}


def summary(values):
    sample = values[np.isfinite(values)]
    return {"days": int(len(sample)), "mean": float(sample.mean()) if len(sample) else None}


def stability(ic, dates, regimes):
    years = {str(y): summary(ic[dates.year == y]) for y in sorted(set(dates.year))}
    means = [v["mean"] for v in years.values() if v["days"]]
    overall = summary(ic)["mean"]
    agree = sum(np.sign(m) == np.sign(overall) for m in means) if means else 0
    return {"years": years, "year_sign_agreement": [int(agree), len(means)],
            "exclude_2021": summary(ic[dates.year != 2021]),
            "regimes": {r: summary(ic[regimes == r]) for r in ("bull", "bear", "sideways", "warmup")}}


def target_tape(score, symbols):
    orders = {}
    symbol_order = np.asarray(symbols)
    for t, daily in enumerate(score):
        valid = np.flatnonzero(np.isfinite(daily))
        k = len(valid) // 5
        weights = {}
        if len(valid) >= MIN_ASSETS:
            order = valid[np.lexsort((symbol_order[valid], daily[valid]))]
            if daily[order[k - 1]] < daily[order[-k]]:
                weights = {symbols[j]: sign * .5 / k
                           for leg, sign in ((order[:k], -1), (order[-k:], 1)) for j in leg}
        orders[t] = PositionTarget(weights)
    return orders


def account(source, orders):
    arrays = ba2_coin_panel_to_ba3_arrays(source)
    panel = Panel("coin_um", source.dates, source.symbols, **{
        k: arrays[k] for k in ("opens", "closes", "settlements", "tradable", "eligible", "retire")})
    result = AccountingKernel(panel, (COIN_FEE, COIN_FEE)).run(orders)
    out = []
    for nav, episodes in zip(result.nav, result.episodes.transpose(1, 0, 2)):
        returns = nav[1:] / nav[:-1] - 1
        out.append({"daily_net": summary(returns),
                    "net_total": float(nav[-1] - 1) if np.isfinite(nav[-1]) else None,
                    "forced_exits": int(episodes[3].sum())})
    return out


def adjust(rows):
    p = [row["bootstrap"]["p"] if row["bootstrap"] else 1. for row in rows]
    family = holm_adjust(p, len(p))
    cumulative = [holm_adjust(p, total) for total in CUMULATIVE]
    for row, local, baseline, larger in zip(rows, family, *cumulative):
        row.update(holm_family=local, holm_cumulative_baseline=baseline,
                   holm_cumulative_conservative=larger)


def evaluate(source):
    dates = DataGate.calendar("coin_um", source.dates).tz_convert("UTC").tz_localize(None)
    if source.n_symbols != 54 or not dates.equals(pd.date_range(dates[0], dates[-1], freq="D")):
        raise ValueError("expected BA2 54-symbol daily TRAIN cohort")
    decision_dates = dates[:-3]
    regime = label_regimes(pd.Series(source.closes[:-1, source.btc_idx], index=dates[:-1]), "coin")
    regime = regime.reindex(dates[1:-2]).to_numpy()
    future = forward_returns(source)
    rows, orders = [], []
    for i, ((family, window), score) in enumerate(zip(FAMILY, scores(source), strict=True)):
        ic, slope, count = cross_section(score[:len(future)], future)
        rows.append({"family": family, "window": window, "ic": summary(ic),
                     "ic_nw_t": newey_west(ic), "fm_slope": summary(slope),
                     "fm_nw_t": newey_west(slope), "bootstrap": bootstrap_ic(ic, SEED + i),
                     "median_assets": float(np.median(count[np.isfinite(ic)])) if np.isfinite(ic).any() else None,
                     "stability": stability(ic, decision_dates, regime)})
        orders.append(target_tape(score[:-1], source.symbols))
    adjust(rows)
    for row, spread in zip(rows, account(source, orders), strict=True):
        row["spread"] = spread
    return {"scope": "TRAIN_ONLY_NOT_G", "family_size": len(FAMILY),
            "cumulative_denominators": CUMULATIVE, "alpha": .05, "paths": PATHS,
            "prereg_sha256": sha256((HERE / "z33_prereg.md").read_bytes()).hexdigest(),
            "trial_ledger_delta": 0, "g_pass": 0, "symbols": source.symbols,
            "provenance": source.provenance, "decision_first": str(decision_dates[0].date()),
            "decision_last": str(decision_dates[-1].date()),
            "candidate_days": len(decision_dates), "rows": rows}


def main():
    output = require_within_trading_data(OUTPUT)
    staging = require_within_trading_data(output.with_suffix(".json.part"))
    report = evaluate(load_coin_universe("with_delisted"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with staging.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")
    staging.replace(output)
    print(output)


if __name__ == "__main__":
    main()
