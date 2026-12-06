"""Lane H6: US ETF sleeve correlation, 2008 dependency, rate-hike breakdown, and portfolio combos.

Strictly TRAIN-only (<= 2018-10-26). Imports frozen runners (lane_t_us_etf, lane_u,
u_newg_us03, u_newg_us04) and H1/H3 plugins without modifying any other lane's files.
All new combo portfolio evaluations are counted in `cells_counted_in_denominator`.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data
import hx_us
import lane_t_us_etf as L
import lane_u
import plugins_h3
import plugins_us
import plugins_us_b
import u_newg_us03
import u_newg_us04

SYMBOLS = L.SYMBOLS
SCENARIOS = L.SCENARIOS
COMBO_START_IDX = 455  # 2006-09-11: >=63 trading days after max sleeve first fill (386)
INVVOL_WIN = 63
CORR_CLUSTER_THR = 0.70

PERIODS: dict[str, tuple[str, str]] = {
    "full_combo": ("2006-09-12", "2018-10-26"),
    "common_u03": ("2007-09-06", "2018-10-26"),
    "gfc_peak_trough": ("2007-10-09", "2009-03-09"),
    "y2008": ("2008-01-01", "2008-12-31"),
    "ex2008": ("2009-01-01", "2018-10-26"),
    "y2013_taper_full": ("2013-01-01", "2013-12-31"),
    "y2013_taper_may_dec": ("2013-05-01", "2013-12-31"),
    "y2016_11_2018_hike": ("2016-11-01", "2018-10-26"),
    "y2018_ytd": ("2018-01-01", "2018-10-26"),
}


@dataclass(frozen=True)
class SleeveSpec:
    name: str
    source: str          # "plugin" | "u03" | "u04"
    family: str
    p0: object
    p1: object
    qqq_free: bool
    note: str


SLEEVE_SPECS: tuple[SleeveSpec, ...] = (
    SleeveSpec("X01_31", "plugin", "US-CREDIT-SWITCH-X", 252, 0.1, False, "X01 top FLAG (lb=252, thr=0.10)"),
    SleeveSpec("X01_32", "plugin", "US-CREDIT-SWITCH-X", 252, 0.25, False, "X01 canonical FLAG (lb=252, thr=0.25)"),
    SleeveSpec("B01X_18", "plugin", "US-VOL-RATIO-REGIME-X", 15, 1.15, False, "H1 winner: SPY vol-ratio (15, 1.15)"),
    SleeveSpec("B27_26_SPY", "plugin", "US-VOL-RATIO-SPYONLY", 20, 1.25, True, "H1 QQQ-free vol-ratio (20, 1.25)"),
    SleeveSpec("B11XX_28", "plugin", "US-GOLD-FX-PROXY-XX", 210, -0.02, False, "H1 winner: Gold/EEM FX proxy (210, -0.02)"),
    SleeveSpec("B11XX_29", "plugin", "US-GOLD-FX-PROXY-XX", 210, 0.0, False, "H1 clean thr=0 Gold/EEM FX proxy (210, 0.0)"),
    SleeveSpec("B28_20_SPY", "plugin", "US-GOLD-FX-SPYONLY", 210, -0.02, True, "H1 QQQ-free Gold/EEM FX proxy (210, -0.02)"),
    SleeveSpec("B25X_15", "plugin", "US-PURE-CORR-REGIME-X", 20, -0.50, False, "H1 winner: SPY-TLT corr regime (20, -0.50)"),
    SleeveSpec("LOWDUR_315", "plugin", "H3-LOWDUR-CADENCE", 315, 10, False, "H3 Candidate A: LQD/IEF low-dur biweekly (315, step=10)"),
    SleeveSpec("PUREIEF_315", "plugin", "H3-PUREIEF-CADENCE", 315, 10, True, "H3 Candidate B: LQD/IEF pure-IEF biweekly (315, step=10)"),
    SleeveSpec("NEWG_US03", "u03", "NEWG-US-03", 126, 0.75, False, "Lane U winner: CBOE implied corr/tail tilt (126, 0.75)"),
    SleeveSpec("NEWG_US04", "u04", "NEWG-US-04", 126, 0.25, False, "Lane U winner: LQD/IEF credit switch (126, 0.25)"),
)


@dataclass(frozen=True)
class ComboSpec:
    id: str
    slug: str
    sleeves: tuple[str, ...]
    scheme: str          # "ew" | "invvol"
    qqq_free: bool
    description: str


COMBO_SPECS: tuple[ComboSpec, ...] = (
    ComboSpec("H6C-01", "3rep_b11_ew", ("B11XX_28", "B01X_18", "B25X_15"), "ew", False,
              "3 strict-cluster reps (max corr 0.50): B11XX_28 + B01X_18 + B25X_15, Equal-Weight"),
    ComboSpec("H6C-02", "3rep_b11_invvol", ("B11XX_28", "B01X_18", "B25X_15"), "invvol", False,
              "3 strict-cluster reps (max corr 0.50): B11XX_28 + B01X_18 + B25X_15, Causal 63d InvVol"),
    ComboSpec("H6C-03", "3rep_lowdur_ew", ("LOWDUR_315", "B01X_18", "B25X_15"), "ew", False,
              "3 strict-cluster reps (max corr 0.49): LOWDUR_315 + B01X_18 + B25X_15, Equal-Weight"),
    ComboSpec("H6C-04", "3rep_lowdur_invvol", ("LOWDUR_315", "B01X_18", "B25X_15"), "invvol", False,
              "3 strict-cluster reps (max corr 0.49): LOWDUR_315 + B01X_18 + B25X_15, Causal 63d InvVol"),
    ComboSpec("H6C-05", "4rep_all_ew", ("B11XX_28", "LOWDUR_315", "B01X_18", "B25X_15"), "ew", False,
              "4 mechanism reps (note B11XX-LOWDUR corr=0.74): Equal-Weight"),
    ComboSpec("H6C-06", "4rep_all_invvol", ("B11XX_28", "LOWDUR_315", "B01X_18", "B25X_15"), "invvol", False,
              "4 mechanism reps (note B11XX-LOWDUR corr=0.74): Causal 63d InvVol"),
    ComboSpec("H6C-07", "3rep_spyonly_ew", ("B28_20_SPY", "B27_26_SPY", "PUREIEF_315"), "ew", True,
              "QQQ-free 3-sleeve ablation (max corr 0.66): B28_20_SPY + B27_26_SPY + PUREIEF_315, Equal-Weight"),
    ComboSpec("H6C-08", "3rep_spyonly_invvol", ("B28_20_SPY", "B27_26_SPY", "PUREIEF_315"), "invvol", True,
              "QQQ-free 3-sleeve ablation (max corr 0.66): B28_20_SPY + B27_26_SPY + PUREIEF_315, Causal 63d InvVol"),
)


@dataclass
class SleeveRun:
    spec: SleeveSpec
    days: np.ndarray            # indices into full adj_c
    targets: np.ndarray         # (len(days), 11)
    nav_paths: dict[str, pd.Series]   # base, cost_2x, delay_1bar (indexed from start date)
    full_base_nav: np.ndarray   # len(adj_c), 1.0 before first fill
    turnovers: dict[str, float]
    first_fill: str


def _td_root() -> Path:
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def _plugin_map() -> dict[str, hx_us.Plugin]:
    return {p.name: p for p in (plugins_us.PLUGINS + plugins_us_b.PLUGINS + plugins_h3.ALL_PLUGINS)}


def load_us_and_cboe_panels():
    td = _td_root()
    raw_o, raw_c, adj_o, adj_c, qa = hx_us.load_panel()
    u_root = L.data_path(td / "aws_sprint/u/raw")
    snaps, _ = lane_u.verify_inputs(u_root, (lane_u.KEY, lane_u.CBOE))
    cboe_df = lane_u.read_train(snaps[lane_u.CBOE], lane_u.CBOE, ["index", "close"])
    return adj_o, adj_c, cboe_df, qa


def generate_sleeve(
    spec: SleeveSpec,
    adj_o: pd.DataFrame,
    adj_c: pd.DataFrame,
    cboe_df: pd.DataFrame | None = None,
    plugins: dict[str, hx_us.Plugin] | None = None,
) -> SleeveRun:
    dates = adj_c.index
    op = adj_o.to_numpy(dtype=float)
    cl = adj_c.to_numpy(dtype=float)
    n = len(adj_c)

    if spec.source == "plugin":
        pmap = plugins if plugins is not None else _plugin_map()
        p = pmap[spec.family]
        days = np.arange(p.warmup, n - 2, p.step(spec.p0, spec.p1), dtype=int)
        targets = p.weights(adj_c, adj_o, days, spec.p0, spec.p1)
    elif spec.source == "u04":
        days = lane_u.signal_days(dates, u_newg_us04.START, u_newg_us04.WARMUP)
        targets = u_newg_us04.targets(adj_c, days, spec.p0, spec.p1)
    elif spec.source == "u03":
        if cboe_df is None:
            raise ValueError("cboe_df required for NEWG-US-03")
        anchor_loc = int(dates.get_loc(u_newg_us03.ANCHOR))
        sub_idx = dates[anchor_loc:]
        aligned = lane_u.available_cboe(cboe_df, sub_idx, u_newg_us03.INDICES)
        rel_days = lane_u.signal_days(sub_idx, u_newg_us03.ANCHOR, u_newg_us03.WARMUP)
        targets = u_newg_us03.targets(np.log(aligned), rel_days, spec.p0, spec.p1)
        days = rel_days + anchor_loc
    else:
        raise ValueError(f"unknown sleeve source: {spec.source}")

    if (targets.shape != (len(days), len(SYMBOLS)) or not np.isfinite(targets).all()
            or (targets < -1e-15).any()
            or not np.allclose(targets.sum(axis=1), 1.0, rtol=0.0, atol=1e-12)):
        raise ValueError(f"invalid targets for sleeve {spec.name}")

    nav_paths: dict[str, pd.Series] = {}
    turnovers: dict[str, float] = {}
    full_base_nav = None
    first_fill_str = ""
    start = int(days[0])
    for sc_name, (fee, lag) in SCENARIOS.items():
        nav, first, _, turn = L.simulate(op, cl, days, targets, fee, lag)
        nav_paths[sc_name] = pd.Series(nav[start:], index=dates[start:], dtype=float)
        turnovers[sc_name] = float(turn)
        if sc_name == "base":
            full_base_nav = nav
            first_fill_str = dates[first].date().isoformat()
    return SleeveRun(
        spec=spec, days=days, targets=targets, nav_paths=nav_paths,
        full_base_nav=full_base_nav, turnovers=turnovers, first_fill=first_fill_str,
    )


def generate_benchmarks(adj_o: pd.DataFrame, adj_c: pd.DataFrame, start_idx: int = COMBO_START_IDX) -> dict[str, dict[str, pd.Series]]:
    dates = adj_c.index
    op = adj_o.to_numpy(dtype=float)
    cl = adj_c.to_numpy(dtype=float)
    n = len(adj_c)
    bh_days = np.array([start_idx], dtype=int)
    monthly_days = np.arange(start_idx, n - 2, 21, dtype=int)
    configs = {
        "SPY": (bh_days, np.array([hx_us.vec(SPY=1.0)])),
        "SPY60_QQQ40": (bh_days, np.array([hx_us.vec(SPY=0.6, QQQ=0.4)])),
        "BAL_60_40": (monthly_days, np.tile(hx_us.vec(SPY=0.6, IEF=0.4), (len(monthly_days), 1))),
    }
    out: dict[str, dict[str, pd.Series]] = {}
    for name, (days, targets) in configs.items():
        out[name] = {}
        for sc_name, (fee, lag) in SCENARIOS.items():
            nav, _, _, _ = L.simulate(op, cl, days, targets, fee, lag)
            out[name][sc_name] = pd.Series(nav[start_idx:], index=dates[start_idx:], dtype=float)
    return out


def build_combo_targets(
    sleeves: list[SleeveRun],
    scheme: str,
    start_idx: int = COMBO_START_IDX,
    vol_win: int = INVVOL_WIN,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build strictly causal blended ETF target weights on the union of sleeve rebalance days.

    Returns (days, etf_targets (M, 11), sleeve_weights (M, K)).
    """
    if scheme not in ("ew", "invvol"):
        raise ValueError(f"unsupported combo scheme: {scheme}")
    k = len(sleeves)
    # Build union of signal days >= start_idx (always including start_idx so all combos align)
    day_set = {int(start_idx)}
    for s in sleeves:
        day_set.update(int(d) for d in s.days if int(d) >= start_idx)
    days = np.array(sorted(day_set), dtype=int)

    # Piecewise-constant forward-fill of each sleeve's own past signal weights (strictly causal)
    sleeve_day_maps = []
    for s in sleeves:
        if int(s.days[0]) > start_idx:
            raise ValueError(f"sleeve {s.spec.name} starts at {s.days[0]} > combo start {start_idx}")
        sleeve_day_maps.append((s.days, s.targets))

    # Precompute daily returns from each sleeve's causal base NAV (index t uses closes <= t)
    sleeve_rets = []
    for s in sleeves:
        nav = s.full_base_nav
        r = np.empty_like(nav)
        r[0] = np.nan
        r[1:] = nav[1:] / nav[:-1] - 1.0
        sleeve_rets.append(r)

    etf_targets = np.zeros((len(days), len(SYMBOLS)), dtype=float)
    alpha_hist = np.zeros((len(days), k), dtype=float)

    for row_i, d in enumerate(days):
        if scheme == "ew":
            alpha = np.full(k, 1.0 / k, dtype=float)
        else:
            vols = np.empty(k, dtype=float)
            for j in range(k):
                win = sleeve_rets[j][d - vol_win + 1:d + 1]
                sd = float(np.std(win, ddof=1))
                if not np.isfinite(sd) or sd <= 0.0:
                    raise ValueError(f"invalid trailing vol for {sleeves[j].spec.name} at day {d}")
                vols[j] = sd
            inv = 1.0 / vols
            alpha = inv / inv.sum()

        w = np.zeros(len(SYMBOLS), dtype=float)
        for j, (s_days, s_targets) in enumerate(sleeve_day_maps):
            pos = int(np.searchsorted(s_days, d, side="right")) - 1
            if pos < 0:
                raise ValueError(f"no prior signal for {sleeves[j].spec.name} at day {d}")
            w += alpha[j] * s_targets[pos]
        if not np.isclose(w.sum(), 1.0, rtol=0.0, atol=1e-12) or (w < -1e-15).any():
            raise ValueError(f"invalid blended weights at day {d}")
        etf_targets[row_i] = np.clip(w, 0.0, 1.0)
        etf_targets[row_i] /= etf_targets[row_i].sum()
        alpha_hist[row_i] = alpha

    return days, etf_targets, alpha_hist


