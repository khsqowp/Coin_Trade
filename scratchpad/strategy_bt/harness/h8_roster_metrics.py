"""Lane H8 metrics, vectorized simulator, circular-shift null, and holdout gate evaluator.

Pure analytics module imported by `us_roster_runner.py`. Does not perform file I/O.
"""
from __future__ import annotations

import math
import random
from typing import Any

import numpy as np
import pandas as pd


def simulate_fast(
    opens: np.ndarray, closes: np.ndarray, days: np.ndarray, targets: np.ndarray,
    fee: float, lag: int,
) -> tuple[np.ndarray, int, float]:
    """Vectorized-between-rebalances simulator identical to lane_t_us_etf.simulate (<1e-12)."""
    final = len(opens) - 1
    order_days = days + lag
    mask = order_days < final
    o_idx = order_days[mask]
    o_tgt = targets[mask]
    if len(o_idx) == 0:
        raise ValueError("no trade within window")
    first = int(o_idx[0])
    nav = np.ones(len(opens), dtype=float)
    desired = o_tgt[0] / (1.0 + fee)
    turnover = float(desired.sum())
    shares = desired / opens[first]
    m_orders = len(o_idx)
    nxt = int(o_idx[1]) if m_orders > 1 else final
    nav[first:nxt] = closes[first:nxt] @ shares

    for m in range(1, m_orders):
        i = int(o_idx[m])
        op_i = opens[i]
        cur = shares * op_i
        nv = float(cur.sum())
        w_cur = cur / nv
        tgt = o_tgt[m]
        rem = 1.0
        for _ in range(32):
            upd = 1.0 - fee * float(np.abs(rem * tgt - w_cur).sum())
            if abs(upd - rem) <= 1e-13:
                desired = tgt * (upd * nv)
                turnover += float(np.abs(desired - cur).sum() / nv)
                break
            rem = upd
        else:
            raise ValueError("rebalance iteration did not converge")
        shares = desired / op_i
        nxt = int(o_idx[m + 1]) if m + 1 < m_orders else final
        nav[i:nxt] = closes[i:nxt] @ shares

    nav[final] = float((shares @ opens[final]) * (1.0 - fee))
    ann_turn = (turnover + 1.0) / 2.0 * 252.0 / (len(opens) - first)
    return nav, first, float(ann_turn)


def window_metrics(
    nav: pd.Series, spy: pd.Series, b6040: pd.Series, start_dt: str, end_dt: str,
) -> dict[str, Any] | None:
    """Compute anchored metrics over [start_dt, end_dt] against SPY and BAL_60_40."""
    common = nav.dropna().index.intersection(spy.dropna().index).intersection(b6040.dropna().index)
    s, sp, b6 = nav.loc[common], spy.loc[common], b6040.loc[common]
    t0, t1 = pd.Timestamp(start_dt), pd.Timestamp(end_dt)
    in_win = s.loc[t0:t1]
    if len(in_win) < 10:
        return None
    before = s.loc[:t0 - pd.Timedelta(days=1)]
    anchor = before.index[-1] if len(before) > 0 else in_win.index[0]
    sub = s.loc[anchor:in_win.index[-1]]
    sub_sp = sp.loc[anchor:in_win.index[-1]]
    sub_b6 = b6.loc[anchor:in_win.index[-1]]

    def _stats(ser: pd.Series) -> dict[str, float]:
        arr = ser.to_numpy(dtype=float)
        net = float(arr[-1] / arr[0] - 1.0)
        yrs = (ser.index[-1] - ser.index[0]).days / 365.25
        cagr = float((arr[-1] / arr[0]) ** (1.0 / yrs) - 1.0) if yrs > 0 else 0.0
        mdd = float((1.0 - arr / np.maximum.accumulate(arr)).max())
        dr = ser.pct_change().dropna()
        sd = float(dr.std(ddof=1)) if len(dr) > 1 else 0.0
        vol = float(sd * math.sqrt(252.0))
        sh = float(dr.mean() / sd * math.sqrt(252.0)) if sd > 0 else 0.0
        return {"net_return": net, "cagr": cagr, "mdd": mdd, "ann_vol": vol, "sharpe": sh}

    st, st_sp, st_b6 = _stats(sub), _stats(sub_sp), _stats(sub_b6)
    return {
        "anchor_date": anchor.date().isoformat(),
        "end_date": sub.index[-1].date().isoformat(),
        "sessions": int(len(in_win)),
        **st,
        "calmar": float(st["cagr"] / st["mdd"]) if st["mdd"] > 1e-9 else None,
        "spy_net_return": st_sp["net_return"],
        "spy_mdd": st_sp["mdd"],
        "spy_sharpe": st_sp["sharpe"],
        "b6040_net_return": st_b6["net_return"],
        "b6040_mdd": st_b6["mdd"],
        "b6040_sharpe": st_b6["sharpe"],
        "excess_vs_spy": float(st["net_return"] - st_sp["net_return"]),
        "excess_vs_60_40": float(st["net_return"] - st_b6["net_return"]),
        "mdd_ratio_vs_spy": float(st["mdd"] / st_sp["mdd"]) if st_sp["mdd"] > 1e-9 else None,
        "mdd_ratio_vs_60_40": float(st["mdd"] / st_b6["mdd"]) if st_b6["mdd"] > 1e-9 else None,
        "sharpe_diff_vs_spy": float(st["sharpe"] - st_sp["sharpe"]),
        "sharpe_diff_vs_60_40": float(st["sharpe"] - st_b6["sharpe"]),
    }


