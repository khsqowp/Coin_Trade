"""Lane H7 cross-market exploratory runner and incremental-value evaluator.

Runs:
  - Group (a) H7A1..H7A6 (6 families, 72 cells): US credit/SPY signals (1d lag) ->
    Binance Spot BTC/ETH dual-TRAIN overlap (2017-08-18..2018-10-26, strictly <= 2018-10-26).
    NOTE: Binance UM (2020-11-01..2023-11-06) and frozen NEWI-37 overlap 0 days with US TRAIN
    (<= 2018-10-26) and are explicitly recorded as HOLDOUT_BLOCKED (0 bytes US holdout read).
  - Group (b) H7B1..H7B6 (6 families, 79 cells): CoinMetrics BTC regime (T-1 UTC lag) ->
    approved 11-ETF US TRAIN panel (2011-08-01..2018-10-26, 7.24y, frozen lane_t_us_etf engine).

Usage:
  TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data \\
    .venv/bin/python -B scratchpad/strategy_bt/harness/h7_run.py \\
    --out $TRADING_DATA_DIR/h7_cross_mkt_20261206.json
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hx_coin
import hx_us
import lane_t_us_etf as lane_t
import i_crypto_lane_s as lane_s
from research_paths import require_within_trading_data

from h7_calendar import (
    COIN_TRAIN_CUTOFF,
    US_TRAIN_CUTOFF,
    align_btc_to_us,
    align_us_to_crypto,
    combine_navs,
    load_binance_spot_btc_eth_overlap,
    load_btc_coinmetrics_train,
    load_us_train_panel,
)
from h7_plugins import (
    BtcToUsPlugin,
    PLUGINS_BTC_TO_US,
    PLUGINS_US_TO_CRYPTO,
    UsToCryptoPlugin,
    _us_blend,
    us_credit_score,
    us_spy_above_sma,
    us_spy_vol_ratio,
)


BTC_US_ACTIVE_START = pd.Timestamp("2011-08-01")


def _build_group_a_baselines(
    spot_panel: hx_coin.CryptoPanel,
    warmup: int = 35,
) -> dict[str, tuple[dict, pd.Series]]:
    sf = spot_panel.signal_frame()
    days = np.arange(warmup, spot_panel.n_complete, 5, dtype=int)
    out = {}

    # 1. BTC/ETH 60/40 static buy-and-hold (rebalanced every 5d at 6bp, same start)
    w_6040 = np.tile(np.array([0.6, 0.4]), (len(days), 1))
    # 2. BTC 100% buy-and-hold (single initial buy)
    days_once = np.array([warmup], dtype=int)
    w_btc = np.array([[1.0, 0.0]], dtype=float)
    # 3. Pure crypto BTC > SMA(50) trend (zero US data)
    btc_c = pd.Series(sf.closes[:, 0])
    b_up = (btc_c > btc_c.rolling(50, min_periods=50).mean()).to_numpy()
    days_50 = np.arange(max(warmup, 50), spot_panel.n_complete, 5, dtype=int)
    w_sma50 = np.array([[0.6, 0.4] if b_up[int(d)] else [0.0, 0.0] for d in days_50], dtype=float)

    specs = [
        ("BTC_ETH_6040_BH", days_once, np.array([[0.6, 0.4]], dtype=float)),
        ("BTC_100_BH", days_once, w_btc),
        ("BTC_ETH_6040_REBAL5", days, w_6040),
        ("CRYPTO_ONLY_BTC_SMA50", days_50, w_sma50),
    ]
    for name, d_arr, w_arr in specs:
        scens = {}
        base_nav = None
        for s_name, (fee, lag) in hx_coin.SCENARIOS.items():
            path, ann_turn, active_frac = hx_coin.simulate_weights(
                spot_panel, d_arr, w_arr, fee, lag, long_only=True,
            )
            sc = lane_s.score(path, spot_panel.dates, spot_panel.symbols, spot_panel.btc_2022, spot_panel.btc_2018)
            ns = hx_coin.nav_series(path, spot_panel.dates)
            sc["sharpe"] = hx_coin.daily_sharpe(ns)
            sc["annualized_turnover"] = ann_turn
            sc["active_days_frac"] = active_frac
            scens[s_name] = sc
            if s_name == "base":
                base_nav = ns.iloc[int(d_arr[0]):]
        out[name] = (scens, base_nav)
    return out


def evaluate_group_a(
    plugins: list[UsToCryptoPlugin],
    spot_panel: hx_coin.CryptoPanel,
    us_ac: pd.DataFrame,
    i37_nav: pd.Series | None,
) -> tuple[dict, dict, dict]:
    sf = spot_panel.signal_frame()
    baselines = _build_group_a_baselines(spot_panel)
    bh_nav = baselines["BTC_ETH_6040_BH"][1]
    cr_sma_nav = baselines["CRYPTO_ONLY_BTC_SMA50"][1]

    # Calendar alignment diagnostics (US -> Crypto)
    cal = align_us_to_crypto(us_ac[["SPY"]], sf.dates, lag_days=1)
    vals, cnts = np.unique(cal.staleness_days[cal.valid_mask], return_counts=True)
    cal_diag = {
        "n_crypto_days": int(len(sf.dates)),
        "valid_days": int(cal.valid_mask.sum()),
        "min_staleness_days": int(cal.staleness_days[cal.valid_mask].min()),
        "max_staleness_days": int(cal.staleness_days[cal.valid_mask].max()),
        "staleness_hist": {str(int(v)): int(c) for v, c in zip(vals, cnts)},
    }

    families = {}
    for plugin in plugins:
        ax0, ax1 = plugin.axes
        nx, ny = len(ax0), len(ax1)
        cells = []
        winner_navs = {}
        for x, a in enumerate(ax0):
            for y, b in enumerate(ax1):
                cid = f"{plugin.prefix}-{ny * x + y + 1:02d}"
                step = int(plugin.step(a, b))
                days = np.arange(plugin.warmup, spot_panel.n_complete, step, dtype=int)
                targets = plugin.fn(sf, us_ac, days, a, b, False)
                scens = {}
                base_nav = None
                for s_name, (fee, lag) in hx_coin.SCENARIOS.items():
                    path, ann_turn, active_frac = hx_coin.simulate_weights(
                        spot_panel, days, targets, fee, lag, long_only=plugin.long_only,
                    )
                    sc = lane_s.score(
                        path, spot_panel.dates, spot_panel.symbols,
                        spot_panel.btc_2022, spot_panel.btc_2018,
                    )
                    ns = hx_coin.nav_series(path, spot_panel.dates)
                    sc["sharpe"] = hx_coin.daily_sharpe(ns.iloc[int(days[0]):] if ns is not None else None)
                    sc["annualized_turnover"] = ann_turn
                    sc["active_days_frac"] = active_frac
                    scens[s_name] = sc
                    if s_name == "base" and ns is not None:
                        base_nav = ns.iloc[int(days[0]):]

                inc_bh = combine_navs(base_nav, bh_nav, ann=365.0) if base_nav is not None else None
                inc_cr = combine_navs(base_nav, cr_sma_nav, ann=365.0) if base_nav is not None else None
                inc_i37 = (
                    combine_navs(base_nav, i37_nav, ann=365.0)
                    if (base_nav is not None and i37_nav is not None) else None
                )
                winner_navs[cid] = base_nav
                cells.append({
                    "id": cid,
                    "family": plugin.name,
                    "universe": spot_panel.universe,
                    "axis_a": a,
                    "axis_b": b,
                    "x": x,
                    "y": y,
                    "inc_vs_btc_eth_bh": inc_bh,
                    "inc_vs_crypto_sma50": inc_cr,
                    "inc_vs_i37": inc_i37,
                    **scens,
                })
        summary = hx_coin._grid_flatness_and_summary(cells, nx, ny)
        families[plugin.name] = {
            "prefix": plugin.prefix,
            "direction": "US_TO_CRYPTO",
            "universe": spot_panel.universe,
            "axis_names": list(plugin.axis_names),
            **summary,
            "cells": cells,
        }

    base_summary = {k: v[0] for k, v in baselines.items()}
    return families, base_summary, cal_diag


def _build_group_b_baselines(
    adj_o: pd.DataFrame,
    adj_c: pd.DataFrame,
    start_idx: int,
) -> dict[str, tuple[dict, pd.Series]]:
    dates = adj_o.index
    op = adj_o.to_numpy(dtype=float)
    cl = adj_c.to_numpy(dtype=float)
    n = len(adj_c)
    days_5 = np.arange(start_idx, n - 2, 5, dtype=int)
    days_10 = np.arange(start_idx, n - 2, 10, dtype=int)

    # 1. Pure US SPY > SMA200 vs IEF 80 / GLD 20 (exact QQQ-free control for H7B5)
    s200 = us_spy_above_sma(adj_c, 200).to_numpy()
    w_spy_sma200 = np.array([_us_blend(1.0) if s200[int(d)] > 0.5 else _us_blend(0.0) for d in days_5])

    # 2. Pure US H3-PUREIEF (315/0.30, step=10, QQQ-free control for H7B6)
    c315 = us_credit_score(adj_c, 315, 63).to_numpy()
    w_pureief = np.array([
        hx_us.vec(SPY=1.0) if c315[int(d)] >= 0.30
        else (hx_us.vec(IEF=1.0) if c315[int(d)] <= -0.30 else hx_us.vec(SPY=0.5, IEF=0.5))
        for d in days_10
    ])

    # 3. Pure US H3-LOWDUR (315/0.30, step=10, SPY60/QQQ40 vs IEF80/GLD20)
    w_lowdur = np.array([
        hx_us.vec(SPY=0.6, QQQ=0.4) if c315[int(d)] >= 0.30
        else (hx_us.vec(IEF=0.8, GLD=0.2) if c315[int(d)] <= -0.30 else hx_us.vec(SPY=0.6, IEF=0.3, GLD=0.1))
        for d in days_10
    ])

    # 4. Pure US B27 SPY-only Vol-Ratio (short_w=20, hi_thr=1.25, QQQ-free)
    vr20 = us_spy_vol_ratio(adj_c, 20, 126).to_numpy()
    w_b27 = np.array([_us_blend(1.0) if vr20[int(d)] <= 1.25 else _us_blend(0.0) for d in days_5])

    # 5. Pure SPY 100% buy-and-hold (exact same start_idx)
    w_spy_bh = np.array([hx_us.vec(SPY=1.0)], dtype=float)
    days_once = np.array([start_idx], dtype=int)

    specs = [
        ("US_SPY_100_BH", days_once, w_spy_bh),
        ("US_SPY_SMA200_NOQQQ", days_5, w_spy_sma200),
        ("US_H3_PUREIEF_315_030", days_10, w_pureief),
        ("US_H3_LOWDUR_315_030", days_10, w_lowdur),
        ("US_B27_VOLRATIO_NOQQQ", days_5, w_b27),
    ]
    out = {}
    for name, d_arr, w_arr in specs:
        paths = {}
        base_nav = None
        for s_name, (fee, lag) in lane_t.SCENARIOS.items():
            res, nav = lane_t.run_scenario(op, cl, dates, d_arr, w_arr, fee, lag)
            paths[s_name] = res
            if s_name == "base":
                base_nav = pd.Series(nav, index=dates[int(d_arr[0]):])
                res["sharpe"] = _series_sharpe(base_nav, 252.0)
        out[name] = (paths, base_nav)
    return out


def _series_sharpe(nav: pd.Series, ann: float) -> float:
    r = nav.pct_change().dropna()
    sd = float(r.std(ddof=1))
    return float(r.mean() / sd * np.sqrt(ann)) if sd > 0 and np.isfinite(sd) else 0.0


def evaluate_group_b(
    plugins: list[BtcToUsPlugin],
    adj_o: pd.DataFrame,
    adj_c: pd.DataFrame,
    btc_df: pd.DataFrame,
    i37_nav: pd.Series | None,
) -> tuple[dict, dict, dict]:
    dates = adj_c.index
    start_idx = int(dates.searchsorted(BTC_US_ACTIVE_START))
    n = len(adj_c)
    baselines = _build_group_b_baselines(adj_o, adj_c, start_idx)

    # Calendar alignment diagnostics (BTC -> US)
    cal = align_btc_to_us(btc_df[["close"]], dates[start_idx:], lag_days=1)
    vals, cnts = np.unique(cal.staleness_days[cal.valid_mask], return_counts=True)
    cal_diag = {
        "active_start": dates[start_idx].strftime("%Y-%m-%d"),
        "active_end": dates[-1].strftime("%Y-%m-%d"),
        "n_us_sessions": int(len(dates) - start_idx),
        "valid_sessions": int(cal.valid_mask.sum()),
        "min_staleness_days": int(cal.staleness_days[cal.valid_mask].min()),
        "max_staleness_days": int(cal.staleness_days[cal.valid_mask].max()),
        "staleness_hist": {str(int(v)): int(c) for v, c in zip(vals, cnts)},
    }

    spy_nav = baselines["US_SPY_100_BH"][1]
    pureief_nav = baselines["US_H3_PUREIEF_315_030"][1]
    lowdur_nav = baselines["US_H3_LOWDUR_315_030"][1]
    spysma_nav = baselines["US_SPY_SMA200_NOQQQ"][1]

    families = {}
    for p in plugins:
        fam = lane_t.evaluate_family(
            p.prefix, adj_o, adj_c, p.axes, p.axis_names,
            lambda a, b, p=p: np.arange(start_idx, n - 2, p.step(a, b), dtype=int),
            lambda days, a, b, p=p: p.fn(adj_c, btc_df, days, a, b, False),
        )
        # Recompute base NAV per cell for Sharpe & incremental value vs US baselines
        op = adj_o.to_numpy(dtype=float)
        cl = adj_c.to_numpy(dtype=float)
        a0_name, a1_name = p.axis_names
        for cell in fam["cells"]:
            p0, p1 = cell[a0_name], cell[a1_name]
            days = np.arange(start_idx, n - 2, p.step(p0, p1), dtype=int)
            targets = p.fn(adj_c, btc_df, days, p0, p1, False)
            _, nav = lane_t.run_scenario(op, cl, dates, days, targets, *lane_t.SCENARIOS["base"])
            c_nav = pd.Series(nav, index=dates[int(days[0]):])
            cell["paths"]["base"]["sharpe"] = _series_sharpe(c_nav, 252.0)
            b18 = cell["paths"]["base"]["bear_relative"].get(2018)
            sp = cell["paths"]["base"]["spy"]
            b = cell["paths"]["base"]
            cell["flag_no2008"] = bool(
                b["net_return"] > sp["net_return"]
                and b["max_drawdown"] <= 0.8 * sp["max_drawdown"]
                and cell["paths"]["cost_2x"]["net_return"] > 0.0
                and cell["paths"]["delay_1bar"]["net_return"] > 0.0
                and (b18 is not None and b18 >= 0.0)
            )
            cell["inc_vs_spy"] = combine_navs(c_nav, spy_nav, ann=252.0)
            cell["inc_vs_pureief"] = combine_navs(c_nav, pureief_nav, ann=252.0)
            cell["inc_vs_lowdur"] = combine_navs(c_nav, lowdur_nav, ann=252.0)
            cell["inc_vs_spysma200"] = combine_navs(c_nav, spysma_nav, ann=252.0)
            cell["inc_vs_i37"] = combine_navs(c_nav, i37_nav, ann=252.0) if i37_nav is not None else None

        fam["direction"] = "BTC_TO_US"
        fam["note_2008"] = "Bitcoin did not exist in 2008; 2008 bear check is N/A (active start 2011-08-01)."
        families[p.name] = fam

    base_summary = {k: v[0] for k, v in baselines.items()}
    return families, base_summary, cal_diag


def print_summary(payload: dict) -> None:
    print(f"=== Lane H7 Summary | cells_counted_in_denominator={payload['cells_counted_in_denominator']} ===")
    print(f"Holdout block: {payload['holdout_block_status']['reason']}")
    print("\n--- Group (a): US -> Crypto Spot Overlap (2017-08-18..2018-10-26, 72 cells) ---")
    for bname, bsc in payload["group_a"]["baselines"].items():
        b = bsc["base"]
        print(f"  BASE {bname:24s} net={b['net_return']:+.3f} mdd={b['mdd']:.3f} sh={b['sharpe']:+.2f} b18={b['2018_relative']:+.3f}")
    for fam, fd in payload["group_a"]["families"].items():
        cells = fd["cells"]
        best = max(cells, key=lambda c: c["base"]["net_return"])
        med_net = float(np.median([c["base"]["net_return"] for c in cells]))
        med_mdd = float(np.median([c["base"]["mdd"] for c in cells]))
        b, x, y = best["base"], best["cost_2x"], best["delay_1bar"]
        c_bh = best["inc_vs_btc_eth_bh"]
        print(
            f"  {fam:26s} n={len(cells):2d} medNet={med_net:+.3f} medMDD={med_mdd:.3f} | "
            f"best {best['id']}({best['axis_a']},{best['axis_b']}) net={b['net_return']:+.3f} "
            f"2x={x['net_return']:+.3f} dly={y['net_return']:+.3f} mdd={b['mdd']:.3f} sh={b['sharpe']:+.2f} "
            f"b18={b['2018_relative']:+.3f} flt={best['flatness']} corrBH={c_bh['corr']:.2f}"
        )

    print("\n--- Group (b): BTC -> US ETF (2011-08-01..2018-10-26, 79 cells, QQQ-free) ---")
    for bname, bsc in payload["group_b"]["baselines"].items():
        b = bsc["base"]
        print(
            f"  BASE {bname:24s} net={b['net_return']:+.3f} mdd={b['max_drawdown']:.3f} "
            f"sh={b['sharpe']:+.2f} b18={b['bear_relative'][2018]:+.3f}"
        )
    for fam, fd in payload["group_b"]["families"].items():
        cells = fd["cells"]
        best = max(cells, key=lambda c: c["paths"]["base"]["net_return"])
        med_net = float(np.median([c["paths"]["base"]["net_return"] for c in cells]))
        med_mdd = float(np.median([c["paths"]["base"]["max_drawdown"] for c in cells]))
        n_flg = sum(c["flag_no2008"] for c in cells)
        b = best["paths"]["base"]
        x = best["paths"]["cost_2x"]
        y = best["paths"]["delay_1bar"]
        inc_p = best["inc_vs_pureief"]
        inc_s = best["inc_vs_spy"]
        print(
            f"  {fam:26s} n={len(cells):2d} flg18={n_flg:2d} medNet={med_net:+.3f} medMDD={med_mdd:.3f} | "
            f"best {best['id']} net={b['net_return']:+.3f} 2x={x['net_return']:+.3f} dly={y['net_return']:+.3f} "
            f"mdd={b['max_drawdown']:.3f} sh={b['sharpe']:+.2f} b18={b['bear_relative'][2018]:+.3f} "
            f"corrSPY={inc_s['corr']:.2f} corrPIEF={inc_p['corr']:.2f} "
            f"combo50MDD(PIEF)={inc_p['combo_50_50']['mdd']:.3f}(vs {inc_p['b']['mdd']:.3f})"
        )


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    out_path = require_within_trading_data(args.out)
    if out_path.exists():
        raise SystemExit(f"output already exists: {out_path}")

    _, _, us_adj_o, us_adj_c, us_qa = load_us_train_panel()
    btc_cm, btc_cm_qa = load_btc_coinmetrics_train(cutoff=US_TRAIN_CUTOFF)
    spot_panel, spot_qa = load_binance_spot_btc_eth_overlap()

    # Load frozen NEWI-37 (Coin TRAIN <= 2023-11-06 only, ZERO US holdout) for exact overlap proof
    coin_panels, _ = hx_coin.load_panels()
    refs = hx_coin.build_references(coin_panels)
    i37_nav = refs["i37_05"]
    i37_range = [i37_nav.index[0].strftime("%Y-%m-%d"), i37_nav.index[-1].strftime("%Y-%m-%d")]

    fams_a, base_a, cal_a = evaluate_group_a(PLUGINS_US_TO_CRYPTO, spot_panel, us_adj_c, i37_nav)
    fams_b, base_b, cal_b = evaluate_group_b(PLUGINS_BTC_TO_US, us_adj_o, us_adj_c, btc_cm, i37_nav)

    cells_a = sum(f["settings"] for f in fams_a.values())
    cells_b = sum(f["settings"] for f in fams_b.values())
    total_cells = cells_a + cells_b

    payload = {
        "lane": "H7",
        "harness": "h7_cross_mkt",
        "scope": "TRAIN_ONLY_NOT_G",
        "exploratory": True,
        "us_train_cutoff": US_TRAIN_CUTOFF.strftime("%Y-%m-%d"),
        "coin_train_cutoff": COIN_TRAIN_CUTOFF.strftime("%Y-%m-%d"),
        "cells_counted_in_denominator": int(total_cells),
        "cells_breakdown": {"group_a_us_to_crypto_spot_overlap": int(cells_a), "group_b_btc_to_us": int(cells_b)},
        "holdout_block_status": {
            "um_2020_2023_us_gated": "HOLDOUT_BLOCKED",
            "newi37_direct_comparison": "HOLDOUT_BLOCKED_NO_DATE_OVERLAP",
            "us_train_range": [us_adj_c.index[0].strftime("%Y-%m-%d"), us_adj_c.index[-1].strftime("%Y-%m-%d")],
            "um_and_newi37_train_range": i37_range,
            "overlap_days_us_train_vs_newi37": 0,
            "us_holdout_bytes_read": 0,
            "reason": (
                "US TRAIN ends 2018-10-26 while Binance UM 15 and frozen NEWI-37 begin 2020-11-01 "
                "(0 overlapping days). Evaluating US signals on UM 2020-11..2023-11 would violate "
                "the US holdout firewall (> 2018-10-26) and Yahoo ToS research-use hold."
            ),
        },
        "data_quality": {
            "us_etf": us_qa,
            "btc_coinmetrics": btc_cm_qa,
            "binance_spot_btc_eth_overlap": spot_qa,
        },
        "group_a": {
            "calendar_alignment": cal_a,
            "baselines": base_a,
            "families": fams_a,
        },
        "group_b": {
            "calendar_alignment": cal_b,
            "baselines": base_b,
            "families": fams_b,
        },
    }

    text = json.dumps(payload, allow_nan=False) + "\n"
    lane_s.write_output(out_path, text)
    digest = sha256(text.encode("utf-8")).hexdigest()
    print_summary(payload)
    print(f"\nWROTE {out_path} ({len(text)} bytes, sha256={digest[:12]})")


if __name__ == "__main__":
    main()
