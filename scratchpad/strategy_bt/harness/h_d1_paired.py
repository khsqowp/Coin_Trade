"""I37 paired-leg execution with synchronous forced exits at the last active minute."""
import csv

import numpy as np
import pandas as pd

import h10_delisted_panel as H10
import hx_coin as H
from h_d1_download import LAST_MONTH
from research_paths import require_within_trading_data

P = H10.lane_p
S = H.lane_s


def hedge_exits(dynamic):
    root = H._default_raw_root()
    manifest = require_within_trading_data(root / "MANIFEST.csv")
    with manifest.open(newline="") as stream:
        hashes = {row["key"]: row["sha256"] for row in csv.DictReader(stream)}
    sources, out = {}, {}
    for col, symbol in enumerate(dynamic.panel.symbols):
        if dynamic.delist_day[col] is None:
            continue
        ts = pd.Timestamp(dynamic.coin_meta[symbol]["last_active_utc"])
        month = ts.strftime("%Y-%m")
        if month > LAST_MONTH:
            raise ValueError("BTC hedge source exceeds archive limit")
        if month not in sources:
            key = f"crypto/binance/{S.UM_PRICE}/BTCUSDT/{month}.parquet"
            path = require_within_trading_data(root / key)
            if S.digest(path) != hashes[f"raw/{key}"]:
                raise ValueError(f"BTC hedge checksum mismatch: {month}")
            sources[month] = S.read_um_price(path, pd.Period(month, freq="M"))[0]["close"]
        out[col] = (float(sources[month].loc[ts.value // 10**6]), ts.hour // 8)
    return out


def enter_pairs(day, signal, cash, nav, positions, dynamic, indices, entries, betas, fee, result):
    opens = dynamic.panel.opens[day]
    margin = nav / (2 * P.K_MAX_37)
    requests = [(a, col, int(entries[signal, a]), float(betas[signal, a]))
                for a, col in enumerate(indices)
                if entries[signal, a] and a not in positions and dynamic.tradable[day, col]]
    target = sum(margin * (1 + abs(beta)) for _, _, _, beta in requests)
    if not target:
        return cash
    margin *= min(1.0, max(0.0, cash / (1 + fee)) / target)
    count = 0
    for a, col, side, beta in requests:
        total = margin * (1 + abs(beta))
        if total <= 1e-12:
            continue
        alt, btc = float(opens[col]), float(opens[P.BTC_IDX])
        pos = P.PairedPosition(col, side * margin / alt, alt, -side * beta * margin / btc, btc, total, total * fee)
        positions[a] = pos
        cash -= total * (1 + fee)
        result.fills.append((day, a, "entry", alt, pos.alt_qty, btc, pos.btc_qty))
        count += 1
    result.max_bar_entries = max(result.max_bar_entries, count)
    result.max_concurrent = max(result.max_concurrent, len(positions))
    return cash


def settle_and_close(day, cash, positions, dynamic, forced, fee, result, events):
    settlements = dynamic.panel.settlements[day]
    for a, pos in list(sorted(positions.items())):
        col = pos.alt_idx
        closes_today = dynamic.delist_day[col] == day
        tail_slot = forced[col][1] if closes_today else 2
        amount = (pos.alt_qty * settlements[1:, col].sum()
                  + pos.btc_qty * settlements[1:tail_slot + 1, P.BTC_IDX].sum())
        cash -= amount
        pos.funding += amount
        if closes_today:
            marks = dynamic.mark_closes[day].copy()
            marks[P.BTC_IDX] = forced[col][0]
            cash += P._close_paired(positions, a, marks, fee, day, result)
            events.append({
                "symbol": dynamic.panel.symbols[col], "day": day,
                "time": dynamic.coin_meta[dynamic.panel.symbols[col]]["last_active_utc"],
                "side": "long" if pos.alt_qty > 0 else "short",
                "last_close": float(marks[col]), "btc_close_at_exit": forced[col][0],
            })
    return cash


def simulate(dynamic, signals, forced, fee, lag):
    exits, entries, betas, indices, _ = signals
    panel = dynamic.panel
    cash, positions, events = 1.0, {}, []
    result = P.PathResult([], [], [])
    for day in range(len(panel.opens)):
        for pos in positions.values():
            rates = panel.settlements[day, 0]
            amount = pos.alt_qty * rates[pos.alt_idx] + pos.btc_qty * rates[P.BTC_IDX]
            pos.funding += amount
            cash -= amount
        if day == panel.n_complete:
            for a in sorted(positions):
                cash += P._close_paired(positions, a, dynamic.mark_opens[day], fee, day, result)
            result.nav.append(cash)
            result.failed = cash <= 0 or not np.isfinite(cash)
            break
        if day >= lag:
            for a, pos in list(sorted(positions.items())):
                if exits[day - lag, a] and dynamic.tradable[day, pos.alt_idx]:
                    cash += P._close_paired(positions, a, panel.opens[day], fee, day, result)
        nav = cash + sum(pos.value(dynamic.mark_opens[day]) for pos in positions.values())
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            break
        if day >= lag:
            cash = enter_pairs(day, day - lag, cash, nav, positions, dynamic, indices, entries, betas, fee, result)
        cash = settle_and_close(day, cash, positions, dynamic, forced, fee, result, events)
        nav = cash + sum(pos.value(dynamic.mark_closes[day]) for pos in positions.values())
        result.nav.append(nav)
        if nav <= 0 or not np.isfinite(nav):
            result.failed = True
            break
    return result, events


def evaluate(dynamic, forced):
    panel = dynamic.panel
    signals = H10.signals_newi37_dynamic(panel.signal_frame(), 25, 10)
    symbols = signals[-1]
    result = {"candidate_id": "I37-05", "n_symbols": len(panel.symbols), "n_injected": len(dynamic.injected)}
    for name, (fee, lag) in H.SCENARIOS.items():
        path, events = simulate(dynamic, signals, forced, fee, lag)
        score = P.score(path, panel.dates, symbols, panel.btc_2022)
        score["sharpe"] = H.daily_sharpe(H.nav_series(path, panel.dates))
        result[name] = score
        if name == "base":
            result["base_delist_liquidations"] = events
            result["base_injected_breakdown"] = H10._injected_trade_breakdown(path, symbols, set(dynamic.injected))
    return result