def annual_summary(nav: pd.Series, spy: pd.Series, b6040: pd.Series) -> dict[str, Any]:
    common = nav.dropna().index.intersection(spy.dropna().index).intersection(b6040.dropna().index)
    s, sp, b6 = nav.loc[common], spy.loc[common], b6040.loc[common]

    def _ann(ser: pd.Series) -> pd.Series:
        end_v = ser.groupby(ser.index.year).last()
        prev = end_v.shift(1)
        prev.iloc[0] = ser.iloc[0]
        return end_v / prev - 1.0

    rs, rsp, rb6 = _ann(s), _ann(sp), _ann(b6)
    counts = s.groupby(s.index.year).size()
    end_v = s.groupby(s.index.year).last()
    prev = end_v.shift(1)
    prev.iloc[0] = s.iloc[0]
    gains = (end_v - prev).clip(lower=0.0)
    gain_sum = float(gains.sum())
    max_gain_share = float((gains / gain_sum).max()) if gain_sum > 0 else None
    full_years = [int(y) for y in rs.index if counts.loc[y] >= 200]
    return {
        "annual_return": {int(y): float(rs.loc[y]) for y in rs.index},
        "annual_vs_spy": {int(y): float(rs.loc[y] - rsp.loc[y]) for y in rs.index},
        "annual_vs_60_40": {int(y): float(rs.loc[y] - rb6.loc[y]) for y in rs.index},
        "year_sessions": {int(y): int(counts.loc[y]) for y in rs.index},
        "full_years": full_years,
        "max_annual_positive_gain_share": max_gain_share,
    }


def circular_shift_null(
    opens: np.ndarray, closes: np.ndarray, days: np.ndarray, targets: np.ndarray,
    fee: float, lag: int, n_runs: int, seed: int, *, distinct: bool = False,
) -> dict[str, Any]:
    """Rotate target rows on fixed signal dates; realized exposure and turnover can change."""
    m = len(days)
    if m < 20:
        raise ValueError(f"too few rebalance steps for circular shift null: {m}")
    start = int(days[0])
    obs_nav, _, _ = simulate_fast(opens, closes, days, targets, fee, lag)
    obs_dr = obs_nav[start + 1:] / obs_nav[start:-1] - 1.0
    obs_sh = float(obs_dr.mean() / obs_dr.std(ddof=1) * math.sqrt(252.0))
    obs_net = float(obs_nav[-1] - 1.0)

    if not math.isfinite(obs_sh):
        raise ValueError("nonfinite observed Sharpe for circular null")
    rng = random.Random(seed)
    pool = list(range(1, m))
    if distinct and n_runs >= len(pool):
        shifts = pool
    elif n_runs <= len(pool):
        shifts = rng.sample(pool, n_runs)
    else:
        shifts = [rng.randrange(1, m) for _ in range(n_runs)]

    null_sh = np.empty(len(shifts), dtype=float)
    null_net = np.empty(len(shifts), dtype=float)
    for idx_s, sh in enumerate(shifts):
        rolled = np.roll(targets, sh, axis=0)
        n_nav, _, _ = simulate_fast(opens, closes, days, rolled, fee, lag)
        dr = n_nav[start + 1:] / n_nav[start:-1] - 1.0
        sd = float(dr.std(ddof=1))
        null_sh[idx_s] = float(dr.mean() / sd * math.sqrt(252.0)) if sd > 0 else 0.0
        null_net[idx_s] = float(n_nav[-1] - 1.0)

    p_sh = float((1 + int((null_sh >= obs_sh).sum())) / (len(shifts) + 1))
    p_net = float((1 + int((null_net >= obs_net).sum())) / (len(shifts) + 1))
    return {
        "n_runs": int(len(shifts)),
        "seed": int(seed),
        "distinct_offsets": len(set(shifts)),
        "available_offsets": len(pool),
        "p_resolution": 1.0 / (len(shifts) + 1),
        "obs_sharpe": obs_sh,
        "obs_net_return": obs_net,
        "null_sharpe_mean": float(null_sh.mean()),
        "null_sharpe_p95": float(np.percentile(null_sh, 95)),
        "emp_p_sharpe": p_sh,
        "emp_p_net": p_net,
    }


