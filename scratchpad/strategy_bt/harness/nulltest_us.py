"""Lane H4: US ETF candidate null tests, multiple-testing corrections, DSR & year-block bootstrap.

Re-evaluates already-run TRAIN-only (<= 2018-10-26) US ETF candidates by importing the frozen
runners (lane_t_us_etf, lane_u, u_newg_us03, u_newg_us04) and harness plugins read-only.
Zero new strategy cells are searched (cells_counted_in_denominator = 0).

Outputs:
  - Detailed JSON inside TRADING_DATA_DIR (--out, never overwrites)
  - Daily NAV CSVs inside TRADING_DATA_DIR/hx_nav/us_<name>.csv (date,nav)
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import random
import sys
import tempfile
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import kurtosis as scipy_kurtosis
from scipy.stats import norm, skew as scipy_skew

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hx_us  # noqa: E402
import lane_u  # noqa: E402  (frozen; import-only)
import plugins_h3  # noqa: E402
import plugins_us  # noqa: E402
import plugins_us_b  # noqa: E402
import u_newg_us03  # noqa: E402  (frozen; import-only)
import u_newg_us04  # noqa: E402  (frozen; import-only)

L = hx_us.L  # frozen lane_t_us_etf
EULER_GAMMA = 0.5772156649015329
BASE_FEE, BASE_LAG = L.SCENARIOS["base"]

DENOMINATOR_AUDIT = {
    "harness_x01_09_reg294": 137,
    "harness_h1_reg295": 891,
    "harness_h3_reg297": 298,
    "aws_sprint_us_reg267_289": 223,
    "orderblock_us_v3_reg252_254": 36,
    "lane_a_us_20261204": 18,
    "explore_etf50_scored": 57,
    "rb1000_us_reg178_189": 200,
    "rb500_us_reg208_219": 500,
    "us_r2_c1_c4_reg113_116": 68,
    "pre_orderblock_us_registry_rows": 47,
}
DENOMINATORS = {
    "harness_us": (
        DENOMINATOR_AUDIT["harness_x01_09_reg294"]
        + DENOMINATOR_AUDIT["harness_h1_reg295"]
        + DENOMINATOR_AUDIT["harness_h3_reg297"]
    ),  # 1,326
    "us_etf_sprint": (
        DENOMINATOR_AUDIT["harness_x01_09_reg294"]
        + DENOMINATOR_AUDIT["harness_h1_reg295"]
        + DENOMINATOR_AUDIT["harness_h3_reg297"]
        + DENOMINATOR_AUDIT["aws_sprint_us_reg267_289"]
        + DENOMINATOR_AUDIT["orderblock_us_v3_reg252_254"]
        + DENOMINATOR_AUDIT["lane_a_us_20261204"]
        + DENOMINATOR_AUDIT["explore_etf50_scored"]
    ),  # 1,660
    "us_cumulative": sum(DENOMINATOR_AUDIT.values()),  # 2,475
    "project_all_conservative": 8306,  # 6,248 (2026-12-04 N_eff) + 223 AWS-US + 110 AWS-Coin + 1,326 H-US + 399 H-Coin
}
PRIMARY_DENOM_KEY = "us_cumulative"


@dataclass(frozen=True)
class CandidateSpec:
    name: str
    family: str
    cell_id: str
    cluster: str
    params: dict[str, Any]
    source: str


CANDIDATES: tuple[CandidateSpec, ...] = (
    CandidateSpec("x01_credit", "US-CREDIT-SWITCH-X", "X01-31", "credit_lqd_ief", {"lookback": 252, "thr": 0.10, "step": 5, "warmup": 253}, "hx_us_x01_09_20261206.json"),
    CandidateSpec("x01_credit_w", "US-CREDIT-SWITCH-X", "X01-25", "credit_lqd_ief", {"lookback": 126, "thr": 0.10, "step": 5, "warmup": 253}, "hx_us_x01_09_20261206.json"),
    CandidateSpec("b01x_volratio", "US-VOL-RATIO-REGIME-X", "B01X-18", "vol_ratio", {"short_w": 15, "hi_thr": 1.15, "step": 5, "warmup": 253}, "hx_us_h1_r2_20261206.json"),
    CandidateSpec("b27_volratio_spy", "US-VOL-RATIO-SPYONLY", "B27-26", "vol_ratio", {"short_w": 20, "hi_thr": 1.25, "step": 5, "warmup": 253}, "hx_us_h1_r3_20261206.json"),
    CandidateSpec("b11xx_goldfx", "US-GOLD-FX-PROXY-XX", "B11XX-28", "gold_fx_proxy", {"lookback": 210, "thr": -0.02, "step": 5, "warmup": 253}, "hx_us_h1_r3_20261206.json"),
    CandidateSpec("b11xx_goldfx_t0", "US-GOLD-FX-PROXY-XX", "B11XX-29", "gold_fx_proxy", {"lookback": 210, "thr": 0.00, "step": 5, "warmup": 253}, "hx_us_h1_r3_20261206.json"),
    CandidateSpec("b28_goldfx_spy", "US-GOLD-FX-SPYONLY", "B28-20", "gold_fx_proxy", {"lookback": 210, "thr": -0.02, "step": 5, "warmup": 253}, "hx_us_h1_r3_20261206.json"),
    CandidateSpec("b25x_purecorr", "US-PURE-CORR-REGIME-X", "B25X-15", "stock_bond_corr", {"corr_win": 20, "corr_thr": -0.50, "step": 5, "warmup": 253}, "hx_us_h1_r3_20261206.json"),
    CandidateSpec("h3_lowdur", "H3-LOWDUR-CADENCE", "H3J-14", "credit_lqd_ief", {"lookback": 315, "thr": 0.30, "step": 10, "warmup": 385}, "hx_us_h3_r3_20261206.json"),
    CandidateSpec("h3_lowdur_w", "H3-ALLOC-LOWDUR", "H3E-18", "credit_lqd_ief", {"lookback": 315, "thr": 0.30, "step": 5, "warmup": 385}, "hx_us_h3_r2_20261206.json"),
    CandidateSpec("h3_pureief", "H3-PUREIEF-CADENCE", "H3K-14", "credit_lqd_ief", {"lookback": 315, "thr": 0.30, "step": 10, "warmup": 385}, "hx_us_h3_r3_20261206.json"),
    CandidateSpec("newg_us03", "NEWG-US-03", "07", "cboe_implied_stress", {"lookback": 126, "stress_threshold": 0.75, "step": 5, "anchor": "2006-09-01", "warmup": 252}, "u_newg_us03_train_server_20261206.json"),
    CandidateSpec("newg_us04", "NEWG-US-04", "09", "credit_lqd_ief", {"lookback": 126, "credit_threshold": 0.25, "step": 5, "warmup": 126}, "u_newg_us04_train_server_20261206.json"),
)


def _h3_plugin(name: str) -> hx_us.Plugin:
    for p in plugins_h3.ALL_PLUGINS:
        if p.name == name:
            return p
    raise KeyError(f"unknown H3 plugin: {name}")


def load_all_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """Load verified US ETF TRAIN panel and Lane U Cboe TRAIN panel (all <= 2018-10-26)."""
    _, _, adj_o, adj_c, qa = hx_us.load_panel()
    u_root = L.data_path(Path(os.environ["TRADING_DATA_DIR"]) / "aws_sprint/u/raw")
    snaps, _ = lane_u.verify_inputs(u_root, (lane_u.KEY, lane_u.CBOE))
    cboe_df = lane_u.read_train(snaps[lane_u.CBOE], lane_u.CBOE, ["index", "close"])
    return adj_o, adj_c, cboe_df, qa


def build_candidate_schedule(
    spec: CandidateSpec, adj_o: pd.DataFrame, adj_c: pd.DataFrame, cboe_df: pd.DataFrame,
) -> tuple[np.ndarray, np.ndarray, pd.DatetimeIndex, np.ndarray, np.ndarray]:
    """Return (opens_np, closes_np, dates, days, targets) for one candidate."""
    p = spec.params
    if spec.name == "newg_us03":
        ao = adj_o.loc[u_newg_us03.ANCHOR:]
        ac = adj_c.loc[u_newg_us03.ANCHOR:]
        aligned = lane_u.available_cboe(cboe_df, ac.index, u_newg_us03.INDICES)
        log_cboe = np.log(aligned)
        days = lane_u.signal_days(ac.index, u_newg_us03.ANCHOR, u_newg_us03.WARMUP)
        targets = u_newg_us03.targets(log_cboe, days, p["lookback"], p["stress_threshold"])
        return ao.to_numpy(float), ac.to_numpy(float), ac.index, days, targets

    if spec.name == "newg_us04":
        days = lane_u.signal_days(adj_c.index, u_newg_us04.START, u_newg_us04.WARMUP)
        targets = u_newg_us04.targets(adj_c, days, p["lookback"], p["credit_threshold"])
        return adj_o.to_numpy(float), adj_c.to_numpy(float), adj_c.index, days, targets

    n = len(adj_c)
    days = np.arange(p["warmup"], n - 2, p["step"], dtype=int)
    if spec.name in ("x01_credit", "x01_credit_w"):
        targets = plugins_us.credit_switch(adj_c, adj_o, days, p["lookback"], p["thr"])
    elif spec.name == "b01x_volratio":
        targets = plugins_us_b.vol_ratio_regime(adj_c, adj_o, days, p["short_w"], p["hi_thr"])
    elif spec.name == "b27_volratio_spy":
        targets = plugins_us_b.vol_ratio_spyonly(adj_c, adj_o, days, p["short_w"], p["hi_thr"])
    elif spec.name in ("b11xx_goldfx", "b11xx_goldfx_t0"):
        targets = plugins_us_b.gold_fx_proxy(adj_c, adj_o, days, p["lookback"], p["thr"])
    elif spec.name == "b28_goldfx_spy":
        targets = plugins_us_b.gold_fx_spyonly(adj_c, adj_o, days, p["lookback"], p["thr"])
    elif spec.name == "b25x_purecorr":
        targets = plugins_us_b.pure_corr_regime(adj_c, adj_o, days, p["corr_win"], p["corr_thr"])
    elif spec.name == "h3_lowdur":
        targets = _h3_plugin("H3-LOWDUR-CADENCE").weights(adj_c, adj_o, days, p["lookback"], p["step"])
    elif spec.name == "h3_lowdur_w":
        targets = _h3_plugin("H3-ALLOC-LOWDUR").weights(adj_c, adj_o, days, p["lookback"], p["thr"])
    elif spec.name == "h3_pureief":
        targets = _h3_plugin("H3-PUREIEF-CADENCE").weights(adj_c, adj_o, days, p["lookback"], p["step"])
    else:
        raise ValueError(f"unhandled candidate: {spec.name}")

    return adj_o.to_numpy(float), adj_c.to_numpy(float), adj_c.index, days, targets


def simulate_fast(
    opens: np.ndarray, closes: np.ndarray, days: np.ndarray, targets: np.ndarray,
    fee: float = BASE_FEE, lag: int = BASE_LAG,
) -> tuple[np.ndarray, int, float]:
    """Vectorized-between-rebalances portfolio simulator identical to frozen lane_t_us_etf.simulate."""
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


def spy_benchmark_nav(opens: np.ndarray, closes: np.ndarray, first: int, fee: float = BASE_FEE) -> np.ndarray:
    """Exact SPY buy-and-hold NAV matching lane_t_us_etf.run_scenario."""
    bench = np.ones(len(opens), dtype=float)
    units = 1.0 / ((1.0 + fee) * opens[first, L.SPY_IDX])
    bench[first:-1] = units * closes[first:-1, L.SPY_IDX]
    bench[-1] = units * opens[-1, L.SPY_IDX] * (1.0 - fee)
    return bench


def nav_to_daily_returns(nav: np.ndarray, start: int) -> np.ndarray:
    """Return daily simple returns over invested window dates[start+1:]."""
    sub = nav[start:]
    return sub[1:] / sub[:-1] - 1.0


def sharpe_metrics(returns: np.ndarray) -> dict[str, float]:
    """Compute daily/annualized Sharpe, skewness, Pearson kurtosis, Mertens/Lo SE & p-value."""
    r = np.asarray(returns, dtype=float)
    t_obs = len(r)
    mu = float(np.mean(r))
    sd = float(np.std(r, ddof=1))
    sr_d = mu / sd if sd > 0.0 else 0.0
    sr_ann = sr_d * math.sqrt(252.0)
    sk = float(scipy_skew(r, bias=False))
    kurt_p = float(scipy_kurtosis(r, fisher=False, bias=False))  # Pearson raw kurtosis (Normal = 3)
    var_num = max(1.0 - sk * sr_d + ((kurt_p - 1.0) / 4.0) * (sr_d ** 2), 1e-12)
    se_d = math.sqrt(var_num / (t_obs - 1.0))
    se_ann = se_d * math.sqrt(252.0)
    z_sr = sr_d / se_d if se_d > 0.0 else 0.0
    p_one = float(norm.sf(z_sr))
    return {
        "n_days": int(t_obs),
        "mean_daily": mu,
        "std_daily": sd,
        "sharpe_daily": sr_d,
        "sharpe_ann": sr_ann,
        "skew": sk,
        "kurtosis_pearson": kurt_p,
        "se_sr_daily": se_d,
        "se_sr_ann": se_ann,
        "z_sr": z_sr,
        "p_raw_sr": p_one,
    }


def compute_dsr(
    sr_daily: float, t_obs: int, skew: float, kurt_pearson: float,
    n_trials: int, baseline_sr_daily: float = 0.0,
) -> dict[str, float]:
    """Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio under N trials."""
    if n_trials <= 1:
        sr_star_d = baseline_sr_daily
    else:
        z1 = float(norm.ppf(1.0 - 1.0 / n_trials))
        z2 = float(norm.ppf(1.0 - 1.0 / (n_trials * math.e)))
        sr_star_d = baseline_sr_daily + ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2) / math.sqrt(t_obs - 1.0)
    var_num = max(1.0 - skew * sr_daily + ((kurt_pearson - 1.0) / 4.0) * (sr_daily ** 2), 1e-12)
    se_d = math.sqrt(var_num / (t_obs - 1.0))
    z_dsr = (sr_daily - sr_star_d) / se_d
    dsr = float(norm.cdf(z_dsr))
    return {
        "n_trials": int(n_trials),
        "sr_star_ann": float(sr_star_d * math.sqrt(252.0)),
        "z_dsr": float(z_dsr),
        "dsr": dsr,
        "p_dsr": float(norm.sf(z_dsr)),
        "pass_95": bool(dsr >= 0.95),
    }


def bonferroni_holm_adjust(p_map: dict[str, float], n_trials: int) -> dict[str, dict[str, Any]]:
    """Conservative Bonferroni & Holm-Bonferroni step-down embedded in N total trials."""
    ordered = sorted(p_map.items(), key=lambda kv: (kv[1], kv[0]))
    out: dict[str, dict[str, Any]] = {}
    running_max = 0.0
    for rank, (name, p_val) in enumerate(ordered, 1):
        mult_holm = max(1, n_trials - rank + 1)
        p_bonf = min(1.0, p_val * n_trials)
        running_max = max(running_max, p_val * mult_holm)
        p_holm = min(1.0, running_max)
        out[name] = {
            "rank": rank,
            "p_raw": float(p_val),
            "p_bonf": float(p_bonf),
            "p_holm": float(p_holm),
            "pass_bonf_05": bool(p_bonf <= 0.05),
            "pass_holm_05": bool(p_holm <= 0.05),
        }
    return out


def circular_shift_schedule(
    days: np.ndarray, targets: np.ndarray, start: int, span: int, shift_k: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Circularly shift signal/weight schedule by shift_k daily sessions; prices untouched."""
    offsets = days - start
    if shift_k % span == 0:
        return days.copy(), targets.copy()
    shifted = (offsets + shift_k) % span
    order = np.argsort(shifted, kind="stable")
    v_sorted = shifted[order]
    t_sorted = targets[order]
    if v_sorted[0] != 0:
        src_off = (span - (shift_k % span)) % span
        idx_init = int(np.searchsorted(offsets, src_off, side="right")) - 1
        idx_init = max(0, min(idx_init, len(targets) - 1))
        v_sorted = np.concatenate(([0], v_sorted))
        t_sorted = np.vstack((targets[idx_init:idx_init + 1], t_sorted))
    return v_sorted + start, t_sorted