def simulate_non_netted_blend(
    sleeves: list[SleeveRun],
    days: np.ndarray,
    alpha_hist: np.ndarray,
    dates: pd.DatetimeIndex,
    scenario_name: str,
    fee: float,
    lag: int,
) -> pd.Series:
    """Conservative upper-bound cost check: each sleeve pays its own fees, plus monthly sleeve rebalance fee."""
    start_idx = int(days[0])
    first_fill = start_idx + lag
    final = len(dates) - 1
    k = len(sleeves)
    # Reindex each sleeve scenario NAV onto full dates
    s_navs = np.column_stack([
        s.nav_paths[scenario_name].reindex(dates).to_numpy(dtype=float)
        for s in sleeves
    ])
    # Rebalance sleeve weights monthly (~every 21 sessions) from start_idx
    rebal_days = set(int(d) for d in days[::4])  # ~every 20 sessions
    rebal_days.add(start_idx)
    alpha_by_day = {int(d) + lag: alpha_hist[i] for i, d in enumerate(days) if int(d) in rebal_days and int(d) + lag < final}

    nav = np.ones(len(dates), dtype=float)
    sleeve_val = np.zeros(k, dtype=float)
    for t in range(first_fill, final + 1):
        if t == first_fill:
            a = alpha_by_day.get(t, alpha_hist[0])
            sleeve_val = a.copy()
        else:
            # Propagate each sleeve by its own scenario daily return
            gross_ret = s_navs[t] / s_navs[t - 1]
            sleeve_val = sleeve_val * gross_ret
            if t in alpha_by_day:
                tot = float(sleeve_val.sum())
                cur_a = sleeve_val / tot
                tgt_a = alpha_by_day[t]
                traded_frac = float(np.abs(tgt_a - cur_a).sum())
                tot_after = tot * (1.0 - fee * traded_frac)
                sleeve_val = tot_after * tgt_a
        nav[t] = float(sleeve_val.sum())
    return pd.Series(nav[start_idx:], index=dates[start_idx:], dtype=float)