def random_entry_null(opens, closes, days, targets, fee, lag, seed, n_runs=200):
    """Keep targets in order and draw new signal dates, holding the initial entry fixed."""
    rng = np.random.default_rng(seed)
    start = int(days[0])
    pool = np.arange(start + 1, len(opens) - lag - 1)
    observed, _, _ = simulate_fast(opens, closes, days, targets, fee, lag)
    excess = 0
    for _ in range(n_runs):
        sampled = np.r_[start, np.sort(rng.choice(pool, len(days) - 1, replace=False))]
        nav, _, _ = simulate_fast(opens, closes, sampled, targets, fee, lag)
        excess += int(nav[-1] >= observed[-1])
    return {"n_runs": n_runs, "seed": seed, "net_return_p": (1 + excess) / (1 + n_runs)}


def holm_bonferroni(p_map: dict[str, float]) -> dict[str, float]:
    """Step-down Holm-Bonferroni adjusted p-values across M simultaneous items."""
    m = len(p_map)
    if any(not math.isfinite(p) or not 0 <= p <= 1 for p in p_map.values()):
        raise ValueError("invalid raw p-value for Holm")
    ordered = sorted(p_map.items(), key=lambda kv: (kv[1], kv[0]))
    adjusted: dict[str, float] = {}
    running_max = 0.0
    for rank, (k, p) in enumerate(ordered):
        adj = min(1.0, p * (m - rank))
        running_max = max(running_max, adj)
        adjusted[k] = float(running_max)
    return adjusted


def ex_best_year_metrics(
    nav: pd.Series, spy: pd.Series, b6040: pd.Series, ann: dict[str, Any], *, require_full: bool = False,
) -> dict[str, Any]:
    """Exclude the single calendar year with highest SPY-relative excess return and chain remaining days."""
    rel = ann["annual_vs_spy"]
    if require_full and not ann["full_years"]:
        raise ValueError("no complete evaluation year for concentration gate")
    candidates = ann["full_years"] or list(rel.keys())
    best_yr = max(candidates, key=lambda y: (rel[y], -y))

    common = nav.dropna().index.intersection(spy.dropna().index).intersection(b6040.dropna().index)
    dr_s = nav.loc[common].pct_change().dropna()
    dr_sp = spy.loc[common].pct_change().dropna()
    dr_b6 = b6040.loc[common].pct_change().dropna()
    mask = dr_s.index.year != best_yr

    def _chain(dr: pd.Series) -> dict[str, float]:
        sub = dr.loc[mask]
        eq = (1.0 + sub).cumprod()
        arr = np.concatenate(([1.0], eq.to_numpy(dtype=float)))
        net = float(arr[-1] - 1.0)
        mdd = float((1.0 - arr / np.maximum.accumulate(arr)).max())
        sd = float(sub.std(ddof=1)) if len(sub) > 1 else 0.0
        sh = float(sub.mean() / sd * math.sqrt(252.0)) if sd > 0 else 0.0
        return {"net_return": net, "mdd": mdd, "sharpe": sh}

    st, st_sp, st_b6 = _chain(dr_s), _chain(dr_sp), _chain(dr_b6)
    return {
        "excluded_best_rel_year": int(best_yr),
        "excluded_year_vs_spy": float(rel[best_yr]),
        "remaining_return_days": int(mask.sum()),
        "net_return": st["net_return"],
        "mdd": st["mdd"],
        "sharpe": st["sharpe"],
        "spy_net_return": st_sp["net_return"],
        "spy_mdd": st_sp["mdd"],
        "spy_sharpe": st_sp["sharpe"],
        "b6040_net_return": st_b6["net_return"],
        "b6040_mdd": st_b6["mdd"],
        "b6040_sharpe": st_b6["sharpe"],
    }