def _summarize_null(
    name: str, seed: int, obs_sr: float, obs_net: float, obs_turn: float,
    sr_draws: np.ndarray, net_draws: np.ndarray, turn_draws: np.ndarray,
) -> dict[str, Any]:
    b = len(sr_draws)
    sr_mean, sr_sd = float(np.mean(sr_draws)), float(np.std(sr_draws, ddof=1))
    net_mean, net_sd = float(np.mean(net_draws)), float(np.std(net_draws, ddof=1))
    z_sr = (obs_sr - sr_mean) / sr_sd if sr_sd > 0 else 0.0
    z_net = (obs_net - net_mean) / net_sd if net_sd > 0 else 0.0
    p_emp_sr = float((int(np.sum(sr_draws >= obs_sr)) + 1) / (b + 1))
    p_emp_net = float((int(np.sum(net_draws >= obs_net)) + 1) / (b + 1))
    p95_sr = float(np.quantile(sr_draws, 0.95))
    p95_net = float(np.quantile(net_draws, 0.95))
    return {
        "name": name,
        "n_draws": int(b),
        "seed": int(seed),
        "obs_sharpe": float(obs_sr),
        "null_sharpe_mean": sr_mean,
        "null_sharpe_std": sr_sd,
        "null_sharpe_p95": p95_sr,
        "sharpe_percentile": float(np.mean(sr_draws < obs_sr) * 100.0),
        "p_emp_sharpe": p_emp_sr,
        "z_sharpe": float(z_sr),
        "p_norm_approx_sharpe": float(norm.sf(z_sr)),
        "pass_p95_sharpe": bool(obs_sr > p95_sr),
        "obs_net": float(obs_net),
        "null_net_mean": net_mean,
        "null_net_std": net_sd,
        "null_net_p95": p95_net,
        "net_percentile": float(np.mean(net_draws < obs_net) * 100.0),
        "p_emp_net": p_emp_net,
        "z_net": float(z_net),
        "pass_p95_net": bool(obs_net > p95_net),
        "obs_turnover": float(obs_turn),
        "null_mean_turnover": float(np.mean(turn_draws)),
    }


