"""Core simulation, statistics, null tests, and ledger execution for Lane B CR- V1."""

from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import io
import json
from math import ceil, isfinite, log, sqrt
import os
from pathlib import Path
from random import Random
from statistics import NormalDist, correlation, mean, stdev
from typing import Callable, Mapping, Sequence

import numpy as np

from cr_common_v1 import (
    BAR_MS,
    BASE_SIDE_COST,
    DAY_END,
    DAY_MS,
    DAY_START,
    GRID_12,
    GRID_MS,
    H_GRID,
    HERE,
    INTERIOR_SETTINGS,
    K_LEGS,
    MIN_UNIVERSE,
    MINUTE_MS,
    N_BARS,
    N_DAYS,
    N_EFF_DEFAULT,
    POLICIES,
    RunInvalid,
    SEED,
    SLOT_WEIGHT,
    STRESS_SIDE_COST,
    SYMBOLS_30,
    SymbolPanel,
    LoadedTrainData,
    W_GRID,
    WARMUP_BARS,
    funding_range,
    load_train_data,
    verify_prereg_document,
)
from metrics import curve_metrics, trade_metrics
from research_paths import (
    create_exclusive_data_file,
    require_trading_data_dir,
    require_within_repository,
    require_within_trading_data,
)

DAY_2022_START = 18993  # 2022-01-01 UTC
DAY_2022_END = 19357    # 2022-12-31 UTC
BOOTSTRAP_REPS = 250_000
BOOTSTRAP_BLOCK = 3
RANDOM_VALID_TARGET = 200
RANDOM_MAX_ATTEMPTS = 400
CIRCULAR_VALID_TARGET = 1000
CIRCULAR_MAX_ATTEMPTS = 2000


@dataclass
class _OpenLeg:
    cycle_id: int
    symbol: str
    sign: int
    entry_idx: int
    entry_price: float
    scheduled_exit_idx: int
    exit_deferred: bool = False


@dataclass(frozen=True)
class ClosedLeg:
    cycle_id: int
    symbol: str
    sign: int
    entry_idx: int
    entry_price: float
    actual_exit_idx: int  # -1 for END_FAIL
    exit_price: float
    eval_ts: int
    is_end_fail: bool
    exit_deferred: bool


def select_candidates(
    scores: Mapping[str, float], *, reverse_for_basis: bool
) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """Single total order selection guaranteeing strictly disjoint K=3 long/short sets."""
    if len(scores) < MIN_UNIVERSE:
        return None
    ordered = sorted(scores, key=lambda s: (-scores[s], s))
    top_k = tuple(ordered[:K_LEGS])
    bot_k = tuple(ordered[-1 : -(K_LEGS + 1) : -1])
    if reverse_for_basis:
        return bot_k, top_k  # long lowest basis, short highest basis
    return top_k, bot_k      # long highest flow divergence, short lowest


def _end_fail_valuation(panel: SymbolPanel, entry_idx: int) -> tuple[float, int]:
    for u in range(N_BARS - 1, entry_idx - 1, -1):
        if panel.um_complete[u]:
            return float(panel.um_close[u]), GRID_MS[u] + BAR_MS
    for u in range(N_BARS - 1, entry_idx - 1, -1):
        ts = int(panel.um_bar_last_1m_ts[u])
        if ts >= 0:
            return float(panel.um_bar_last_1m_close[u]), ts + MINUTE_MS
    raise RunInvalid(f"END_FAIL leg for {panel.symbol} has no finite valuation bar")


def _simulate_legs(
    data: LoadedTrainData,
    selections: Mapping[int, tuple[tuple[str, ...], tuple[str, ...]] | None],
    *,
    horizon: int,
    delay: int,
) -> dict[str, object]:
    """Execute §4-1 priority rules (exits -> entries -> END_FAIL) without lookahead."""
    entry_map: dict[int, tuple[int, int]] = {}
    sched_exits: set[int] = set()
    right_censored = 0
    m = 0
    while True:
        sig_idx = WARMUP_BARS - 1 + m * horizon
        if sig_idx >= N_BARS:
            break
        e_idx = sig_idx + 1 + delay
        x_idx = e_idx + horizon
        if x_idx >= N_BARS:
            right_censored += 1
            break
        entry_map[e_idx] = (m, x_idx)
        sched_exits.add(x_idx)
        m += 1

    key_bars = sorted(set(entry_map) | sched_exits)
    key_pos = 0
    n_keys = len(key_bars)

    open_legs: dict[str, _OpenLeg] = {}
    closed: list[ClosedLeg] = []
    counts = {
        "n_eligible_cycles": 0,
        "skipped_thin_universe": 0,
        "right_censored": right_censored,
        "skipped_deferred_overlap": 0,
        "skipped_slot_cap": 0,
        "entry_missing": 0,
        "exit_deferred_legs": 0,
        "end_fail": 0,
    }
    eligible_cycle_ids: list[int] = []
    slot_occ_sum = 0.0
    slot_occ_max = 0.0
    prev_t = 0
    prev_occ = 0.0

    # Event-driven loop: bit-identical to iterating t = 0..N_BARS-1
    t = 0
    while t < N_BARS:
        has_deferred = any(lg.exit_deferred for lg in open_legs.values())
        if not has_deferred:
            while key_pos < n_keys and key_bars[key_pos] < t:
                key_pos += 1
            if key_pos >= n_keys:
                break
            t = key_bars[key_pos]
        if t > prev_t:
            slot_occ_sum += prev_occ * (t - prev_t)
            prev_t = t

        # Priority 1: Exits first
        if open_legs:
            for sym in sorted(list(open_legs)):
                leg = open_legs[sym]
                if leg.scheduled_exit_idx <= t:
                    eo = data.panels[sym].um_exec_open[t]
                    if isfinite(eo):
                        closed.append(ClosedLeg(
                            leg.cycle_id, sym, leg.sign, leg.entry_idx, leg.entry_price,
                            t, float(eo), GRID_MS[t], False, leg.exit_deferred,
                        ))
                        if leg.exit_deferred:
                            counts["exit_deferred_legs"] += 1
                        del open_legs[sym]
                    else:
                        leg.exit_deferred = True

        # Priority 2: Entries second
        if t in entry_map:
            cid, sched_x = entry_map[t]
            sel = selections.get(cid)
            if sel is None:
                counts["skipped_thin_universe"] += 1
            else:
                counts["n_eligible_cycles"] += 1
                eligible_cycle_ids.append(cid)
                long_cands, short_cands = sel
                open_l = sum(1 for lg in open_legs.values() if lg.sign == 1)
                open_s = sum(1 for lg in open_legs.values() if lg.sign == -1)
                for cands, sign, free_dir in (
                    (long_cands, 1, max(0, K_LEGS - open_l)),
                    (short_cands, -1, max(0, K_LEGS - open_s)),
                ):
                    assigned = 0
                    for sym in cands:
                        if sym in open_legs:
                            counts["skipped_deferred_overlap"] += 1
                        elif assigned >= free_dir:
                            counts["skipped_slot_cap"] += 1
                        else:
                            assigned += 1
                            eo = data.panels[sym].um_exec_open[t]
                            if not isfinite(eo):
                                counts["entry_missing"] += 1
                            else:
                                open_legs[sym] = _OpenLeg(cid, sym, sign, t, float(eo), sched_x)

        prev_occ = len(open_legs) * SLOT_WEIGHT
        if prev_occ > slot_occ_max:
            slot_occ_max = prev_occ
        slot_occ_sum += prev_occ
        prev_t = t + 1
        t += 1

    if prev_t < N_BARS:
        slot_occ_sum += prev_occ * (N_BARS - prev_t)

    # Priority 3: END_FAIL at final bar L = N_BARS - 1
    for sym in sorted(list(open_legs)):
        leg = open_legs[sym]
        px, eval_ts = _end_fail_valuation(data.panels[sym], leg.entry_idx)
        closed.append(ClosedLeg(
            leg.cycle_id, sym, leg.sign, leg.entry_idx, leg.entry_price,
            -1, px, eval_ts, True, leg.exit_deferred,
        ))
        counts["end_fail"] += 1

    return {
        "closed": closed,
        "counts": counts,
        "eligible_cycle_ids": eligible_cycle_ids,
        "mean_slot_occupancy": slot_occ_sum / N_BARS,
        "max_slot_occupancy": slot_occ_max,
    }