def evaluate_holdout_gates(
    item_reports: dict[str, dict[str, Any]],
    holm_p: dict[str, float],
) -> dict[str, dict[str, Any]]:
    """Apply fixed pre-registered holdout pass/reject gates (NO tuning/relaxation)."""
    verdicts: dict[str, dict[str, Any]] = {}
    for slug, rep in item_reports.items():
        base_m = rep["holdout_metrics"]["base"]
        c2x_m = rep["holdout_metrics"]["cost_2x"]
        dly_m = rep["holdout_metrics"]["delay_1bar"]
        ann_b = rep["annual_base"]
        ann_2x = rep["annual_cost_2x"]
        y20 = rep["covid_2020_base"]
        exb = rep["ex_best_year_base"]
        p_h = holm_p[slug]

        has_2022 = 2022 in ann_b["annual_vs_spy"] and 2022 in ann_2x["annual_vs_spy"]
        has_2020 = y20 is not None and y20["spy_mdd"] > 0

        checks = {
            "positive_base_and_stress": bool(
                base_m["net_return"] > 0.0 and c2x_m["net_return"] > 0.0 and dly_m["net_return"] > 0.0
            ),
            "mdd_vs_spy": bool(
                base_m["mdd"] <= 0.75 * base_m["spy_mdd"]
                and c2x_m["mdd"] <= 0.80 * base_m["spy_mdd"]
                and dly_m["mdd"] <= 0.80 * base_m["spy_mdd"]
            ),
            "mdd_vs_60_40": bool(base_m["mdd"] <= base_m["b6040_mdd"]),
            "sharpe_vs_spy_and_60_40": bool(
                base_m["sharpe"] > base_m["spy_sharpe"] and base_m["sharpe"] > base_m["b6040_sharpe"]
            ),
            "bear_2022_relative": bool(
                has_2022
                and ann_b["annual_vs_spy"][2022] >= 0.0
                and ann_b["annual_vs_60_40"][2022] >= 0.0
                and ann_2x["annual_vs_spy"][2022] >= 0.0
            ),
            "covid_2020_defense": bool(has_2020 and y20["mdd"] <= 0.85 * y20["spy_mdd"]),
            "no_single_event_dependency": bool(
                ann_b["max_annual_positive_gain_share"] is not None
                and ann_b["max_annual_positive_gain_share"] <= 0.50
                and exb["net_return"] > 0.0
                and exb["sharpe"] >= exb["b6040_sharpe"]
                and exb["mdd"] <= 0.80 * exb["spy_mdd"]
            ),
            "circular_shift_null_holm": bool(p_h <= 0.05),
        }
        passed = all(checks.values())
        verdicts[slug] = {
            "holm_p_4": p_h,
            "checks": checks,
            "pass_all": passed,
            "verdict": "HOLDOUT_PASS_FORWARD_CANDIDATE" if passed else "REJECT_FINAL_NO_RETUNE",
        }
    return verdicts


def pair_corr_matrix(
    navs: dict[str, pd.Series], labels: list[str], start_dt: str, end_dt: str,
) -> dict[str, Any]:
    df = pd.DataFrame({k: navs[k] for k in labels}).loc[start_dt:end_dt].dropna()
    rets = df.pct_change().dropna()
    corr = rets.corr()
    return {
        "start_date": df.index[0].date().isoformat(),
        "end_date": df.index[-1].date().isoformat(),
        "return_days": int(len(rets)),
        "matrix": {a: {b: round(float(corr.loc[a, b]), 4) for b in labels} for a in labels},
    }