def run_circular_shift_null(
    opens: np.ndarray, closes: np.ndarray, days: np.ndarray, targets: np.ndarray,
    obs_sr: float, obs_net: float, obs_turn: float, n_draws: int, seed: int,
) -> dict[str, Any]:
    start = int(days[0])
    span = (len(opens) - 1 - BASE_LAG) - start
    if span - 1 < n_draws:
        raise ValueError(f"span {span} too short for {n_draws} unique circular shifts")
    rng = random.Random(seed)
    shifts = rng.sample(range(1, span), n_draws)
    sr_draws = np.empty(n_draws, dtype=float)
    net_draws = np.empty(n_draws, dtype=float)
    turn_draws = np.empty(n_draws, dtype=float)
    for idx, k in enumerate(shifts):
        d_k, t_k = circular_shift_schedule(days, targets, start, span, k)
        nav, _, turn = simulate_fast(opens, closes, d_k, t_k, BASE_FEE, BASE_LAG)
        r = nav_to_daily_returns(nav, start)
        sd = float(np.std(r, ddof=1))
        sr_draws[idx] = float(np.mean(r) / sd * math.sqrt(252.0)) if sd > 0 else 0.0
        net_draws[idx] = float(nav[-1] - 1.0)
        turn_draws[idx] = turn
    return _summarize_null("circular_shift", seed, obs_sr, obs_net, obs_turn, sr_draws, net_draws, turn_draws)