def _eval_leg_funding(
    panel: SymbolPanel, leg: ClosedLeg, policy: str
) -> tuple[float, list[tuple[int, float]]] | None:
    """Evaluate funding cashflow for a closed leg; return None if funding_unscorable."""
    entry_ts = GRID_MS[leg.entry_idx]
    exit_ts = leg.eval_ts
    if policy == "signed_strict":
        evs = funding_range(panel, entry_ts, exit_ts, include_lo=False)
        for ev in evs:
            if ev.coverage_gap or ev.mark_price is None:
                return None
        items = [(ev.timestamp, -leg.sign * ev.rate * ev.mark_price / leg.entry_price) for ev in evs]
        return sum(v for _, v in items), items
    if policy == "adverse_only":
        evs = funding_range(panel, entry_ts, exit_ts, include_lo=True)
        for ev in evs:
            if ev.coverage_gap or ev.mark_price is None:
                return None
        items = []
        total = 0.0
        for ev in evs:
            if entry_ts < ev.timestamp < exit_ts:
                cf = -leg.sign * ev.rate * ev.mark_price / leg.entry_price
                items.append((ev.timestamp, cf))
                total += cf
            elif leg.sign * ev.rate > 0.0:
                cf = -leg.sign * ev.rate * ev.mark_price / leg.entry_price
                items.append((ev.timestamp, cf))
                total += cf
        return total, items
    raise ValueError(f"unknown funding policy: {policy}")