def period_metrics(nav: pd.Series, spy_nav: pd.Series, start_dt: str, end_dt: str) -> dict | None:
    """Compute anchored period metrics (anchors at last session strictly before start_dt)."""
    s = nav.dropna()
    b = spy_nav.reindex(s.index).dropna()
    common = s.index.intersection(b.index)
    s, b = s.loc[common], b.loc[common]
    t0, t1 = pd.Timestamp(start_dt), pd.Timestamp(end_dt)
    in_win = s.loc[t0:t1]
    if len(in_win) < 15:
        return None
    before = s.loc[:t0 - pd.Timedelta(days=1)]
    anchor_dt = before.index[-1] if len(before) > 0 else in_win.index[0]
    sub = s.loc[anchor_dt:in_win.index[-1]]
    sub_b = b.loc[anchor_dt:in_win.index[-1]]

    net = float(sub.iloc[-1] / sub.iloc[0] - 1.0)
    spy_net = float(sub_b.iloc[-1] / sub_b.iloc[0] - 1.0)
    yrs = (sub.index[-1] - sub.index[0]).days / 365.25
    cagr = float((sub.iloc[-1] / sub.iloc[0]) ** (1.0 / yrs) - 1.0) if yrs > 0 else 0.0
    spy_cagr = float((sub_b.iloc[-1] / sub_b.iloc[0]) ** (1.0 / yrs) - 1.0) if yrs > 0 else 0.0
    arr = sub.to_numpy(dtype=float)
    mdd = float((1.0 - arr / np.maximum.accumulate(arr)).max())
    b_arr = sub_b.to_numpy(dtype=float)
    spy_mdd = float((1.0 - b_arr / np.maximum.accumulate(b_arr)).max())
    dr = sub.pct_change().dropna()
    sd = float(dr.std(ddof=1))
    ann_vol = float(sd * np.sqrt(252.0)) if np.isfinite(sd) else 0.0
    sharpe = float(dr.mean() / sd * np.sqrt(252.0)) if sd > 0 else 0.0
    b_dr = sub_b.pct_change().dropna()
    b_sd = float(b_dr.std(ddof=1))
    spy_sharpe = float(b_dr.mean() / b_sd * np.sqrt(252.0)) if b_sd > 0 else 0.0
    calmar = float(cagr / mdd) if mdd > 1e-9 else None
    return {
        "anchor_date": anchor_dt.date().isoformat(),
        "end_date": sub.index[-1].date().isoformat(),
        "sessions": int(len(in_win)),
        "net_return": net,
        "cagr": cagr,
        "mdd": mdd,
        "ann_vol": ann_vol,
        "sharpe": sharpe,
        "calmar": calmar,
        "spy_net_return": spy_net,
        "spy_cagr": spy_cagr,
        "spy_mdd": spy_mdd,
        "spy_sharpe": spy_sharpe,
        "excess_vs_spy": float(net - spy_net),
        "cagr_vs_spy": float(cagr - spy_cagr),
    }