def run_random_dirichlet_null(
    opens: np.ndarray, closes: np.ndarray, days: np.ndarray, targets: np.ndarray,
    obs_sr: float, obs_net: float, obs_turn: float, n_draws: int, seed: int,
    static_only: bool = False,
) -> dict[str, Any]:
    """Random long-only Dirichlet(1) weights across 11 ETFs (turnover-matched or static)."""
    start = int(days[0])
    n_sym = opens.shape[1]
    rng = np.random.default_rng(seed)
    sr_draws = np.empty(n_draws, dtype=float)
    net_draws = np.empty(n_draws, dtype=float)
    turn_draws = np.empty(n_draws, dtype=float)

    if static_only:
        d_use = np.array([start], dtype=int)
        for idx in range(n_draws):
            w = rng.dirichlet(np.ones(n_sym, dtype=float)).reshape(1, n_sym)
            nav, _, turn = simulate_fast(opens, closes, d_use, w, BASE_FEE, BASE_LAG)
            r = nav_to_daily_returns(nav, start)
            sd = float(np.std(r, ddof=1))
            sr_draws[idx] = float(np.mean(r) / sd * math.sqrt(252.0)) if sd > 0 else 0.0
            net_draws[idx] = float(nav[-1] - 1.0)
            turn_draws[idx] = turn
        return _summarize_null(
            "random_dirichlet_static", seed, obs_sr, obs_net, obs_turn, sr_draws, net_draws, turn_draws,
        )

    # Match approximate annual turnover so random-weight null is NOT penalized by artificial churn
    l1_changes = float(np.abs(np.diff(targets, axis=0)).sum())
    # Expected L1 distance between two independent Dirichlet(1, K=11) draws is ~0.68
    k_switches = max(1, min(len(days) - 1, int(round(l1_changes / 0.68))))
    for idx in range(n_draws):
        sw_pos = np.sort(rng.choice(np.arange(1, len(days)), size=k_switches, replace=False))
        d_use = np.concatenate(([start], days[sw_pos]))
        w_use = rng.dirichlet(np.ones(n_sym, dtype=float), size=len(d_use))
        nav, _, turn = simulate_fast(opens, closes, d_use, w_use, BASE_FEE, BASE_LAG)
        r = nav_to_daily_returns(nav, start)
        sd = float(np.std(r, ddof=1))
        sr_draws[idx] = float(np.mean(r) / sd * math.sqrt(252.0)) if sd > 0 else 0.0
        net_draws[idx] = float(nav[-1] - 1.0)
        turn_draws[idx] = turn
    return _summarize_null(
        "random_dirichlet_matched", seed, obs_sr, obs_net, obs_turn, sr_draws, net_draws, turn_draws,
    )