def _worse_opt(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return min(a, b)


def _compute_daily_and_exposure(
    data: LoadedTrainData,
    scored_legs: Sequence[tuple[ClosedLeg, float, list[tuple[int, float]]]],
    side_cost: float,
    expected_cum_net: float,
) -> tuple[list[float], dict[str, float]]:
    """Build exact 1,406-day UTC MtM curve with reconciliation assertion and NAV exposure."""
    daily = np.zeros(N_DAYS, dtype=np.float64)
    gross_mtm = np.zeros(N_DAYS, dtype=np.float64)
    net_mtm = np.zeros(N_DAYS, dtype=np.float64)
    for leg, _net, f_items in scored_legs:
        panel = data.panels[leg.symbol]
        entry_ts = GRID_MS[leg.entry_idx]
        entry_day = entry_ts // DAY_MS
        exit_day = (leg.eval_ts - 1) // DAY_MS if leg.is_end_fail else leg.eval_ts // DAY_MS
        prev = leg.entry_price
        for d in range(entry_day, exit_day + 1):
            mark = leg.exit_price if d == exit_day else panel.um_day_last_close.get(d, prev)
            idx = d - DAY_START
            daily[idx] += SLOT_WEIGHT * leg.sign * (mark - prev) / leg.entry_price
            if d < exit_day:
                notional = SLOT_WEIGHT * (mark / leg.entry_price)
                gross_mtm[idx] += notional
                net_mtm[idx] += leg.sign * notional
            prev = mark
        daily[entry_day - DAY_START] -= SLOT_WEIGHT * side_cost
        daily[exit_day - DAY_START] -= SLOT_WEIGHT * side_cost
        for t_f, cf in f_items:
            f_idx = (t_f // DAY_MS) - DAY_START
            if not (0 <= f_idx < N_DAYS):
                raise RunInvalid(f"funding day out of TRAIN axis: {t_f}")
            daily[f_idx] += SLOT_WEIGHT * cf

    total_daily = float(np.sum(daily))
    if abs(total_daily - expected_cum_net) > 1e-9:
        raise RunInvalid(f"daily MtM reconciliation failed: {total_daily} vs {expected_cum_net}")

    # Compute NAV-relative MTM exposure
    nav = np.ones(N_DAYS, dtype=np.float64)
    cur = 1.0
    for i in range(N_DAYS):
        cur += daily[i]
        nav[i] = cur
    pos_nav = nav > 0
    if np.any(pos_nav):
        g_nav = gross_mtm[pos_nav] / nav[pos_nav]
        n_nav = net_mtm[pos_nav] / nav[pos_nav]
        exp_stats = {
            "mean_mtm_gross_nav": float(np.mean(g_nav)),
            "max_mtm_gross_nav": float(np.max(g_nav)),
            "mean_mtm_net_nav": float(np.mean(n_nav)),
            "max_abs_mtm_net_nav": float(np.max(np.abs(n_nav))),
        }
    else:
        exp_stats = {
            "mean_mtm_gross_nav": 0.0, "max_mtm_gross_nav": 0.0,
            "mean_mtm_net_nav": 0.0, "max_abs_mtm_net_nav": 0.0,
        }
    return daily.tolist(), exp_stats


def _basis_conv_diag(data: LoadedTrainData, c_legs: Sequence[ClosedLeg]) -> dict[str, object]:
    """Compute BASIS §4-2 directional basis shift and abs narrowing rate on completed_legs_C(p)."""
    n_total = len(c_legs)
    if n_total == 0:
        return {
            "n_total": 0, "n_missing": 0, "n_valid": 0,
            "missing_rate": None, "mean_conv_bps": None,
            "positive_shift_rate": None, "abs_narrowing_rate": None,
        }
    convs: list[float] = []
    narrowed = 0
    n_missing = 0
    for leg in c_legs:
        panel = data.panels[leg.symbol]
        sp_e = panel.spot_exec_open[leg.entry_idx]
        sp_x = panel.spot_exec_open[leg.actual_exit_idx]
        if not (isfinite(sp_e) and sp_e > 0 and isfinite(sp_x) and sp_x > 0):
            n_missing += 1
            continue
        b_e = log(leg.entry_price / float(sp_e))
        b_x = log(leg.exit_price / float(sp_x))
        convs.append(leg.sign * (b_x - b_e))
        if abs(b_x) < abs(b_e):
            narrowed += 1
    n_valid = len(convs)
    if n_valid == 0:
        return {
            "n_total": n_total, "n_missing": n_missing, "n_valid": 0,
            "missing_rate": 1.0, "mean_conv_bps": None,
            "positive_shift_rate": None, "abs_narrowing_rate": None,
        }
    return {
        "n_total": n_total,
        "n_missing": n_missing,
        "n_valid": n_valid,
        "missing_rate": n_missing / n_total,
        "mean_conv_bps": mean(convs) * 10_000.0,
        "positive_shift_rate": sum(1 for v in convs if v > 0.0) / n_valid,
        "abs_narrowing_rate": narrowed / n_valid,
    }


def _year_half_concentration(daily_pnl: Sequence[float]) -> dict[str, object]:
    total = sum(daily_pnl)
    annual: dict[int, float] = defaultdict(float)
    half_year: dict[str, float] = defaultdict(float)
    for idx, val in enumerate(daily_pnl):
        dt = datetime.fromtimestamp((DAY_START + idx) * DAY_MS / 1000.0, tz=timezone.utc)
        annual[dt.year] += val
        hy = f"{dt.year}H{1 if dt.month <= 6 else 2}"
        half_year[hy] += val
    if total <= 0:
        return {
            "annual_pnl": dict(sorted(annual.items())),
            "half_year_pnl": dict(sorted(half_year.items())),
            "max_year_share": None,
            "max_half_year_share": None,
        }
    y_shares = {k: v / total for k, v in annual.items()}
    h_shares = {k: v / total for k, v in half_year.items()}
    return {
        "annual_pnl": dict(sorted(annual.items())),
        "half_year_pnl": dict(sorted(half_year.items())),
        "max_year_share": max(y_shares.values()),
        "max_half_year_share": max(h_shares.values()),
    }


def _top3_exclusion(leg_records: Sequence[tuple[str, float]]) -> dict[str, object]:
    by_sym: dict[str, float] = defaultdict(float)
    for sym, net in leg_records:
        by_sym[sym] += net
    top3 = [s for s, _ in sorted(by_sym.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
    top3_set = set(top3)
    rem = [net for sym, net in leg_records if sym not in top3_set]
    tm = trade_metrics(rem)
    return {
        "excluded_symbols": top3,
        "remaining_legs": tm.count,
        "leg_expectancy_bps": tm.expectancy_bps,
        "leg_pf": tm.profit_factor,
    }


def moving_block_bootstrap_p(
    returns: Sequence[float], *, block_len: int = BOOTSTRAP_BLOCK,
    reps: int = BOOTSTRAP_REPS, seed: int = SEED,
) -> tuple[float, float]:
    """Compute one-sided normal p and null-centered circular moving-block bootstrap p."""
    arr = np.asarray(returns, dtype=np.float64)
    n = len(arr)
    if n < 2 or not np.all(np.isfinite(arr)) or float(np.ptp(arr)) == 0.0:
        return 1.0, 1.0
    obs_mean = float(np.mean(arr))
    sd = float(np.std(arr, ddof=1))
    if not isfinite(sd) or sd <= 0.0:
        return 1.0, 1.0
    z = obs_mean / (sd / sqrt(n))
    p_norm = 1.0 - NormalDist().cdf(z)
    centered = arr - obs_mean
    # Vectorized circular block bootstrap in chunks to bound peak RAM
    n_blocks = ceil(n / block_len)
    rng = np.random.default_rng(seed)
    offsets = np.arange(block_len, dtype=np.int64)
    exceed = 0
    chunk = 10_000
    done = 0
    while done < reps:
        bs = min(chunk, reps - done)
        starts = rng.integers(0, n, size=(bs, n_blocks))
        idx = (starts[:, :, None] + offsets[None, None, :]) % n
        idx = idx.reshape(bs, n_blocks * block_len)[:, :n]
        boot_means = np.mean(centered[idx], axis=1)
        exceed += int(np.sum(boot_means >= obs_mean))
        done += bs
    p_boot = (1 + exceed) / (reps + 1)
    return float(p_norm), float(p_boot)


def btc_2022_benchmark(data: LoadedTrainData) -> dict[str, float | None]:
    """Compute 2022 BTCUSDT buy-and-hold return from the already-loaded TRAIN panel."""
    btc = data.panels.get("BTCUSDT")
    if btc is None:
        return {"um_2022": None, "spot_2022": None}
    def _ret(day_close: Mapping[int, float]) -> float | None:
        p0 = day_close.get(DAY_2022_START - 1)
        p1 = day_close.get(DAY_2022_END)
        if p0 is None or p1 is None or p0 <= 0:
            return None
        return p1 / p0 - 1.0
    return {"um_2022": _ret(btc.um_day_last_close), "spot_2022": _ret(btc.spot_day_last_close)}


def score_simulation(
    data: LoadedTrainData,
    sim: Mapping[str, object],
    *,
    side_cost: float,
    policies: Sequence[str] = POLICIES,
    include_daily: bool = True,
    include_conv: bool = False,
    include_bootstrap: bool = False,
    funding_cache: dict[tuple[str, int, int, int, str], float | None] | None = None,
) -> dict[str, dict[str, object]]:
    """Score a simulated leg path under requested funding policies with exact sample matching."""
    closed: Sequence[ClosedLeg] = sim["closed"]  # type: ignore[assignment]
    counts: dict[str, int] = sim["counts"]       # type: ignore[assignment]
    n_elig = counts["n_eligible_cycles"]
    sched_legs = 2 * K_LEGS * n_elig
    by_cycle: dict[int, list[int]] = defaultdict(list)
    for idx, leg in enumerate(closed):
        by_cycle[leg.cycle_id].append(idx)

    out: dict[str, dict[str, object]] = {}
    for policy in policies:
        unscorable_cycles: set[int] = set()
        unscorable_legs_total = 0
        unscorable_legs_non_ef = 0
        leg_eval: dict[int, tuple[float, list[tuple[int, float]], float]] = {}
        for idx, leg in enumerate(closed):
            if funding_cache is not None and not include_daily:
                ckey = (leg.symbol, leg.entry_idx, leg.eval_ts, leg.sign, policy)
                if ckey not in funding_cache:
                    res = _eval_leg_funding(data.panels[leg.symbol], leg, policy)
                    funding_cache[ckey] = None if res is None else res[0]
                f_val = funding_cache[ckey]
                if f_val is None:
                    unscorable_cycles.add(leg.cycle_id)
                    unscorable_legs_total += 1
                    if not leg.is_end_fail:
                        unscorable_legs_non_ef += 1
                else:
                    gross = leg.sign * (leg.exit_price / leg.entry_price - 1.0)
                    leg_eval[idx] = (gross + f_val - 2.0 * side_cost, [], gross - 2.0 * side_cost)
                continue
            res = _eval_leg_funding(data.panels[leg.symbol], leg, policy)
            if res is None:
                unscorable_cycles.add(leg.cycle_id)
                unscorable_legs_total += 1
                if not leg.is_end_fail:
                    unscorable_legs_non_ef += 1
            else:
                f_ret, f_items = res
                gross = leg.sign * (leg.exit_price / leg.entry_price - 1.0)
                net = gross + f_ret - 2.0 * side_cost
                po_net = gross - 2.0 * side_cost
                leg_eval[idx] = (net, f_items, po_net)

        impaired = (
            counts["skipped_deferred_overlap"]
            + counts["skipped_slot_cap"]
            + counts["entry_missing"]
            + counts["end_fail"]
            + unscorable_legs_non_ef
        )
        x5_rate = (impaired / sched_legs) if sched_legs > 0 else 1.0
        x5_fail = (n_elig == 0) or (x5_rate > 0.05)

        # Build C and C+E cycle samples excluding any cycle with >=1 funding_unscorable leg
        c_rets, ce_rets = [], []
        c_po_rets, ce_po_rets = [], []
        c_leg_nets, ce_leg_nets = [], []
        ce_leg_pairs: list[tuple[str, float]] = []
        scored_daily_legs: list[tuple[ClosedLeg, float, list[tuple[int, float]]]] = []
        c_completed_legs: list[ClosedLeg] = []
        excluded_sibling_legs = 0

        for cid in sim["eligible_cycle_ids"]:  # type: ignore[index]
            c_indices = by_cycle.get(cid, [])
            if cid in unscorable_cycles:
                excluded_sibling_legs += sum(1 for i in c_indices if i in leg_eval)
                continue
            if not c_indices:
                continue
            has_ef = any(closed[i].is_end_fail for i in c_indices)
            cyc_net = 0.0
            cyc_po = 0.0
            for i in c_indices:
                lg = closed[i]
                net, f_items, po_net = leg_eval[i]
                cyc_net += SLOT_WEIGHT * net
                cyc_po += SLOT_WEIGHT * po_net
                ce_leg_nets.append(net)
                ce_leg_pairs.append((lg.symbol, net))
                scored_daily_legs.append((lg, net, f_items))
                if not has_ef:
                    c_leg_nets.append(net)
                    c_completed_legs.append(lg)
            ce_rets.append(cyc_net)
            ce_po_rets.append(cyc_po)
            if not has_ef:
                c_rets.append(cyc_net)
                c_po_rets.append(cyc_po)

        tm_c = trade_metrics(c_rets)
        tm_ce = trade_metrics(ce_rets)
        tm_po_c = trade_metrics(c_po_rets)
        tm_po_ce = trade_metrics(ce_po_rets)
        cum_net = sum(ce_rets)
        cum_net_po = sum(ce_po_rets)

        rec: dict[str, object] = {
            "x5_fail": x5_fail,
            "x5_impaired": impaired,
            "scheduled_legs": sched_legs,
            "x5_rate": x5_rate,
            "funding_unscorable_legs": unscorable_legs_total,
            "funding_unscorable_cycles": len(unscorable_cycles),
            "excluded_sibling_legs": excluded_sibling_legs,
            "n_completed_cycles": tm_c.count,
            "n_ce_cycles": tm_ce.count,
            "cum_net": cum_net,
            "cycle_pf": _worse_opt(tm_c.profit_factor, tm_ce.profit_factor),
            "cycle_ev_bps": _worse_opt(tm_c.expectancy_bps, tm_ce.expectancy_bps),
            "cycle_win_rate": tm_c.win_rate,
            "cycle_wilson_lower_95": tm_c.wilson_lower_95,
            "cycle_breakeven_win_rate": tm_c.breakeven_win_rate,
            "price_only": {
                "cum_net": cum_net_po,
                "cycle_pf": _worse_opt(tm_po_c.profit_factor, tm_po_ce.profit_factor),
                "cycle_ev_bps": _worse_opt(tm_po_c.expectancy_bps, tm_po_ce.expectancy_bps),
            },
        }
        if include_daily:
            daily_pnl, exp_stats = _compute_daily_and_exposure(
                data, scored_daily_legs, side_cost, cum_net
            )
            cm = curve_metrics(daily_pnl, 365)
            tm_leg = trade_metrics(ce_leg_nets)
            conc = _year_half_concentration(daily_pnl)
            ret_2022 = sum(daily_pnl[DAY_2022_START - DAY_START : DAY_2022_END - DAY_START + 1])
            rec.update({
                "daily_pnl": daily_pnl,
                "mdd": cm.max_drawdown,
                "annualized_sharpe": cm.annualized_sharpe,
                "solvent": cm.solvent,
                "return_2022": ret_2022,
                "concentration": conc,
                "exposure_nav": exp_stats,
                "leg_metrics_ce": {
                    "count": tm_leg.count,
                    "expectancy_bps": tm_leg.expectancy_bps,
                    "pf": tm_leg.profit_factor,
                    "wilson_lower_95": tm_leg.wilson_lower_95,
                    "breakeven_win_rate": tm_leg.breakeven_win_rate,
                },
                "top3_excl": _top3_exclusion(ce_leg_pairs),
            })
        if include_conv:
            rec["basis_conv_diag"] = _basis_conv_diag(data, c_completed_legs)
        if include_bootstrap:
            p_norm, p_boot = moving_block_bootstrap_p(ce_rets)
            rec["p_norm"] = p_norm
            rec["p_boot"] = p_boot
        out[policy] = rec
    return out


def build_selections_from_matrix(
    signal_matrix: Mapping[str, np.ndarray],
    symbols: Sequence[str],
    *,
    horizon: int,
    delay: int,
    reverse_for_basis: bool,
) -> dict[int, tuple[tuple[str, ...], tuple[str, ...]] | None]:
    """Select long/short candidates on all non-censored rebalance bars."""
    selections: dict[int, tuple[tuple[str, ...], tuple[str, ...]] | None] = {}
    m = 0
    while True:
        sig_idx = WARMUP_BARS - 1 + m * horizon
        if sig_idx >= N_BARS:
            break
        if sig_idx + 1 + delay + horizon >= N_BARS:
            break
        scores = {}
        for s in symbols:
            val = float(signal_matrix[s][sig_idx])
            if isfinite(val):
                scores[s] = val
        selections[m] = select_candidates(scores, reverse_for_basis=reverse_for_basis)
        m += 1
    return selections


def run_null_tests(
    data: LoadedTrainData,
    signal_matrix: Mapping[str, np.ndarray],
    *,
    horizon: int,
    reverse_for_basis: bool,
    seed: int = SEED,
) -> dict[str, object]:
    """Run paired Random Entry (200/400) and Circular Shift (1000/2000) nulls."""
    ordered_syms = tuple(sorted(data.symbols))
    # Pre-identify non-censored eligible cycles (identical eligible sets for random entry)
    eligible_pools: list[tuple[int, tuple[str, ...]]] = []
    m = 0
    while True:
        sig_idx = WARMUP_BARS - 1 + m * horizon
        if sig_idx >= N_BARS or sig_idx + 1 + horizon >= N_BARS:
            break
        pool = tuple(s for s in ordered_syms if isfinite(float(signal_matrix[s][sig_idx])))
        if len(pool) >= MIN_UNIVERSE:
            eligible_pools.append((m, pool))
        m += 1

    # 1. Random Entry (shared draws across both policies)
    f_cache: dict[tuple[str, int, int, int, str], float | None] = {}
    rng_rand = Random(seed)
    rand_nets: dict[str, list[float]] = {p: [] for p in POLICIES}
    rand_attempts = 0
    rand_invalid = 0
    while len(rand_nets["adverse_only"]) < RANDOM_VALID_TARGET and rand_attempts < RANDOM_MAX_ATTEMPTS:
        rand_attempts += 1
        sels: dict[int, tuple[tuple[str, ...], tuple[str, ...]] | None] = {}
        for cid, pool in eligible_pools:
            picked = rng_rand.sample(pool, 2 * K_LEGS)
            sels[cid] = (tuple(picked[:K_LEGS]), tuple(picked[K_LEGS:]))
        sim = _simulate_legs(data, sels, horizon=horizon, delay=0)
        scored = score_simulation(data, sim, side_cost=BASE_SIDE_COST, include_daily=False, funding_cache=f_cache)
        if any(scored[p]["x5_fail"] for p in POLICIES):
            rand_invalid += 1
            continue
        for p in POLICIES:
            rand_nets[p].append(float(scored[p]["cum_net"]))

    # 2. Circular Shift (alphabetical symbol order, shared shifts across both policies)
    rng_circ = Random(seed)
    finite_idx = {s: np.flatnonzero(np.isfinite(signal_matrix[s])) for s in ordered_syms}
    unshifted_short = [s for s in ordered_syms if len(finite_idx[s]) < 4]
    circ_nets: dict[str, list[float]] = {p: [] for p in POLICIES}
    circ_attempts = 0
    circ_invalid = 0
    while len(circ_nets["adverse_only"]) < CIRCULAR_VALID_TARGET and circ_attempts < CIRCULAR_MAX_ATTEMPTS:
        circ_attempts += 1
        shifted: dict[str, np.ndarray] = {}
        for s in ordered_syms:  # strict ascending alphabetical order
            orig = signal_matrix[s]
            idx = finite_idx[s]
            ls = len(idx)
            if ls < 4:
                shifted[s] = orig
                continue
            if ls >= 41:
                ks = rng_circ.randint(20, ls - 20)
            else:
                ms = max(1, ls // 4)
                ks = rng_circ.randint(ms, ls - ms)
            arr = np.full(N_BARS, np.nan, dtype=np.float64)
            # shifted[idx[j]] = orig[idx[(j - ks) % ls]] == np.roll(orig[idx], ks)
            arr[idx] = np.roll(orig[idx], ks)
            shifted[s] = arr
        sels = build_selections_from_matrix(
            shifted, ordered_syms, horizon=horizon, delay=0, reverse_for_basis=reverse_for_basis
        )
        sim = _simulate_legs(data, sels, horizon=horizon, delay=0)
        scored = score_simulation(data, sim, side_cost=BASE_SIDE_COST, include_daily=False, funding_cache=f_cache)
        if any(scored[p]["x5_fail"] for p in POLICIES):
            circ_invalid += 1
            continue
        for p in POLICIES:
            circ_nets[p].append(float(scored[p]["cum_net"]))

    def _summarize(nets: Mapping[str, list[float]], target: int, attempts: int, inv: int) -> dict[str, object]:
        out: dict[str, object] = {
            "valid": len(nets["adverse_only"]), "target": target,
            "attempts": attempts, "invalid": inv,
            "complete": len(nets["adverse_only"]) == target,
        }
        for p in POLICIES:
            vals = sorted(nets[p])
            out[p] = {
                "p95": vals[ceil(0.95 * target) - 1] if len(vals) == target else None,
                "mean": mean(vals) if vals else None,
            }
        return out

    return {
        "random_entry": _summarize(rand_nets, RANDOM_VALID_TARGET, rand_attempts, rand_invalid),
        "circular_shift": {
            **_summarize(circ_nets, CIRCULAR_VALID_TARGET, circ_attempts, circ_invalid),
            "unshifted_short_symbols": unshifted_short,
        },
    }


def _plateau_ratio(
    setting: tuple[int, int], returns_by_setting: Mapping[tuple[int, int], float | None]
) -> float | None:
    w, h = setting
    wi, hi = W_GRID.index(w), H_GRID.index(h)
    neighbors: list[tuple[int, int]] = []
    for dw in (-1, 1):
        if 0 <= wi + dw < len(W_GRID):
            neighbors.append((W_GRID[wi + dw], h))
    for dh in (-1, 1):
        if 0 <= hi + dh < len(H_GRID):
            neighbors.append((w, H_GRID[hi + dh]))
    win_ret = returns_by_setting.get(setting)
    if win_ret is None or not isfinite(win_ret) or win_ret <= 0.0 or not neighbors:
        return 0.0 if (win_ret is not None and win_ret <= 0.0) else None
    nb_vals = [returns_by_setting.get(nb) for nb in neighbors]
    if any(v is None or not isfinite(v) for v in nb_vals):
        return None
    good = sum(1 for v in nb_vals if v is not None and v >= 0.5 * win_ret)
    return good / len(neighbors)


def evaluate_family(
    family: str,
    data: LoadedTrainData,
    signal_builder: Callable[[LoadedTrainData, int], dict[str, np.ndarray]],
    *,
    reverse_for_basis: bool,
    require_price_only_gate: bool,
    n_eff: int = N_EFF_DEFAULT,
    run_nulls_on_x3_pass: bool = True,
) -> dict[str, object]:
    """Run all 12 settings, X5/X1-X4 discard cascade, nulls, plateau, and candidate gates."""
    btc_bench = btc_2022_benchmark(data)
    signals_by_w = {w: signal_builder(data, w) for w in W_GRID}
    rows: list[dict[str, object]] = []
    any_x5 = False

    for idx, (w, h) in enumerate(GRID_12, 1):
        sig_mat = signals_by_w[w]
        is_interior = (w, h) in INTERIOR_SETTINGS
        sels_d0 = build_selections_from_matrix(
            sig_mat, data.symbols, horizon=h, delay=0, reverse_for_basis=reverse_for_basis
        )
        sels_d1 = build_selections_from_matrix(
            sig_mat, data.symbols, horizon=h, delay=1, reverse_for_basis=reverse_for_basis
        )
        sim_d0 = _simulate_legs(data, sels_d0, horizon=h, delay=0)
        sim_d1 = _simulate_legs(data, sels_d1, horizon=h, delay=1)
        base = score_simulation(
            data, sim_d0, side_cost=BASE_SIDE_COST,
            include_daily=True, include_conv=require_price_only_gate,
            include_bootstrap=is_interior,
        )
        s1 = score_simulation(data, sim_d0, side_cost=STRESS_SIDE_COST, include_daily=False)
        s2 = score_simulation(data, sim_d1, side_cost=BASE_SIDE_COST, include_daily=False)
        setting_x5 = any(
            base[p]["x5_fail"] or s1[p]["x5_fail"] or s2[p]["x5_fail"] for p in POLICIES
        )
        if setting_x5:
            any_x5 = True
        rows.append({
            "trial_id": f"{family}-{idx:02d}",
            "setting": [w, h],
            "interior": is_interior,
            "x5_fail": setting_x5,
            "sim_counts_d0": sim_d0["counts"],
            "sim_counts_d1": sim_d1["counts"],
            "mean_slot_occupancy": sim_d0["mean_slot_occupancy"],
            "max_slot_occupancy": sim_d0["max_slot_occupancy"],
            "base": base,
            "stress_s1_2x": {p: {"cum_net": s1[p]["cum_net"], "x5_fail": s1[p]["x5_fail"]} for p in POLICIES},
            "stress_s2_delay": {p: {"cum_net": s2[p]["cum_net"], "x5_fail": s2[p]["x5_fail"]} for p in POLICIES},
        })

    # Compute plateau ratios for all cells per policy
    for p in POLICIES:
        ret_map = {
            tuple(r["setting"]): (None if r["x5_fail"] else float(r["base"][p]["cum_net"]))
            for r in rows
        }
        for r in rows:
            r.setdefault("plateau", {})[p] = _plateau_ratio(tuple(r["setting"]), ret_map)

    if any_x5:
        return _finish_result(family, "X5", "X5_DATA_OR_IMPAIRED", n_eff, btc_bench, rows, data, [])

    interior_rows = [r for r in rows if r["interior"]]
    # X1
    x1_pass = [
        r for r in interior_rows
        if all(r["base"][p]["n_completed_cycles"] >= 100 for p in POLICIES)
    ]
    if not x1_pass:
        return _finish_result(family, "X1", "X1_INTERIOR_LT_100", n_eff, btc_bench, rows, data, [])

    # X2 (with optional same-sample price_only hard gate for BASIS)
    x2_funding_pass = [
        r for r in x1_pass
        if all(
            (r["base"][p]["cycle_pf"] or 0.0) >= 1.30
            and (r["base"][p]["cycle_ev_bps"] or -1e9) >= 15.0
            for p in POLICIES
        )
    ]
    if require_price_only_gate:
        x2_pass = [
            r for r in x2_funding_pass
            if all(
                r["base"][p]["price_only"]["cum_net"] > 0.0
                and (r["base"][p]["price_only"]["cycle_pf"] or 0.0) >= 1.0
                and (r["base"][p]["price_only"]["cycle_ev_bps"] or -1e9) > 0.0
                for p in POLICIES
            )
        ]
        if not x2_pass:
            detail = "X2_FUNDING_DEPENDENT" if x2_funding_pass else "X2_CORE_EDGE_FAIL"
            return _finish_result(family, "X2", detail, n_eff, btc_bench, rows, data, [])
    else:
        x2_pass = x2_funding_pass
        if not x2_pass:
            return _finish_result(family, "X2", "X2_CORE_EDGE_FAIL", n_eff, btc_bench, rows, data, [])

    # X3
    x3_pass = [
        r for r in x2_pass
        if all(
            r["stress_s1_2x"][p]["cum_net"] > 0.0 and r["stress_s2_delay"][p]["cum_net"] > 0.0
            for p in POLICIES
        )
    ]
    if not x3_pass:
        return _finish_result(family, "X3", "X3_STRESS_FAIL", n_eff, btc_bench, rows, data, [])

    # X4 (nulls + plateau on X3 survivors)
    x4_pass = []
    for r in x3_pass:
        w, h = r["setting"]
        if run_nulls_on_x3_pass:
            r["nulls"] = run_null_tests(
                data, signals_by_w[w], horizon=h, reverse_for_basis=reverse_for_basis
            )
            null_ok = all(
                r["nulls"]["random_entry"]["complete"]
                and r["nulls"]["circular_shift"]["complete"]
                and r["base"][p]["cum_net"] > r["nulls"]["random_entry"][p]["p95"]
                and r["base"][p]["cum_net"] > r["nulls"]["circular_shift"][p]["p95"]
                for p in POLICIES
            )
        else:
            null_ok = False
        plat_ok = all((r["plateau"][p] or 0.0) >= 0.70 for p in POLICIES)
        if null_ok and plat_ok:
            x4_pass.append(r)

    if not x4_pass:
        return _finish_result(family, "X4", "X4_NULL_OR_PLATEAU_FAIL", n_eff, btc_bench, rows, data, [])

    # Candidate gates 1..7 (§6-4)
    bonf = 0.05 / n_eff
    btc_2022 = btc_bench["um_2022"]
    candidates = []
    for r in x4_pass:
        ok = True
        for p in POLICIES:
            b = r["base"][p]
            wl, be = b["cycle_wilson_lower_95"], b["cycle_breakeven_win_rate"]
            if wl is None or be is None or wl <= be:
                ok = False
            if not (b["cum_net"] > 0.0 and b["solvent"] and b["mdd"] < b["cum_net"] / 2.0
                    and (b["annualized_sharpe"] or -1e9) >= 1.0):
                ok = False
            if not (b["p_norm"] <= bonf and b["p_boot"] <= bonf):
                ok = False
            if btc_2022 is None or b["return_2022"] < btc_2022:
                ok = False
            y_share = b["concentration"]["max_year_share"]
            if y_share is None or y_share >= 0.50:
                ok = False
            t3 = b["top3_excl"]
            if (t3["leg_expectancy_bps"] or -1e9) < 15.0 or (t3["leg_pf"] or 0.0) < 1.30:
                ok = False
        if ok:
            candidates.append(r)
    return _finish_result(family, None, None, n_eff, btc_bench, rows, data, candidates)


def _finish_result(
    family: str, discard: str | None, detail: str | None, n_eff: int,
    btc_bench: Mapping[str, float | None], rows: list[dict[str, object]],
    data: LoadedTrainData, candidates: list[dict[str, object]],
) -> dict[str, object]:
    selected = None
    if candidates:
        candidates.sort(key=lambda r: (
            -min(r["base"]["adverse_only"]["cum_net"], r["base"]["signed_strict"]["cum_net"]),
            r["setting"][0],
        ))
        selected = candidates[0]["setting"]
    return {
        "family": family,
        "label": "TRAIN_ONLY_NOT_G",
        "review_note": "codex3 미승인 (독립 codex exec 검토)",
        "discard": discard,
        "discard_detail": detail,
        "n_eff": n_eff,
        "bonferroni_alpha": 0.05 / n_eff,
        "btc_2022_benchmark": dict(btc_bench),
        "rows": rows,
        "candidates": [r["setting"] for r in candidates],
        "selected_candidate": selected,
        "input_fingerprint_sha256": data.input_fingerprint_sha256,
        "input_fingerprint_status": data.input_fingerprint_status,
        "opened_file_count": data.opened_file_count,
        "funding_cadence_transitions": data.total_cadence_transitions,
        "mark_fallback_count": data.total_mark_fallbacks,
        "coverage_gap_count": data.total_coverage_gaps,
    }


def cross_family_correlation(res_a: Mapping[str, object], res_b: Mapping[str, object]) -> dict[str, object]:
    """Compute §6-5 aligned 1,406-day Pearson correlation between representative interior cells."""
    def _rep(res: Mapping[str, object]) -> dict[str, object] | None:
        sel = res.get("selected_candidate")
        rows = res["rows"]
        if sel is not None:
            sel_t = tuple(sel)
            for r in rows:
                if tuple(r["setting"]) == sel_t:
                    return r
        interiors = [r for r in rows if r["interior"] and not r["x5_fail"]]
        if not interiors:
            return None
        interiors.sort(key=lambda r: (
            -min(r["base"]["adverse_only"]["cum_net"], r["base"]["signed_strict"]["cum_net"]),
            r["setting"][0],
        ))
        return interiors[0]

    ra, rb = _rep(res_a), _rep(res_b)
    if ra is None or rb is None:
        return {
            "rep_a": None, "rep_b": None,
            "adverse_only": None, "signed_strict": None,
            "status_adv": "undetermined", "status_sig": "undetermined",
            "independent_lt_0_5": False,
        }
    out: dict[str, object] = {"rep_a": ra["setting"], "rep_b": rb["setting"]}
    for p in POLICIES:
        da = ra["base"][p].get("daily_pnl")
        db = rb["base"][p].get("daily_pnl")
        if not da or not db or len(da) != len(db) or len(da) != N_DAYS:
            out[p] = None
            continue
        try:
            c = correlation(da, db)
            out[p] = float(c) if isfinite(c) else None
        except (ValueError, ZeroDivisionError):
            out[p] = None
    out["status_adv"] = "ok" if out["adverse_only"] is not None else "undetermined"
    out["status_sig"] = "ok" if out["signed_strict"] is not None else "undetermined"
    out["independent_lt_0_5"] = bool(
        out["adverse_only"] is not None and out["signed_strict"] is not None
        and out["adverse_only"] < 0.5 and out["signed_strict"] < 0.5
    )
    return out


def aggregate_lane_b_candidates(
    res_spotflow: Mapping[str, object], res_basis: Mapping[str, object]
) -> dict[str, object]:
    """Aggregate §6-5 independent candidate count (0/1/2) and representative across Lane B families."""
    corr = cross_family_correlation(res_spotflow, res_basis)

    def _selected_entry(res: Mapping[str, object]) -> dict[str, object] | None:
        sel = res.get("selected_candidate")
        if sel is None or res.get("discard") is not None:
            return None
        sel_t = tuple(sel)
        for row in res["rows"]:
            if tuple(row["setting"]) == sel_t:
                adv = row["base"]["adverse_only"]["cum_net"]
                sig = row["base"]["signed_strict"]["cum_net"]
                return {
                    "family": str(res["family"]),
                    "trial_id": str(row["trial_id"]),
                    "setting": list(sel_t),
                    "cum_net_adv": adv,
                    "cum_net_sig": sig,
                    "min_cum_net": min(adv, sig),
                }
        return None

    c_sf = _selected_entry(res_spotflow)
    c_bs = _selected_entry(res_basis)
    present = [c for c in (c_sf, c_bs) if c is not None]
    if not present:
        mode = "none"
        reps: list[dict[str, object]] = []
    elif len(present) == 1:
        mode = "single_family"
        reps = present
    elif corr["independent_lt_0_5"]:
        mode = "independent_2"
        reps = [c_sf, c_bs]  # type: ignore[list-item]
    else:
        mode = "correlated_cluster_1"
        present.sort(key=lambda c: (-float(c["min_cum_net"]), str(c["family"])))
        reps = [present[0]]

    return {
        "label": "TRAIN_ONLY_NOT_G",
        "review_note": "codex3 미승인",
        "independent_candidate_count": len(reps),
        "cluster_mode": mode,
        "representatives": reps,
        "correlation": corr,
    }


def code_bundle_sha256() -> str:
    """Compute deterministic SHA-256 across all Lane B CR- code and guard modules."""
    files = (
        "cr_common_v1.py", "cr_engine_v1.py", "cr_spotflow_xs_v1.py",
        "cr_basis_xs_v1.py", "research_paths.py", "ledger_writer_lock.py", "metrics.py",
    )
    parts = []
    for name in files:
        path = require_within_repository(HERE / name)
        parts.append(hashlib.sha256(path.read_bytes()).digest())
    return hashlib.sha256(b"".join(parts)).hexdigest()


def _json_clean(value: object) -> object:
    if isinstance(value, dict):
        return {str(k): _json_clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_clean(v) for v in value]
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, (np.floating, np.integer)):
        v = value.item()
        return None if (isinstance(v, float) and not isfinite(v)) else v
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def encode_ledger_rows(result: Mapping[str, object], *, code_sha: str, prereg_sha: str) -> bytes:
    """Encode exact 11-column 12-row TRAIN_TRIALS.csv batch (compact, no daily arrays)."""
    family = str(result["family"])
    rows = result["rows"]
    if len(rows) != 12 or tuple(tuple(r["setting"]) for r in rows) != GRID_12:
        raise RunInvalid("ledger batch must contain exact 12 preregistered settings")
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    stamp = datetime.now(timezone.utc).isoformat()
    for row in rows:
        params = json.dumps({"W": row["setting"][0], "H": row["setting"][1], "K": K_LEGS}, sort_keys=True)
        compact_base = {}
        for p in POLICIES:
            compact_base[p] = {k: v for k, v in row["base"][p].items() if k != "daily_pnl"}
        metric_obj = {
            "status": "discarded" if result["discard"] else "completed",
            "family_discard": result["discard"],
            "discard_detail": result["discard_detail"],
            "label": "TRAIN_ONLY_NOT_G",
            "review_note": "codex3 미승인",
            "n_eff": result["n_eff"],
            "prereg_sha256": prereg_sha,
            "input_fingerprint_sha256": result["input_fingerprint_sha256"],
            "input_fingerprint_status": result.get("input_fingerprint_status", "complete"),
            "opened_file_count": result["opened_file_count"],
            "interior": row["interior"],
            "expectancy_net_bps": row["base"]["adverse_only"]["cycle_ev_bps"],
            "trades": row["base"]["adverse_only"]["n_completed_cycles"],
            "base": compact_base,
            "stress_s1_2x": row["stress_s1_2x"],
            "stress_s2_delay": row["stress_s2_delay"],
            "plateau": row["plateau"],
            "nulls": row.get("nulls"),
        }
        writer.writerow((
            row["trial_id"],
            family,
            "crypto",
            stamp,
            params,
            hashlib.sha256(params.encode("utf-8")).hexdigest(),
            code_sha,
            "2020-01-01..2023-11-06T16:00Z",
            json.dumps(_json_clean(metric_obj), allow_nan=False, separators=(",", ":")),
            "",
            "TRAIN_ONLY_NOT_G",
        ))
    return buf.getvalue().encode("utf-8")


def _write_all(fd: int, payload: bytes) -> None:
    view = memoryview(payload)
    written = 0
    while written < len(view):
        n = os.write(fd, view[written:])
        if n <= 0:
            raise OSError("short write returned 0 bytes")
        written += n


def _append_ledger_atomic(fd: int, payload: bytes) -> None:
    """Append complete 12-row payload under exclusive flock; fail loudly if rollback fails."""
    initial_size = os.fstat(fd).st_size
    try:
        _write_all(fd, payload)
        os.fsync(fd)
    except BaseException as write_exc:
        try:
            os.ftruncate(fd, initial_size)
            os.fsync(fd)
        except OSError as rb_exc:
            raise RuntimeError(
                f"LEDGER_ROLLBACK_FAILED (initial_size={initial_size}): "
                f"write_error={write_exc!r}; rollback_error={rb_exc!r}"
            ) from write_exc
        raise


def _resolve_approved_family_spec(
    family: str,
) -> tuple[Callable[[LoadedTrainData, int], dict[str, np.ndarray]], bool, bool]:
    """Bind each preregistered family exclusively to its canonical signal builder and gates."""
    if family == "CR-SPOTFLOW-XS-V1":
        from cr_spotflow_xs_v1 import build_spotflow_signals
        return build_spotflow_signals, False, False
    if family == "CR-BASIS-XS-V1":
        from cr_basis_xs_v1 import build_basis_signals
        return build_basis_signals, True, True
    raise RunInvalid(f"unknown family: {family}")


def _make_run_invalid_result(
    family: str,
    reason: str,
    n_eff: int,
    *,
    opened_file_count: int = 0,
    input_fingerprint_sha256: str | None = None,
    input_fingerprint_status: str = "empty",
) -> dict[str, object]:
    """Build a deterministic 12-row X5/RUN_INVALID result when runtime QA rejects data."""
    rows = []
    for idx, (w, h) in enumerate(GRID_12, 1):
        empty_pol = {
            "x5_fail": True, "n_completed_cycles": 0, "n_ce_cycles": 0,
            "cum_net": None, "cycle_pf": None, "cycle_ev_bps": None,
        }
        rows.append({
            "trial_id": f"{family}-{idx:02d}",
            "setting": [w, h],
            "interior": (w, h) in INTERIOR_SETTINGS,
            "x5_fail": True,
            "base": {p: dict(empty_pol) for p in POLICIES},
            "stress_s1_2x": {p: {"cum_net": None, "x5_fail": True} for p in POLICIES},
            "stress_s2_delay": {p: {"cum_net": None, "x5_fail": True} for p in POLICIES},
            "plateau": {p: None for p in POLICIES},
        })
    return {
        "family": family,
        "label": "TRAIN_ONLY_NOT_G",
        "review_note": "codex3 미승인 (독립 codex exec 검토)",
        "discard": "X5",
        "discard_detail": f"RUN_INVALID: {reason}",
        "n_eff": n_eff,
        "bonferroni_alpha": 0.05 / n_eff,
        "btc_2022_benchmark": {"um_2022": None, "spot_2022": None},
        "rows": rows,
        "candidates": [],
        "selected_candidate": None,
        "input_fingerprint_sha256": input_fingerprint_sha256,
        "input_fingerprint_status": input_fingerprint_status,
        "opened_file_count": int(opened_file_count),
        "funding_cadence_transitions": 0,
        "mark_fallback_count": 0,
        "coverage_gap_count": 0,
    }


def execute_approved_family(
    family: str,
    *,
    code_sha: str,
    static_approved: bool,
    code_approved: bool,
    max_workers: int = 4,
) -> tuple[dict[str, object], Path]:
    """Run one independently approved CR- family once under ledger lock and exclusive markers.

    Family specs (signal builder, ranking direction, price_only gate), denominator (6,200),
    and 30-symbol canonical TRAIN input loading are all internally locked against caller override.
    """
    if static_approved is not True or code_approved is not True:
        raise RunInvalid("independent static pre-review and code review approval required")
    if code_sha != code_bundle_sha256():
        raise RunInvalid("code bundle SHA-256 mismatch")
    signal_builder, reverse_for_basis, require_price_only_gate = _resolve_approved_family_spec(family)
    _, prereg_sha = verify_prereg_document(family)
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    runs_dir = require_within_trading_data(root / "cache/orderblock/runs")
    runs_dir.mkdir(parents=True, exist_ok=True)
    marker = require_within_trading_data(runs_dir / f".{family}.attempted")
    out_path = require_within_trading_data(runs_dir / f"{family}-{code_sha[:8]}-result.json")
    if out_path.exists():
        raise RunInvalid(f"result artifact already exists: {out_path}")

    from ledger_writer_lock import open_locked_append_fd
    fd = open_locked_append_fd(nonblocking=True)
    try:
        mfd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(mfd, "w", encoding="utf-8") as mf:
            mf.write(f"{code_sha}\n{prereg_sha}\n")
            mf.flush()
            os.fsync(mf.fileno())
        loaded: LoadedTrainData | None = None
        try:
            loaded = load_train_data(SYMBOLS_30, max_workers=max_workers)
            result = evaluate_family(
                family, loaded, signal_builder,
                reverse_for_basis=reverse_for_basis,
                require_price_only_gate=require_price_only_gate,
                n_eff=N_EFF_DEFAULT,
            )
        except RunInvalid as exc:
            opened_cnt = loaded.opened_file_count if loaded is not None else exc.opened_file_count
            fp_sha = loaded.input_fingerprint_sha256 if loaded is not None else exc.input_fingerprint_sha256
            fp_status = loaded.input_fingerprint_status if loaded is not None else exc.input_fingerprint_status
            result = _make_run_invalid_result(
                family, str(exc), N_EFF_DEFAULT,
                opened_file_count=opened_cnt,
                input_fingerprint_sha256=fp_sha,
                input_fingerprint_status=fp_status,
            )
        if code_sha != code_bundle_sha256():
            raise RunInvalid("code drift detected during TRAIN execution")
        # Pre-serialize both payloads in memory before touching either output file
        json_bytes = (json.dumps(
            _json_clean({**result, "code_sha256": code_sha, "prereg_sha256": prereg_sha}),
            indent=2, allow_nan=False,
        ) + "\n").encode("utf-8")
        ledger_bytes = encode_ledger_rows(result, code_sha=code_sha, prereg_sha=prereg_sha)

        # Write & fsync result JSON first (exclusive); unlink on failure before touching ledger
        ofd = create_exclusive_data_file(out_path)
        try:
            _write_all(ofd, json_bytes)
            os.fsync(ofd)
        except BaseException as json_exc:
            os.close(ofd)
            try:
                out_path.unlink()
            except OSError as unlink_exc:
                raise RuntimeError(
                    f"RESULT_CLEANUP_FAILED ({out_path}): "
                    f"write_error={json_exc!r}; unlink_error={unlink_exc!r}"
                ) from json_exc
            raise
        os.close(ofd)

        # Commit complete 12-row ledger batch under exclusive flock; on write failure,
        # ftruncate ledger back to initial_size and unlink out_path (marker remains intentionally
        # because real TRAIN data was already accessed and cannot be silently re-run).
        try:
            _append_ledger_atomic(fd, ledger_bytes)
        except BaseException as commit_exc:
            try:
                out_path.unlink()
            except OSError as unlink_exc:
                raise RuntimeError(
                    f"RESULT_CLEANUP_FAILED ({out_path}): "
                    f"commit_error={commit_exc!r}; unlink_error={unlink_exc!r}"
                ) from commit_exc
            raise
        return result, out_path
    finally:
        os.close(fd)


def validate_lane_b_result_pair(
    res_spotflow: Mapping[str, object],
    res_basis: Mapping[str, object],
    *,
    expected_spotflow_code_sha: str | None = None,
    expected_basis_code_sha: str | None = None,
) -> None:
    """Validate family IDs, frozen PREREG digests, and approved code bundle SHA-256 on §6-5 inputs."""
    from cr_common_v1 import PREREG_DOCS, _is_sha256_hex
    if res_spotflow.get("family") != "CR-SPOTFLOW-XS-V1":
        raise RunInvalid(f"expected CR-SPOTFLOW-XS-V1 result, got {res_spotflow.get('family')!r}")
    if res_basis.get("family") != "CR-BASIS-XS-V1":
        raise RunInvalid(f"expected CR-BASIS-XS-V1 result, got {res_basis.get('family')!r}")
    if res_spotflow.get("prereg_sha256") != PREREG_DOCS["CR-SPOTFLOW-XS-V1"][1]:
        raise RunInvalid("CR-SPOTFLOW-XS-V1 prereg_sha256 mismatch")
    if res_basis.get("prereg_sha256") != PREREG_DOCS["CR-BASIS-XS-V1"][1]:
        raise RunInvalid("CR-BASIS-XS-V1 prereg_sha256 mismatch")
    default_sha = code_bundle_sha256()
    target_sf = default_sha if expected_spotflow_code_sha is None else expected_spotflow_code_sha
    target_bs = default_sha if expected_basis_code_sha is None else expected_basis_code_sha
    if not _is_sha256_hex(target_sf) or res_spotflow.get("code_sha256") != target_sf:
        raise RunInvalid("CR-SPOTFLOW-XS-V1 code_sha256 mismatch")
    if not _is_sha256_hex(target_bs) or res_basis.get("code_sha256") != target_bs:
        raise RunInvalid("CR-BASIS-XS-V1 code_sha256 mismatch")


def _aggregate_cli(argv: Sequence[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Aggregate Lane B §6-5 cross-family candidates")
    parser.add_argument("--spotflow-json", required=True, help="Path to CR-SPOTFLOW-XS-V1 result JSON")
    parser.add_argument("--basis-json", required=True, help="Path to CR-BASIS-XS-V1 result JSON")
    parser.add_argument("--spotflow-code-sha", default=None, help="Approved SPOTFLOW code SHA-256 (default: current)")
    parser.add_argument("--basis-code-sha", default=None, help="Approved BASIS code SHA-256 (default: current)")
    args = parser.parse_args(argv)
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    sf_path = require_within_trading_data(Path(args.spotflow_json))
    bs_path = require_within_trading_data(Path(args.basis_json))
    res_sf = json.loads(sf_path.read_text(encoding="utf-8"))
    res_bs = json.loads(bs_path.read_text(encoding="utf-8"))
    validate_lane_b_result_pair(
        res_sf,
        res_bs,
        expected_spotflow_code_sha=args.spotflow_code_sha,
        expected_basis_code_sha=args.basis_code_sha,
    )
    summary = aggregate_lane_b_candidates(res_sf, res_bs)
    print(json.dumps(_json_clean(summary), indent=2, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(_aggregate_cli())