def annual_table(nav: pd.Series, spy_nav: pd.Series) -> dict:
    s = nav.dropna()
    b = spy_nav.reindex(s.index).dropna()
    common = s.index.intersection(b.index)
    s, b = s.loc[common], b.loc[common]
    ann_s = s.groupby(s.index.year).last()
    ann_b = b.groupby(b.index.year).last()
    prev_s = ann_s.shift(1)
    prev_s.iloc[0] = s.iloc[0]
    prev_b = ann_b.shift(1)
    prev_b.iloc[0] = b.iloc[0]
    ret_s = ann_s / prev_s - 1.0
    ret_b = ann_b / prev_b - 1.0
    years = {int(y): float(ret_s.loc[y]) for y in ret_s.index}
    rel = {int(y): float(ret_s.loc[y] - ret_b.loc[y]) for y in ret_s.index}
    # Exclude partial first year if < 200 sessions for stability counts
    counts = s.groupby(s.index.year).size()
    eval_years = [int(y) for y in ret_s.index if counts.loc[y] >= 200 or int(y) == 2018]
    eval_vals = [years[y] for y in eval_years]
    gains = (ann_s - prev_s).clip(lower=0.0)
    max_gain_share = float((gains / gains.sum()).max()) if gains.sum() > 0 else None
    return {
        "annual_return": years,
        "annual_vs_spy": rel,
        "neg_years_count": int(sum(v < 0.0 for v in eval_vals)),
        "neg_years": [y for y in eval_years if years[y] < 0.0],
        "worst_year": min(eval_years, key=lambda y: years[y]),
        "worst_year_return": float(min(eval_vals)),
        "beat_spy_years": int(sum(rel[y] >= 0.0 for y in eval_years)),
        "total_eval_years": int(len(eval_years)),
        "max_annual_positive_gain_share": max_gain_share,
    }