def _split_weight_episodes(targets: np.ndarray, step: int) -> list[np.ndarray]:
    """Split target weight path into regime episodes (or ~21-session blocks if continuous)."""
    runs: list[np.ndarray] = []
    cur_start = 0
    for i in range(1, len(targets)):
        if not np.allclose(targets[i], targets[i - 1], rtol=0.0, atol=1e-9):
            runs.append(targets[cur_start:i])
            cur_start = i
    runs.append(targets[cur_start:])
    # If continuous or too fragmented (< 4 steps/episode on average), use monthly (~21-session) blocks
    if len(runs) > len(targets) / 4.0:
        blk = max(2, int(round(21.0 / max(step, 1))))
        return [targets[i:i + blk] for i in range(0, len(targets), blk)]
    return runs


def run_episode_permute_null(
    opens: np.ndarray, closes: np.ndarray, days: np.ndarray, targets: np.ndarray,
    step: int, obs_sr: float, obs_net: float, obs_turn: float, n_draws: int, seed: int,
) -> dict[str, Any]:
    """Randomly permute the strategy's own regime episodes/blocks (exact marginal exposure preserved)."""
    start = int(days[0])
    episodes = _split_weight_episodes(targets, step)
    rng = np.random.default_rng(seed)
    sr_draws = np.empty(n_draws, dtype=float)
    net_draws = np.empty(n_draws, dtype=float)
    turn_draws = np.empty(n_draws, dtype=float)
    n_ep = len(episodes)
    for idx in range(n_draws):
        perm = rng.permutation(n_ep)
        t_perm = np.vstack([episodes[j] for j in perm])
        nav, _, turn = simulate_fast(opens, closes, days, t_perm, BASE_FEE, BASE_LAG)
        r = nav_to_daily_returns(nav, start)
        sd = float(np.std(r, ddof=1))
        sr_draws[idx] = float(np.mean(r) / sd * math.sqrt(252.0)) if sd > 0 else 0.0
        net_draws[idx] = float(nav[-1] - 1.0)
        turn_draws[idx] = turn
    res = _summarize_null(
        "random_episode_permute", seed, obs_sr, obs_net, obs_turn, sr_draws, net_draws, turn_draws,
    )
    res["n_episodes_or_blocks"] = int(n_ep)
    return res


