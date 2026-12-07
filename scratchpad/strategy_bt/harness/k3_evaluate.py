"""Paired TRAIN metrics for a K2 tree, exposed as an S1 evaluation callable."""
from dataclasses import dataclass
from hashlib import sha256
import json

import numpy as np
import pandas as pd

from k3_exec import execute
from rm1_benchmark import ANNUAL, _btc_paths, _metrics, _relative, validate_nav
from rm1_regime import label_regimes
from rm1_rescore import load_nav
from rm1b_nav import MANIFEST, OUTPUTS, _naive_daily
from rm1b_rescore import _read_rel, load_rm1b

RM1B_SHA = "aee1c7eb76901d6b0a56a0f9a97f3101b259d82d135c122cfdd9af99ca50f777"


def references(market):
    raw = _read_rel(MANIFEST)
    if sha256(raw).hexdigest() != RM1B_SHA:
        raise ValueError("unrecognized RM1B TRAIN manifest")
    manifest = json.loads(raw)
    names = ({"ALT_EW": "coin_alt_ew", "BTC_CASH_50_50": "coin_btc_cash_50_50"}
             if market == "coin" else {"60_40": "us_60_40", "ETF_EW": "us_etf_ew"})
    out = {}
    for name, key in names.items():
        if manifest["series"][key]["file"] != OUTPUTS[key]:
            raise ValueError("unexpected RM1B filename")
        out[name] = load_rm1b(key, manifest)
    gross = load_nav("hx_nav/coin_btc_spot.csv" if market == "coin" else "hx_nav/us_spy.csv", market)
    primary = "BTC" if market == "coin" else "SPY"
    out[primary] = _btc_paths(gross)["BTC"] if market == "coin" else gross
    for nav in out.values():
        validate_nav(nav, market)
    return out, label_regimes(gross, market), primary


def relative_by_regime(paired, labels, annual):
    output = {}
    for label in ("bull", "bear", "sideways", "warmup"):
        rows = paired.loc[labels.reindex(paired.index).eq(label)]
        result = _relative(rows, annual)
        if len(rows):
            gains = rows.loc[rows.benchmark > 0]
            losses = rows.loc[rows.benchmark < 0]
            result["participation"] = (float(gains.strategy.sum() / gains.benchmark.sum())
                                       if len(gains) else None)
            result["defense"] = (float(1 - losses.strategy.sum() / losses.benchmark.sum())
                                 if len(losses) else None)
            result["log_excess"] = float((np.log1p(rows.strategy) - np.log1p(rows.benchmark)).sum())
        output[label] = result
    return output


def years(paired):
    excess = np.log1p(paired.strategy) - np.log1p(paired.benchmark)
    by_year = excess.groupby(excess.index.year).sum()
    year = int(by_year.idxmax())
    total, remainder = float(excess.sum()), float(by_year.drop(year).sum())
    return {"excess_by_year": {int(y): float(v) for y, v in by_year.items()},
            "largest_year": year, "log_excess": total, "without_largest_year": remainder,
            "sign_change": bool(np.sign(total) != np.sign(remainder))}


@dataclass
class Evaluator:
    market: str
    panels: dict
    benchmarks: dict
    labels: pd.Series
    primary: str
    tree_for: object
    fees: tuple
    start: int = 0

    def segment(self, cell):
        sample = cell.get("sample", "full")
        panel, views = self.panels[sample if sample.startswith("symbol_") else "full"]
        start, end = self.start, len(panel.dates) - 1
        middle = (start + end) // 2
        if cell.get("sample") == "time_early":
            end = middle
        if cell.get("sample") == "time_late":
            start = middle + 1
        return panel, views, start, end

    def run(self, cell):
        panel, views, start, end = self.segment(cell)
        delay, cost = cell.get("delay", 1), cell.get("cost", 1)
        result, tape = execute(self.tree_for(cell), panel, views, self.fees,
                               start=start, stop=end, delay=delay, cost=cost)
        dates = _naive_daily(panel.dates[start:end + 1])
        nav = pd.Series(result.nav[0, start:end + 1].copy(), index=dates)
        if self.market == "coin" and end == len(panel.dates) - 1:
            # Synthetic liquidation settles the last TRAIN close and exit fee.
            nav.iloc[-2] = nav.iloc[-1]
            nav = nav.iloc[:-1]
        return nav, tape, result

    def __call__(self, cell):
        nav, _, result = self.run(cell)
        return self.score(nav, result)

    def score(self, nav, result, *, exclude_year=None):
        validate_nav(nav, self.market)
        annual = ANNUAL[self.market]
        summary, regime, yearly, excluded = {}, {}, {}, {}
        for name, benchmark in self.benchmarks.items():
            data = pd.concat([nav.rename("strategy"), benchmark.rename("benchmark")], axis=1)
            common = data.dropna()
            if len(common) < 3 or common.isna().any().any():
                raise ValueError("insufficient paired benchmark dates")
            if data.loc[common.index[0]:common.index[-1]].isna().any().any():
                raise ValueError("benchmark dates have internal gaps")
            paired = common.pct_change().iloc[1:]
            summary[name] = _relative(paired, annual)
            summary[name]["dates"] = [str(common.index[k].date()) for k in (0, -1)]
            if exclude_year is None:
                regime[name] = relative_by_regime(paired, self.labels, annual)
                yearly[name] = years(paired)
            else:
                excluded[name] = _relative(paired.loc[paired.index.year != exclude_year], annual)
        metrics = _metrics(nav.pct_change().iloc[1:], annual)
        count, wins, losses, forced = result.episodes.sum(axis=(1, 2))
        metrics.update({"closed_episodes": int(count), "forced_exits": int(forced),
                        "profit_factor": float(wins / losses) if losses else None})
        report = {"metrics": metrics, "excess_vs_benchmark": min(
                    row["excess_cagr"] for row in summary.values()), "benchmarks": summary}
        if exclude_year is not None:
            return {**report, "benchmarks_excluding_year": excluded, "excess_excluding_year":
                    min(row["excess_cagr"] for row in excluded.values())}
        return {**report, "regime_metrics": regime, "year_metrics": yearly,
                "nav": nav.tolist(), "dates": [str(d.date()) for d in nav.index]}