def connected_clusters(corr: pd.DataFrame, thr: float = CORR_CLUSTER_THR) -> list[list[str]]:
    names = list(corr.columns)
    adj = {n: set() for n in names}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if float(corr.loc[a, b]) > thr:
                adj[a].add(b)
                adj[b].add(a)
    seen, clusters = set(), []
    for n in names:
        if n in seen:
            continue
        comp, stack = [], [n]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            comp.append(cur)
            stack.extend(adj[cur] - seen)
        clusters.append(sorted(comp, key=names.index))
    return clusters


def complete_linkage_clusters(corr: pd.DataFrame, thr: float = CORR_CLUSTER_THR) -> list[list[str]]:
    """Greedy complete-linkage clustering: merge clusters only if ALL pairwise corrs > thr."""
    names = list(corr.columns)
    clusters = [[n] for n in names]
    while True:
        best_pair = None
        best_min_corr = thr
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                min_c = min(float(corr.loc[a, b]) for a in clusters[i] for b in clusters[j])
                if min_c > best_min_corr:
                    best_min_corr = min_c
                    best_pair = (i, j)
        if best_pair is None:
            break
        i, j = best_pair
        clusters[i] = sorted(clusters[i] + clusters[j], key=names.index)
        clusters.pop(j)
    return clusters


def correlation_analysis(navs: dict[str, pd.Series], labels: list[str], start_dt: str, end_dt: str) -> dict:
    df = pd.DataFrame({k: navs[k] for k in labels}).loc[start_dt:end_dt].dropna()
    rets = df.pct_change().dropna()
    corr = rets.corr()
    pairs_over = []
    for i, a in enumerate(labels):
        for b in labels[i + 1:]:
            v = float(corr.loc[a, b])
            if v > CORR_CLUSTER_THR:
                pairs_over.append({"a": a, "b": b, "corr": round(v, 4)})
    return {
        "start_date": df.index[0].date().isoformat(),
        "end_date": df.index[-1].date().isoformat(),
        "return_days": int(len(rets)),
        "threshold": CORR_CLUSTER_THR,
        "matrix": {a: {b: round(float(corr.loc[a, b]), 4) for b in labels} for a in labels},
        "pairs_above_threshold": pairs_over,
        "single_linkage_clusters": connected_clusters(corr, CORR_CLUSTER_THR),
        "complete_linkage_clusters": complete_linkage_clusters(corr, CORR_CLUSTER_THR),
    }