def year_block_bootstrap(
    returns: np.ndarray, spy_returns: np.ndarray, dates_ret: pd.DatetimeIndex,
    n_boot: int, seed: int,
) -> dict[str, Any]:
    """Calendar-year block bootstrap for strategy Sharpe and paired (Strat - SPY) Sharpe."""
    years = np.unique(dates_ret.year.to_numpy())
    blocks_s = [returns[dates_ret.year == y] for y in years]
    blocks_b = [spy_returns[dates_ret.year == y] for y in years]
    n_y = len(years)
    rng = np.random.default_rng(seed)
    boot_sr = np.empty(n_boot, dtype=float)
    boot_spy = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        pick = rng.integers(0, n_y, size=n_y)
        rs = np.concatenate([blocks_s[j] for j in pick])
        rb = np.concatenate([blocks_b[j] for j in pick])
        sd_s = float(np.std(rs, ddof=1))
        sd_b = float(np.std(rb, ddof=1))
        boot_sr[i] = float(np.mean(rs) / sd_s * math.sqrt(252.0)) if sd_s > 0 else 0.0
        boot_spy[i] = float(np.mean(rb) / sd_b * math.sqrt(252.0)) if sd_b > 0 else 0.0
    diff = boot_sr - boot_spy

    ex08_mask = dates_ret.year != 2008
    r_ex08 = returns[ex08_mask]
    sr_ex08 = float(np.mean(r_ex08) / np.std(r_ex08, ddof=1) * math.sqrt(252.0))
    rb_ex08 = spy_returns[ex08_mask]
    spy_sr_ex08 = float(np.mean(rb_ex08) / np.std(rb_ex08, ddof=1) * math.sqrt(252.0))
    return {
        "n_years": int(n_y),
        "years": [int(y) for y in years],
        "n_boot": int(n_boot),
        "seed": int(seed),
        "sharpe_ci95": [float(np.quantile(boot_sr, 0.025)), float(np.quantile(boot_sr, 0.975))],
        "sharpe_ci90": [float(np.quantile(boot_sr, 0.05)), float(np.quantile(boot_sr, 0.95))],
        "boot_median": float(np.median(boot_sr)),
        "boot_se": float(np.std(boot_sr, ddof=1)),
        "p_boot_le_zero": float(np.mean(boot_sr <= 0.0)),
        "delta_sharpe_vs_spy_ci95": [float(np.quantile(diff, 0.025)), float(np.quantile(diff, 0.975))],
        "p_boot_beat_spy": float(np.mean(diff > 0.0)),
        "sharpe_ex2008": sr_ex08,
        "spy_sharpe_ex2008": spy_sr_ex08,
    }


