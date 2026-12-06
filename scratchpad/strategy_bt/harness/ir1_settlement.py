"""Probe mark-price, settlement frequency and terminal timestamp assumptions."""
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from ir1_data import DAY, DAYS, FIELDS, MINUTE, MONTHS, data_path, read_month
from ir1_data import require_trading_data_dir, write_new
from ir1_model import features, residualize
from ir1_run import run_one, summarize


def event_rows(child):
    symbol, terminal, zipped = child
    parent = Path("external/crypto")
    if zipped:
        base = parent / "binance_delisted/data/futures/um/monthly"
        price_kind, fund_kind, mark_kind = "klines", "fundingRate", "markPriceKlines"
    else:
        base = parent / "binance"
        price_kind, fund_kind, mark_kind = "um_klines_1m", "um_fundingRate", "um_markPriceKlines_1m"
    parts = []
    for month in MONTHS:
        trade = read_month(base, symbol, month, price_kind, zipped)
        funding = read_month(base, symbol, month, fund_kind, zipped)
        if trade is None or trade.empty or funding is None or funding.empty:
            continue
        mark = read_month(base, symbol, month, mark_kind, zipped)
        parts.append(event_values(trade, funding, mark, terminal))
    columns = ["mid_mark", "day_mark", "mid_8h", "day_8h", "mid_causal", "day_causal",
               "missing_mark", "unpriced_trade", "post_terminal", "before_first"]
    if not parts:
        return np.zeros((len(DAYS), len(columns)))
    return pd.concat(parts).reindex(DAYS).reindex(columns=columns).fillna(0).to_numpy()


def event_values(trade, funding, mark, terminal):
    ts = funding.index.to_numpy()
    minute = ts // MINUTE * MINUTE
    rate = funding["last_funding_rate"].to_numpy()
    exact = trade["open"].reindex(minute).to_numpy()
    previous = trade.index.get_indexer(minute - MINUTE, method="pad")
    use_previous = (previous >= 0) & (minute - trade.index.to_numpy()[previous] <= DAY)
    fallback = np.where(use_previous, trade["close"].to_numpy()[previous], np.nan)
    trade_px = np.where(np.isfinite(exact), exact, fallback)
    mark_px = np.full_like(trade_px, np.nan) if mark is None else mark["open"].reindex(minute).to_numpy()
    midnight = ts % DAY < MINUTE
    on_8h = np.isin(minute % DAY, [0, DAY // 3, DAY * 2 // 3])
    date = pd.to_datetime(ts // DAY, unit="D")
    last = trade.index[-1]
    post_terminal = (date == terminal) & (ts >= last + MINUTE)
    first = trade.groupby(trade.index // DAY).apply(lambda block: block.index[0])
    before_first = ~midnight & (ts < first.reindex(ts // DAY).to_numpy())
    data = {}
    for label, cash in {"mark": rate * np.where(np.isfinite(mark_px), mark_px, trade_px),
                        "8h": np.where(on_8h, rate * trade_px, 0.),
                        "causal": np.where(post_terminal | before_first, 0., rate * trade_px)}.items():
        data[f"mid_{label}"] = np.where(midnight, cash, 0.)
        data[f"day_{label}"] = np.where(~midnight, cash, 0.)
    data.update(missing_mark=~np.isfinite(mark_px), unpriced_trade=~np.isfinite(trade_px),
                post_terminal=post_terminal, before_first=before_first)
    return pd.DataFrame(data).groupby(date).sum()


def main():
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    prior = json.loads(data_path("ir1_results_20261206.json").read_text())
    names = prior["symbols"]
    with np.load(data_path("ir1_panel_full_20261206.npz"), allow_pickle=False) as f:
        if list(f["days"]) != list(DAYS.strftime("%Y-%m-%d")) or list(f["fields"]) != FIELDS:
            raise ValueError("unexpected panel axes")
        panel = dict(zip(FIELDS, np.moveaxis(f["values"], 1, 0)))
    regular = data_path("external/crypto/binance/um_klines_1m")
    jobs = [(s, pd.Timestamp(prior["terminal"][s]) if s in prior["terminal"] else None,
             not data_path(regular / s).is_dir()) for s in names]
    with ProcessPoolExecutor(max_workers=min(len(jobs), len(os.sched_getaffinity(0)))) as pool:
        events = np.stack(list(pool.map(event_rows, jobs)), axis=-1)
    diagnostics = dict(zip(("missing_mark", "unpriced_trade", "post_terminal", "before_first"),
                           (int(x) for x in events[:, 6:].sum(axis=(0, 2)))))
    result = dict(cells_counted_in_denominator=0, diagnostics=diagnostics, cells={})
    for signal in ("funding", "drawdown"):
        raw, controls, beta, eligible = features(panel, names.index("BTCUSDT"), signal)
        score = residualize(raw, controls, beta, eligible)
        result["cells"][signal] = {}
        for i, name in enumerate(("mark_open", "8h_only", "within_trades_only")):
            changed = dict(panel, mid_cash=events[:, 2 * i], day_cash=events[:, 2 * i + 1])
            result["cells"][signal][name] = summarize(*run_one(changed, score, beta, eligible))
    write_new("ir1_settlement_20261206.json", lambda f: f.write(
        (json.dumps(result, indent=2, allow_nan=False) + "\n").encode()))


if __name__ == "__main__":
    main()