def _atomic_write_text(path: Path, text: str, allow_overwrite: bool = False) -> str:
    safe_path = require_within_trading_data(L.data_path(path))
    safe_path.parent.mkdir(parents=True, exist_ok=True)
    if safe_path.exists() and not allow_overwrite:
        raise SystemExit(f"output exists: {safe_path}")
    fd, tmp_name = tempfile.mkstemp(prefix=".h6_", suffix=".tmp", dir=safe_path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if allow_overwrite:
            os.replace(tmp_path, safe_path)
        else:
            os.link(tmp_path, safe_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    return sha256(safe_path.read_bytes()).hexdigest()


def run_h6(out_json: Path, nav_dir: Path, overwrite_nav: bool = False) -> dict:
    adj_o, adj_c, cboe_df, qa = load_us_and_cboe_panels()
    dates = adj_c.index
    op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)
    pmap = _plugin_map()

    # 1. Regenerate all individual candidate sleeves (already counted in H1/H3/U JSONs; 0 new cells)
    sleeve_runs: dict[str, SleeveRun] = {}
    for spec in SLEEVE_SPECS:
        sleeve_runs[spec.name] = generate_sleeve(spec, adj_o, adj_c, cboe_df=cboe_df, plugins=pmap)

    # Benchmarks on full span (starting from index 0 for individual sleeve comparisons) and combo span
    spy_full = pd.Series(adj_c["SPY"].to_numpy(dtype=float) / adj_c["SPY"].iloc[0], index=dates, dtype=float)
    sq_full = pd.Series(
        0.6 * (adj_c["SPY"].to_numpy(dtype=float) / adj_c["SPY"].iloc[0])
        + 0.4 * (adj_c["QQQ"].to_numpy(dtype=float) / adj_c["QQQ"].iloc[0]),
        index=dates, dtype=float,
    )
    combo_benchmarks = generate_benchmarks(adj_o, adj_c, COMBO_START_IDX)

    # 2. Correlation & clustering analysis across three windows
    all_labels = [s.name for s in SLEEVE_SPECS]
    non_u03_labels = [s.name for s in SLEEVE_SPECS if s.name != "NEWG_US03"]
    base_nav_map = {k: v.nav_paths["base"] for k, v in sleeve_runs.items()}
    base_nav_map_with_bench = {**base_nav_map, "SPY": spy_full, "SPY60_QQQ40": sq_full}

    def _pair_corr(a: pd.Series, b: pd.Series, s_dt: str, e_dt: str) -> float:
        pair = pd.concat([a, b], axis=1, sort=False).loc[s_dt:e_dt].pct_change().dropna()
        return round(float(pair.iloc[:, 0].corr(pair.iloc[:, 1])), 4)

    correlations = {
        "common_all_incl_u03": correlation_analysis(base_nav_map, all_labels, "2007-09-06", "2018-10-26"),
        "long_excl_u03": correlation_analysis(base_nav_map, non_u03_labels, "2006-06-02", "2018-10-26"),
        "ex2008_all": correlation_analysis(base_nav_map, all_labels, "2009-01-01", "2018-10-26"),
        "vs_benchmarks_common": {
            k: {
                "corr_spy": _pair_corr(base_nav_map[k], spy_full, "2007-09-06", "2018-10-26"),
                "corr_spy_ex2008": _pair_corr(base_nav_map[k], spy_full, "2009-01-01", "2018-10-26"),
            }
            for k in all_labels
        },
    }

    # 3. Individual sleeve regime & 2008-dependency report
    sleeve_reports = {}
    for name, srun in sleeve_runs.items():
        b_nav = srun.nav_paths["base"]
        p_map = {pk: period_metrics(b_nav, spy_full, a, b) for pk, (a, b) in PERIODS.items()}
        p_2x = {pk: period_metrics(srun.nav_paths["cost_2x"], spy_full, a, b) for pk in ("common_u03", "y2008", "ex2008") for a, b in [PERIODS[pk]]}
        # 2008 log-excess share of total (common_u03) log-excess vs SPY
        m_all = p_map["common_u03"]
        m_08 = p_map["y2008"]
        m_ex = p_map["ex2008"]
        log_ex_all = np.log((1.0 + m_all["net_return"]) / (1.0 + m_all["spy_net_return"]))
        log_ex_08 = np.log((1.0 + m_08["net_return"]) / (1.0 + m_08["spy_net_return"]))
        log_ex_ex08 = np.log((1.0 + m_ex["net_return"]) / (1.0 + m_ex["spy_net_return"]))
        dep_ratio = float(log_ex_08 / log_ex_all) if log_ex_all > 1e-6 else None
        sleeve_reports[name] = {
            "family": srun.spec.family,
            "params": [srun.spec.p0, srun.spec.p1],
            "qqq_free": srun.spec.qqq_free,
            "note": srun.spec.note,
            "first_fill": srun.first_fill,
            "turnovers": srun.turnovers,
            "periods_base": p_map,
            "periods_cost_2x": p_2x,
            "annual": annual_table(b_nav, spy_full),
            "dependency_2008": {
                "log_excess_common_u03": float(log_ex_all),
                "log_excess_2008": float(log_ex_08),
                "log_excess_ex2008": float(log_ex_ex08),
                "share_of_total_log_excess_from_2008": dep_ratio,
                "beats_spy_net_ex2008": bool(m_ex["excess_vs_spy"] > 0.0),
                "beats_spy_sharpe_ex2008": bool(m_ex["sharpe"] > m_ex["spy_sharpe"]),
                "mdd_ratio_vs_spy_ex2008": float(m_ex["mdd"] / m_ex["spy_mdd"]),
            },
        }

    # Benchmarks summary
    benchmark_reports = {}
    for bname, bpaths in combo_benchmarks.items():
        benchmark_reports[bname] = {
            "periods_base": {pk: period_metrics(bpaths["base"], combo_benchmarks["SPY"]["base"], a, b) for pk, (a, b) in PERIODS.items()},
            "annual": annual_table(bpaths["base"], combo_benchmarks["SPY"]["base"]),
        }

    # 4. Evaluate 8 combo portfolios (counted in cells_counted_in_denominator) and export NAV CSVs
    combo_reports = {}
    nav_csv_manifest = {}
    spy_combo_base = combo_benchmarks["SPY"]["base"]
    sq_combo_base = combo_benchmarks["SPY60_QQQ40"]["base"]

    for cspec in COMBO_SPECS:
        c_sleeves = [sleeve_runs[s] for s in cspec.sleeves]
        days, etf_targets, alpha_hist = build_combo_targets(c_sleeves, cspec.scheme, COMBO_START_IDX, INVVOL_WIN)

        sc_navs: dict[str, pd.Series] = {}
        sc_turns: dict[str, float] = {}
        sc_first = ""
        for sc_name, (fee, lag) in SCENARIOS.items():
            nav, first, _, turn = L.simulate(op, cl, days, etf_targets, fee, lag)
            sc_navs[sc_name] = pd.Series(nav[COMBO_START_IDX:], index=dates[COMBO_START_IDX:], dtype=float)
            sc_turns[sc_name] = float(turn)
            if sc_name == "base":
                sc_first = dates[first].date().isoformat()

        # Conservative non-netted sleeve-level blend check (base and cost_2x)
        non_netted = {
            sc_name: simulate_non_netted_blend(c_sleeves, days, alpha_hist, dates, sc_name, fee, lag)
            for sc_name, (fee, lag) in (("base", SCENARIOS["base"]), ("cost_2x", SCENARIOS["cost_2x"]))
        }

        # Export CSV to trading_data/hx_nav/us_combo_<slug>.csv
        csv_df = pd.DataFrame({
            "date": sc_navs["base"].index.strftime("%Y-%m-%d"),
            "nav_base": sc_navs["base"].to_numpy(dtype=float),
            "ret_base": sc_navs["base"].pct_change().fillna(0.0).to_numpy(dtype=float),
            "nav_cost_2x": sc_navs["cost_2x"].to_numpy(dtype=float),
            "nav_delay_1bar": sc_navs["delay_1bar"].to_numpy(dtype=float),
            "spy_nav_base": spy_combo_base.reindex(sc_navs["base"].index).to_numpy(dtype=float),
        })
        # Forward-fill sleeve weights onto daily calendar for transparency
        alpha_df = pd.DataFrame(alpha_hist, index=dates[days], columns=[f"w_{s}" for s in cspec.sleeves])
        alpha_daily = alpha_df.reindex(sc_navs["base"].index).ffill()
        for col in alpha_daily.columns:
            csv_df[col] = alpha_daily[col].to_numpy(dtype=float)

        csv_path = nav_dir / f"us_combo_{cspec.slug}.csv"
        csv_sha = _atomic_write_text(csv_path, csv_df.to_csv(index=False), allow_overwrite=overwrite_nav)
        nav_csv_manifest[cspec.id] = {
            "path": str(require_within_trading_data(L.data_path(csv_path))),
            "rows": int(len(csv_df)),
            "sha256": csv_sha,
        }

        periods_by_sc = {
            sc_name: {pk: period_metrics(sc_navs[sc_name], spy_combo_base, a, b) for pk, (a, b) in PERIODS.items()}
            for sc_name in SCENARIOS
        }
        nn_periods = {
            sc_name: {pk: period_metrics(non_netted[sc_name], spy_combo_base, a, b) for pk in ("full_combo", "y2008", "ex2008") for a, b in [PERIODS[pk]]}
            for sc_name in non_netted
        }
        m_full = periods_by_sc["base"]["full_combo"]
        m_08 = periods_by_sc["base"]["y2008"]
        m_ex = periods_by_sc["base"]["ex2008"]
        sq_ex = period_metrics(sq_combo_base, spy_combo_base, *PERIODS["ex2008"])
        log_ex_full = np.log((1.0 + m_full["net_return"]) / (1.0 + m_full["spy_net_return"]))
        log_ex_08 = np.log((1.0 + m_08["net_return"]) / (1.0 + m_08["spy_net_return"]))
        log_ex_ex08 = np.log((1.0 + m_ex["net_return"]) / (1.0 + m_ex["spy_net_return"]))

        # Pairwise correlation among constituent sleeves (on common_u03)
        sub_corr = correlations["long_excl_u03"]["matrix"]
        pair_corrs = [
            sub_corr[a][b]
            for i, a in enumerate(cspec.sleeves)
            for b in cspec.sleeves[i + 1:]
        ]

        combo_reports[cspec.id] = {
            "slug": cspec.slug,
            "sleeves": list(cspec.sleeves),
            "scheme": cspec.scheme,
            "qqq_free": cspec.qqq_free,
            "description": cspec.description,
            "first_fill": sc_first,
            "max_constituent_corr": float(max(pair_corrs)) if pair_corrs else 0.0,
            "mean_sleeve_weights": {s: float(alpha_hist[:, i].mean()) for i, s in enumerate(cspec.sleeves)},
            "turnovers": sc_turns,
            "periods": periods_by_sc,
            "non_netted_check": nn_periods,
            "annual_base": annual_table(sc_navs["base"], spy_combo_base),
            "annual_cost_2x": annual_table(sc_navs["cost_2x"], spy_combo_base),
            "ex2008_verdict": {
                "net_base": m_ex["net_return"],
                "net_cost_2x": periods_by_sc["cost_2x"]["ex2008"]["net_return"],
                "spy_net": m_ex["spy_net_return"],
                "spy60_qqq40_net": sq_ex["net_return"],
                "excess_vs_spy_base": m_ex["excess_vs_spy"],
                "excess_vs_spy_cost_2x": periods_by_sc["cost_2x"]["ex2008"]["excess_vs_spy"],
                "excess_vs_spy60_qqq40_base": float(m_ex["net_return"] - sq_ex["net_return"]),
                "mdd_base": m_ex["mdd"],
                "spy_mdd": m_ex["spy_mdd"],
                "sharpe_base": m_ex["sharpe"],
                "spy_sharpe": m_ex["spy_sharpe"],
                "beats_spy_raw_base": bool(m_ex["excess_vs_spy"] > 0.0),
                "beats_spy_raw_cost_2x": bool(periods_by_sc["cost_2x"]["ex2008"]["excess_vs_spy"] > 0.0),
                "beats_spy_sharpe_base": bool(m_ex["sharpe"] > m_ex["spy_sharpe"]),
                "share_of_full_log_excess_from_2008": float(log_ex_08 / log_ex_full) if log_ex_full > 1e-6 else None,
                "log_excess_2008": float(log_ex_08),
                "log_excess_ex2008": float(log_ex_ex08),
            },
            "nav_csv": nav_csv_manifest[cspec.id],
        }

    payload = {
        "lane": "H6",
        "scope": "TRAIN_ONLY_NOT_G",
        "exploratory": True,
        "train_cutoff": L.CUTOFF.date().isoformat(),
        "partial_final_year": True,
        "cells_counted_in_denominator": len(COMBO_SPECS),
        "regenerated_individual_sleeves_zero_new_cells": len(SLEEVE_SPECS),
        "combo_start_date": dates[COMBO_START_IDX].date().isoformat(),
        "data_quality": qa,
        "correlations": correlations,
        "sleeves": sleeve_reports,
        "benchmarks": benchmark_reports,
        "combos": combo_reports,
    }
    json_sha = _atomic_write_text(out_json, json.dumps(payload, indent=2, allow_nan=False) + "\n", allow_overwrite=False)
    payload["output_json_sha256"] = json_sha
    return payload


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True, help="New JSON output path inside TRADING_DATA_DIR")
    ap.add_argument("--nav-dir", type=Path, default=None, help="Directory for us_combo_*.csv (default: $TRADING_DATA_DIR/hx_nav)")
    ap.add_argument("--overwrite-nav", action="store_true")
    a = ap.parse_args(argv)
    td = _td_root()
    nav_dir = a.nav_dir if a.nav_dir is not None else (td / "hx_nav")
    res = run_h6(a.out, nav_dir, overwrite_nav=a.overwrite_nav)
    print(f"H6 complete: combos={res['cells_counted_in_denominator']} sleeves={res['regenerated_individual_sleeves_zero_new_cells']} json_sha={res['output_json_sha256'][:12]}")


if __name__ == "__main__":
    main()