def evaluate_one_candidate(args: tuple) -> dict[str, Any]:
    """Run full verification, null suite, DSR, and year-block bootstrap for one candidate."""
    spec, opens, closes, dates, days, targets, n_circ, n_rand, n_boot, seed_offset = args
    start = int(days[0])
    # Exact observed NAV via frozen L.simulate
    nav_obs, first, reallocs, obs_turn = L.simulate(opens, closes, days, targets, BASE_FEE, BASE_LAG)
    nav_fast, first_f, turn_f = simulate_fast(opens, closes, days, targets, BASE_FEE, BASE_LAG)
    if first_f != first or not np.allclose(nav_obs, nav_fast, rtol=0.0, atol=1e-12):
        raise ValueError(f"simulate_fast mismatch vs frozen L.simulate for {spec.name}")

    spy_nav = spy_benchmark_nav(opens, closes, first, BASE_FEE)
    r_strat = nav_to_daily_returns(nav_obs, start)
    r_spy = nav_to_daily_returns(spy_nav, start)
    r_active = r_strat - r_spy
    dates_active = dates[start:]
    dates_ret = dates[start + 1:]

    obs_summary = L.summarize(nav_obs[start:], dates_active)
    spy_summary = L.summarize(spy_nav[start:], dates_active)
    sr_info = sharpe_metrics(r_strat)
    spy_sr_info = sharpe_metrics(r_spy)
    active_ir = sharpe_metrics(r_active)
    obs_sr = sr_info["sharpe_ann"]
    obs_net = obs_summary["net_return"]

    n_years_eff = len(r_strat) / 252.0
    cagr = float((nav_obs[-1]) ** (1.0 / n_years_eff) - 1.0)
    spy_cagr = float((spy_nav[-1]) ** (1.0 / n_years_eff) - 1.0)

    null_circ = run_circular_shift_null(
        opens, closes, days, targets, obs_sr, obs_net, obs_turn, n_circ, 202612061 + seed_offset,
    )
    null_dir_match = run_random_dirichlet_null(
        opens, closes, days, targets, obs_sr, obs_net, obs_turn, n_rand, 202612062 + seed_offset, static_only=False,
    )
    null_dir_static = run_random_dirichlet_null(
        opens, closes, days, targets, obs_sr, obs_net, obs_turn, n_rand, 202612063 + seed_offset, static_only=True,
    )
    null_ep = run_episode_permute_null(
        opens, closes, days, targets, int(spec.params["step"]),
        obs_sr, obs_net, obs_turn, n_rand, 202612064 + seed_offset,
    )
    boot = year_block_bootstrap(r_strat, r_spy, dates_ret, n_boot, 202612065 + seed_offset)

    # Deflated Sharpe Ratios across all denominator tiers
    circ_baseline_d = null_circ["null_sharpe_mean"] / math.sqrt(252.0)
    dsr_raw = {
        k: compute_dsr(sr_info["sharpe_daily"], sr_info["n_days"], sr_info["skew"], sr_info["kurtosis_pearson"], n)
        for k, n in DENOMINATORS.items()
    }
    dsr_timing = {
        k: compute_dsr(
            sr_info["sharpe_daily"], sr_info["n_days"], sr_info["skew"],
            sr_info["kurtosis_pearson"], n, baseline_sr_daily=circ_baseline_d,
        )
        for k, n in DENOMINATORS.items()
    }
    dsr_active = {
        k: compute_dsr(active_ir["sharpe_daily"], active_ir["n_days"], active_ir["skew"], active_ir["kurtosis_pearson"], n)
        for k, n in DENOMINATORS.items()
    }

    bear_rel = {
        str(y): (
            float(obs_summary["annual_return"][y] - spy_summary["annual_return"][y])
            if y in obs_summary["annual_return"] else None
        )
        for y in L.BEAR_YEARS
    }
    return {
        "name": spec.name,
        "family": spec.family,
        "cell_id": spec.cell_id,
        "cluster": spec.cluster,
        "params": spec.params,
        "source": spec.source,
        "window": {
            "start_date": dates_active[0].date().isoformat(),
            "first_fill": dates[first].date().isoformat(),
            "end_date": dates_active[-1].date().isoformat(),
            "n_nav_rows": int(len(dates_active)),
            "n_return_days": int(len(r_strat)),
        },
        "observed": {
            "net_return": float(obs_net),
            "cagr": cagr,
            "max_drawdown": float(obs_summary["max_drawdown"]),
            "annualized_turnover": float(obs_turn),
            "reallocations": int(reallocs),
            "bear_relative": bear_rel,
            "max_annual_positive_gain_share": obs_summary["max_annual_positive_gain_share"],
            "spy_net_return": float(spy_summary["net_return"]),
            "spy_cagr": spy_cagr,
            "spy_max_drawdown": float(spy_summary["max_drawdown"]),
            "spy_sharpe_ann": float(spy_sr_info["sharpe_ann"]),
            "sharpe": sr_info,
            "active_vs_spy": active_ir,
        },
        "nulls": {
            "circular_shift": null_circ,
            "random_dirichlet_matched": null_dir_match,
            "random_dirichlet_static": null_dir_static,
            "random_episode_permute": null_ep,
        },
        "dsr_raw": dsr_raw,
        "dsr_timing_over_circ": dsr_timing,
        "dsr_active_vs_spy": dsr_active,
        "year_block_bootstrap": boot,
        "_nav_dates": [d.date().isoformat() for d in dates_active],
        "_nav_values": nav_obs[start:].tolist(),
    }


def save_nav_csv(path: Path, dates: list[str], nav: list[float]) -> Path:
    """Atomically save (date,nav) CSV strictly within TRADING_DATA_DIR."""
    safe = L.data_path(path)
    safe.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".hx_nav_", suffix=".tmp", dir=safe.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write("date,nav\n")
            for d, v in zip(dates, nav, strict=True):
                handle.write(f"{d},{v:.10f}\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, safe)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return safe


def compute_correlation_matrix(nav_series: dict[str, pd.Series]) -> dict[str, Any]:
    """Pairwise daily return Pearson correlation on common overlapping window."""
    rets = pd.DataFrame({k: s.pct_change().dropna() for k, s in nav_series.items()}).dropna()
    corr = rets.corr()
    return {
        "overlap_start": rets.index[0].date().isoformat(),
        "overlap_end": rets.index[-1].date().isoformat(),
        "overlap_days": int(len(rets)),
        "matrix": {
            row: {col: round(float(corr.loc[row, col]), 4) for col in corr.columns}
            for row in corr.index
        },
    }


def run_suite(
    candidates: tuple[CandidateSpec, ...] = CANDIDATES,
    n_circ: int = 1000,
    n_rand: int = 1000,
    n_boot: int = 5000,
    nav_dir: Path | None = None,
    workers: int | None = None,
) -> dict[str, Any]:
    adj_o, adj_c, cboe_df, qa = load_all_inputs()
    tasks = []
    for idx, spec in enumerate(candidates):
        op, cl, dates, days, targets = build_candidate_schedule(spec, adj_o, adj_c, cboe_df)
        tasks.append((spec, op, cl, dates, days, targets, n_circ, n_rand, n_boot, idx * 100))

    n_workers = workers if workers is not None else min(len(tasks), os.cpu_count() or 1)
    if n_workers <= 1:
        raw_results = [evaluate_one_candidate(t) for t in tasks]
    else:
        with ProcessPoolExecutor(max_workers=n_workers) as pool:
            raw_results = list(pool.map(evaluate_one_candidate, tasks))

    nav_files: dict[str, str] = {}
    nav_series: dict[str, pd.Series] = {}

    # Save SPY benchmark NAV (standard warmup=253 window)
    spy_start = 253
    spy_nav_full = spy_benchmark_nav(adj_o.to_numpy(float), adj_c.to_numpy(float), spy_start + BASE_LAG, BASE_FEE)
    spy_dates = [d.date().isoformat() for d in adj_c.index[spy_start:]]
    spy_vals = spy_nav_full[spy_start:].tolist()
    nav_series["spy"] = pd.Series(spy_vals, index=pd.to_datetime(spy_dates))
    if nav_dir is not None:
        p = save_nav_csv(nav_dir / "us_spy.csv", spy_dates, spy_vals)
        nav_files["spy"] = str(p)

    results_by_name: dict[str, dict[str, Any]] = {}
    for res in raw_results:
        name = res["name"]
        dates_s = res.pop("_nav_dates")
        vals_s = res.pop("_nav_values")
        nav_series[name] = pd.Series(vals_s, index=pd.to_datetime(dates_s))
        if nav_dir is not None:
            p = save_nav_csv(nav_dir / f"us_{name}.csv", dates_s, vals_s)
            nav_files[name] = str(p)
        results_by_name[name] = res

    # Multiple testing adjustments across all denominator tiers
    p_maps = {
        "raw_sharpe_param": {k: v["observed"]["sharpe"]["p_raw_sr"] for k, v in results_by_name.items()},
        "active_ir_param": {k: v["observed"]["active_vs_spy"]["p_raw_sr"] for k, v in results_by_name.items()},
        "circular_shift_emp": {k: v["nulls"]["circular_shift"]["p_emp_sharpe"] for k, v in results_by_name.items()},
        "circular_shift_norm_approx": {k: v["nulls"]["circular_shift"]["p_norm_approx_sharpe"] for k, v in results_by_name.items()},
        "random_dirichlet_emp": {k: v["nulls"]["random_dirichlet_matched"]["p_emp_sharpe"] for k, v in results_by_name.items()},
        "episode_permute_emp": {k: v["nulls"]["random_episode_permute"]["p_emp_sharpe"] for k, v in results_by_name.items()},
    }
    multiple_testing = {
        denom_key: {
            metric_key: bonferroni_holm_adjust(pmap, n_trials)
            for metric_key, pmap in p_maps.items()
        }
        for denom_key, n_trials in DENOMINATORS.items()
    }

    return {
        "lane": "H4",
        "harness": "nulltest_us",
        "scope": "TRAIN_ONLY_NOT_G",
        "train_cutoff": L.CUTOFF.date().isoformat(),
        "cells_counted_in_denominator": 0,
        "cells_re_evaluated": len(results_by_name),
        "config": {"n_circ": n_circ, "n_rand": n_rand, "n_boot": n_boot, "fee": BASE_FEE, "lag": BASE_LAG},
        "denominator_audit": DENOMINATOR_AUDIT,
        "denominators": DENOMINATORS,
        "primary_denominator_key": PRIMARY_DENOM_KEY,
        "data_quality": qa,
        "nav_files": nav_files,
        "candidates": results_by_name,
        "multiple_testing": multiple_testing,
        "correlations": compute_correlation_matrix(nav_series),
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Lane H4 US null-test & multiple-testing auditor")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--nav-dir", type=Path, default=None)
    ap.add_argument("--n-circ", type=int, default=1000)
    ap.add_argument("--n-rand", type=int, default=1000)
    ap.add_argument("--n-boot", type=int, default=5000)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--only", default="")
    args = ap.parse_args(argv)

    out = L.data_path(args.out)
    if out.exists():
        raise SystemExit(f"output exists: {out}")
    nav_dir = L.data_path(args.nav_dir) if args.nav_dir is not None else L.data_path(Path("hx_nav"))
    only = {s.strip() for s in args.only.split(",") if s.strip()}
    sel = tuple(c for c in CANDIDATES if not only or c.name in only)
    if only and not sel:
        raise SystemExit(f"no candidates matched --only: {args.only}")

    payload = run_suite(sel, args.n_circ, args.n_rand, args.n_boot, nav_dir=nav_dir, workers=args.workers)
    L.write_output(out, json.dumps(payload, indent=2, allow_nan=False) + "\n")
    print(f"H4 complete: candidates={len(sel)} new_cells=0 out={out} nav_dir={nav_dir}")


if __name__ == "__main__":
    main()
