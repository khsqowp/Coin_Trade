"""Lane N1: US Roster v2 (5-Cluster Integration) TRAIN Analysis & 1,000x Circular-Shift Null.

Pre-committed 5 clusters (fixed parameters from H1/H3/M1/M2; ZERO new parameter grid search):
  1. Credit:          LOWDUR_315 (H3J-14, LQD/IEF 315/0.30, biweekly, TLT=0%)
  2. Vol Ratio:       B01X_18    (B01X-18, SPY 15d/126d vol ratio 1.15, weekly)
  3. Correlation:     B25X_15    (B25X-15, SPY-TLT 20d corr -0.50 + 63d mom, weekly)
  4. RealYield + BE:  M123_06    (M123-06, DFII10+T10YIE 42d/0.25bp, biweekly, QQQ=0%, TLT=0%)
  5. USD+Bond COT:    M231_13    (M231-13, DX+ZN/ZB 78w/1.00, weekly Fri, QQQ=0%, TLT=0%)
     (Pre-committed 1 of {M231-13, M218-06} prior to combo evaluation based on M2 DIAG=True,
      #1 circular-shift null p=0.001/z=+3.87, 0/13 negative years, lowest turnover 2.75x.)

Strictly TRAIN-only (<= 2018-10-26). Imports frozen lane_t_us_etf and prior lane modules read-only.
Counts all 12 new 3~5 cluster combo evaluations in `cells_counted_in_denominator`.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from hashlib import file_digest, sha256
from io import BytesIO
import json
import re
import math
import os
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir  # noqa: E402
import h6_us_combo as H6  # noqa: E402  (import-only)
import h8_roster_metrics as M  # noqa: E402  (import-only)
import lane_t_us_etf as L  # noqa: E402  (frozen; import-only)
import m2_cot_data  # noqa: E402  (import-only)
import us_roster_v2_runner as V2
import us_roster_runner as H8  # noqa: E402  (import-only)

EXPECTED_DATA_DIR = Path("/home/noroot/CODE/Coin_Trade/trading_data")
SYMBOLS = L.SYMBOLS
SCENARIOS = L.SCENARIOS
BASE_FEE, BASE_LAG = SCENARIOS["base"]
COMBO_START_IDX = H8.TRAIN_COMBO_START_IDX  # 455 -> 2006-09-11 signal -> 2006-09-12 first fill
INVVOL_WIN = 63
CORR_MERGE_THR = 0.70
NULL_RUNS = 1000
NULL_SEED_BASE = 202612061

SLEEVE_ORDER_5 = ("LOWDUR_315", "B01X_18", "B25X_15", "M123_06", "M231_13")

WINDOWS: dict[str, tuple[str, str]] = {
    "full_common": ("2006-09-12", "2018-10-26"),
    "era1_2006_2011": ("2006-09-12", "2011-12-30"),
    "era2_2012_2018": ("2012-01-01", "2018-10-26"),
    "y2008": ("2008-01-01", "2008-12-31"),
    "ex2008_2009_2018": ("2009-01-01", "2018-10-26"),
    "y2013_taper": ("2013-01-01", "2013-12-31"),
    "y2018_ytd": ("2018-01-01", "2018-10-26"),
}

# Pre-specified structured 3~5 cluster combinations (NO exhaustive combinatorial search):
# - N1REF-01/02 reproduce H8 baseline (H6C-03/04, already counted in H6 -> 0 new cells)
# - N1C-01..N1C-12 are the 12 new 3~5 cluster combinations (6 architectures x {ew, invvol})
@dataclass(frozen=True)
class N1ComboSpec:
    combo_id: str
    slug: str
    sleeves: tuple[str, ...]
    scheme: str          # "ew" | "invvol"
    is_new_cell: bool
    description: str


COMBO_SPECS: tuple[N1ComboSpec, ...] = (
    N1ComboSpec(
        "N1REF-01", "c3_h8_ew", ("LOWDUR_315", "B01X_18", "B25X_15"), "ew", False,
        "H8 baseline 3-cluster (Credit + VolRatio + Corr), EW (= H6C-03)",
    ),
    N1ComboSpec(
        "N1REF-02", "c3_h8_invvol", ("LOWDUR_315", "B01X_18", "B25X_15"), "invvol", False,
        "H8 baseline 3-cluster (Credit + VolRatio + Corr), 63d InvVol (= H6C-04)",
    ),
    N1ComboSpec(
        "N1C-01", "c3_lowdur_m1_m2_ew", ("LOWDUR_315", "M123_06", "M231_13"), "ew", True,
        "3-cluster TLT=0% Macro Trio (Credit + TIPS + COT), EW",
    ),
    N1ComboSpec(
        "N1C-02", "c3_lowdur_m1_m2_invvol", ("LOWDUR_315", "M123_06", "M231_13"), "invvol", True,
        "3-cluster TLT=0% Macro Trio (Credit + TIPS + COT), 63d InvVol",
    ),
    N1ComboSpec(
        "N1C-03", "c4_h8_plus_m1_ew", ("LOWDUR_315", "B01X_18", "B25X_15", "M123_06"), "ew", True,
        "4-cluster (H8 + TIPS Macro M123-06), EW",
    ),
    N1ComboSpec(
        "N1C-04", "c4_h8_plus_m1_invvol", ("LOWDUR_315", "B01X_18", "B25X_15", "M123_06"), "invvol", True,
        "4-cluster (H8 + TIPS Macro M123-06), 63d InvVol",
    ),
    N1ComboSpec(
        "N1C-05", "c4_h8_plus_m2_ew", ("LOWDUR_315", "B01X_18", "B25X_15", "M231_13"), "ew", True,
        "4-cluster (H8 + USD/Bond COT M231-13), EW",
    ),
    N1ComboSpec(
        "N1C-06", "c4_h8_plus_m2_invvol", ("LOWDUR_315", "B01X_18", "B25X_15", "M231_13"), "invvol", True,
        "4-cluster (H8 + USD/Bond COT M231-13), 63d InvVol",
    ),
    N1ComboSpec(
        "N1C-07", "c4_no_b01x_ew", ("LOWDUR_315", "B25X_15", "M123_06", "M231_13"), "ew", True,
        "4-cluster (Drop high-turnover B01X: Credit + Corr + TIPS + COT), EW",
    ),
    N1ComboSpec(
        "N1C-08", "c4_no_b01x_invvol", ("LOWDUR_315", "B25X_15", "M123_06", "M231_13"), "invvol", True,
        "4-cluster (Drop high-turnover B01X: Credit + Corr + TIPS + COT), 63d InvVol",
    ),
    N1ComboSpec(
        "N1C-09", "c4_no_b25x_ew", ("LOWDUR_315", "B01X_18", "M123_06", "M231_13"), "ew", True,
        "4-cluster (Drop B25X: Credit + VolRatio + TIPS + COT), EW",
    ),
    N1ComboSpec(
        "N1C-10", "c4_no_b25x_invvol", ("LOWDUR_315", "B01X_18", "M123_06", "M231_13"), "invvol", True,
        "4-cluster (Drop B25X: Credit + VolRatio + TIPS + COT), 63d InvVol",
    ),
    N1ComboSpec(
        "N1C-11", "c5_all5_ew", ("LOWDUR_315", "B01X_18", "B25X_15", "M123_06", "M231_13"), "ew", True,
        "5-cluster Full Integration (Credit + VolRatio + Corr + TIPS + COT), EW",
    ),
    N1ComboSpec(
        "N1C-12", "c5_all5_invvol", ("LOWDUR_315", "B01X_18", "B25X_15", "M123_06", "M231_13"), "invvol", True,
        "5-cluster Full Integration (Credit + VolRatio + Corr + TIPS + COT), 63d InvVol",
    ),
)


def _require_td_root() -> Path:
    env_val = os.environ.get("TRADING_DATA_DIR")
    if env_val != str(EXPECTED_DATA_DIR):
        raise ValueError(f"TRADING_DATA_DIR must equal {EXPECTED_DATA_DIR}, got {env_val!r}")
    return require_trading_data_dir(env_val)


def _atomic_write_text(path: Path, text: str) -> str:
    payload = text.encode("utf-8")
    H8.write_data_file(path, payload, atomic=True, create_parents=True)
    return sha256(payload).hexdigest()


@dataclass
class SleeveData:
    name: str
    days: np.ndarray
    targets: np.ndarray
    nav_paths: dict[str, pd.Series]
    full_base_nav: np.ndarray
    turnovers: dict[str, float]
    first_fill: str
    parity_max_diff_csv: float
    parity_max_diff_json: float


# Populate only after provenance review of immutable, TRAIN-only references.
TRAIN_REFERENCE_SHA: dict[str, str] = {}


def _train_reference(relative: str) -> bytes:
    expected = TRAIN_REFERENCE_SHA.get(relative)
    if expected is None:
        raise ValueError(f"TRAIN reference lineage not approved: {relative}")
    payload = H8.read_data_file(_require_td_root() / relative, 32 * 1024 * 1024)
    if sha256(payload).hexdigest() != expected:
        raise ValueError(f"TRAIN reference SHA mismatch: {relative}")
    return payload


def _train_json(reference: str) -> dict:
    payload = _train_reference(reference).decode("utf-8")
    for stamp in re.findall(r'"(\d{4}-\d{2}-\d{2})(?:T[^"]*)?"', payload):
        if pd.Timestamp(stamp) > L.CUTOFF:
            raise ValueError(f"post-TRAIN date in reference: {reference}")
    return json.loads(payload)


def regenerate_five_sleeves(adj_o: pd.DataFrame, adj_c: pd.DataFrame) -> tuple[dict[str, SleeveData], dict[str, Any]]:
    """Regenerate all 5 fixed sleeves via frozen/imported modules and verify < 1e-10 parity."""
    td = _require_td_root()
    dates = adj_c.index
    op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)
    n = len(adj_c)

    sched_h8, _ = H8.build_roster_schedules(adj_c, mode="train")
    _, verified, fred, cot, _, provenance = V2.load_train_inputs()
    if not verified.index.equals(dates) or not verified.equals(adj_c):
        raise ValueError("N1 analysis requires the fixed TRAIN ETF input")
    d_m1 = np.arange(260, n - 2, 10, dtype=int)
    t_m1 = V2.targets_m123_06(fred, dates, d_m1, L.CUTOFF)
    d_m2 = m2_cot_data.friday_signal_days(dates, warmup=253, cadence_weeks=1)
    t_m2 = V2.targets_m231_13(cot, dates, d_m2, L.CUTOFF)
    cot_qa = provenance["inputs"]["cot"]

    raw_specs = [
        ("LOWDUR_315", sched_h8["LOWDUR_315"], "hx_nav/us_h3_lowdur.csv",
         "hx_us_h3_r3_20261206.json", "H3-LOWDUR-CADENCE", "H3J-14"),
        ("B01X_18", sched_h8["B01X_18"], "hx_nav/us_b01x_volratio.csv",
         "hx_us_h1_r2_20261206.json", "US-VOL-RATIO-REGIME-X", "B01X-18"),
        ("B25X_15", sched_h8["B25X_15"], "hx_nav/us_b25x_purecorr.csv",
         "hx_us_h1_r3_20261206.json", "US-PURE-CORR-REGIME-X", "B25X-15"),
        ("M123_06", (d_m1, t_m1), "hx_nav/us_m1_m123_06_rybe_spy.csv",
         "m1_us_macro_r2_20261206.json", "M1-REALYIELD-BE-SPYONLY", "M123-06"),
        ("M231_13", (d_m2, t_m2), "hx_nav/us_m2_usdbond_spy.csv",
         "m2_cot_r3_20261206.json", "M2-USDBOND-OUTER", "M231-13"),
    ]

    out: dict[str, SleeveData] = {}
    for name, (days, tgts), csv_rel, json_name, fam_name, cell_id in raw_specs:
        nav_paths: dict[str, pd.Series] = {}
        turns: dict[str, float] = {}
        full_base = None
        first_fill = ""
        start_i = int(days[0])
        sc_res_net: dict[str, float] = {}
        for sc_name, (fee, lag) in SCENARIOS.items():
            nav, first, _, turn = L.simulate(op, cl, days, tgts, fee, lag)
            nav_paths[sc_name] = pd.Series(nav[start_i:], index=dates[start_i:], dtype=float)
            turns[sc_name] = float(turn)
            sc_res_net[sc_name] = float(nav[-1] - 1.0)
            if sc_name == "base":
                full_base = nav
                first_fill = dates[first].date().isoformat()
                nav_f, first_f, turn_f = M.simulate_fast(op, cl, days, tgts, fee, lag)
                if first_f != first or float(np.max(np.abs(nav - nav_f))) > 1e-12 or abs(turn - turn_f) > 1e-12:
                    raise ValueError(f"simulate_fast mismatch for {name}")

        # Verify CSV parity (< 1e-10)
        ref_csv = pd.read_csv(BytesIO(_train_reference(csv_rel)), parse_dates=["date"])
        if not pd.DatetimeIndex(ref_csv["date"]).equals(dates[start_i:]):
            raise ValueError(f"CSV date mismatch for {name}")
        got_arr = nav_paths["base"].to_numpy(dtype=float)
        if len(ref_csv) != len(got_arr):
            raise ValueError(f"CSV length mismatch for {name}: {len(ref_csv)} vs {len(got_arr)}")
        csv_diff = float(np.max(np.abs(got_arr - ref_csv["nav"].to_numpy(dtype=float))))
        if csv_diff >= 1e-10:
            raise ValueError(f"CSV NAV parity failed for {name}: {csv_diff}")

        # Verify source JSON parity (< 1e-10)
        jdata = _train_json(json_name)
        ref_cell = [c for c in jdata["families"][fam_name]["cells"] if c["id"] == cell_id][0]
        json_diffs = [
            abs(sc_res_net[sc] - float(ref_cell["paths"][sc]["net_return"]))
            for sc in ("base", "cost_2x", "delay_1bar")
        ]
        max_jdiff = float(max(json_diffs))
        if max_jdiff >= 1e-10:
            raise ValueError(f"JSON net_return parity failed for {name}: {max_jdiff}")

        out[name] = SleeveData(
            name=name, days=days, targets=tgts, nav_paths=nav_paths,
            full_base_nav=full_base, turnovers=turns, first_fill=first_fill,
            parity_max_diff_csv=csv_diff, parity_max_diff_json=max_jdiff,
        )

    ext_prov = {
        "m1_fred_h15": provenance["inputs"]["fred"],
        "m2_cot_qa": cot_qa,
    }
    return out, ext_prov


def build_combo_targets(
    sleeves: list[SleeveData],
    scheme: str,
    start_idx: int = COMBO_START_IDX,
    vol_win: int = INVVOL_WIN,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Causal ETF-level blend identical to H6/H8 on the union of constituent rebalance days."""
    if scheme not in ("ew", "invvol"):
        raise ValueError(f"unsupported scheme: {scheme}")
    k = len(sleeves)
    day_set = {int(start_idx)}
    for s in sleeves:
        if int(s.days[0]) > start_idx:
            raise ValueError(f"sleeve {s.name} starts at {s.days[0]} > {start_idx}")
        day_set.update(int(d) for d in s.days if int(d) >= start_idx)
    days = np.array(sorted(day_set), dtype=int)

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
                    raise ValueError(f"invalid trailing vol for {sleeves[j].name} at day {d}")
                vols[j] = sd
            inv = 1.0 / vols
            alpha = inv / inv.sum()

        w = np.zeros(len(SYMBOLS), dtype=float)
        for j, s in enumerate(sleeves):
            pos = int(np.searchsorted(s.days, d, side="right")) - 1
            if pos < 0:
                raise ValueError(f"no prior signal for {s.name} at day {d}")
            w += alpha[j] * s.targets[pos]
        w = np.clip(w, 0.0, 1.0)
        w /= w.sum()
        etf_targets[row_i] = w
        alpha_hist[row_i] = alpha

    return days, etf_targets, alpha_hist


def simulate_non_netted_blend(
    sleeves: list[SleeveData],
    days: np.ndarray,
    alpha_hist: np.ndarray,
    dates: pd.DatetimeIndex,
    scenario_name: str,
    fee: float,
    lag: int,
) -> pd.Series:
    """Conservative unnetted cost check: each sleeve pays own fees + ~monthly rebalance fee."""
    start_idx = int(days[0])
    first_fill = start_idx + lag
    final = len(dates) - 1
    k = len(sleeves)
    s_navs = np.column_stack([
        s.nav_paths[scenario_name].reindex(dates).to_numpy(dtype=float)
        for s in sleeves
    ])
    # Monthly rebalance (~every 21 sessions) from start_idx
    monthly_targets = set(int(d) for d in range(start_idx, final, 21))
    alpha_by_fill: dict[int, np.ndarray] = {}
    for m_day in sorted(monthly_targets):
        if m_day + lag >= final:
            continue
        pos = int(np.searchsorted(days, m_day, side="right")) - 1
        alpha_by_fill[m_day + lag] = alpha_hist[max(0, pos)]

    nav = np.ones(len(dates), dtype=float)
    val = np.zeros(k, dtype=float)
    for t in range(first_fill, final + 1):
        if t == first_fill:
            val = alpha_by_fill.get(t, alpha_hist[0]).copy()
        else:
            val = val * (s_navs[t] / s_navs[t - 1])
            if t in alpha_by_fill:
                tot = float(val.sum())
                tgt = alpha_by_fill[t]
                traded = float(np.abs(tgt - val / tot).sum())
                val = tot * (1.0 - fee * traded) * tgt
        nav[t] = float(val.sum())
    return pd.Series(nav[start_idx:], index=dates[start_idx:], dtype=float)


def _null_worker(args: tuple) -> tuple[str, dict[str, Any]]:
    """Run 1,000x circular-shift null + static average-weight benchmark for one combo."""
    combo_id, opens, closes, days, targets, fee, lag, n_runs, seed = args
    start = int(days[0])
    res = M.circular_shift_null(opens, closes, days, targets, fee, lag, n_runs, seed)

    # Also compute z-score against null distribution and static-average-weight Sharpe
    # Recompute exact null std by running deterministic same-seed shifts? Better: compute directly here.
    m = len(days)
    import random
    rng = random.Random(seed)
    pool = list(range(1, m))
    shifts = rng.sample(pool, n_runs) if n_runs <= len(pool) else [rng.randrange(1, m) for _ in range(n_runs)]
    null_sh = np.empty(len(shifts), dtype=float)
    null_net = np.empty(len(shifts), dtype=float)
    for idx_s, sh in enumerate(shifts):
        rolled = np.roll(targets, sh, axis=0)
        n_nav, _, _ = M.simulate_fast(opens, closes, days, rolled, fee, lag)
        dr = n_nav[start + 1:] / n_nav[start:-1] - 1.0
        sd = float(dr.std(ddof=1))
        null_sh[idx_s] = float(dr.mean() / sd * math.sqrt(252.0)) if sd > 0 else 0.0
        null_net[idx_s] = float(n_nav[-1] - 1.0)

    null_std = float(null_sh.std(ddof=1))
    z_sh = float((res["obs_sharpe"] - float(null_sh.mean())) / null_std) if null_std > 0 else 0.0

    # Static average-weight matched benchmark
    avg_w = targets.mean(axis=0)
    avg_w = avg_w / avg_w.sum()
    st_tgts = np.tile(avg_w, (len(days), 1))
    st_nav, _, _ = M.simulate_fast(opens, closes, days, st_tgts, fee, lag)
    st_dr = st_nav[start + 1:] / st_nav[start:-1] - 1.0
    st_sh = float(st_dr.mean() / st_dr.std(ddof=1) * math.sqrt(252.0))
    st_net = float(st_nav[-1] - 1.0)
    st_mdd = float((1.0 - st_nav[start:] / np.maximum.accumulate(st_nav[start:])).max())

    res.update({
        "null_sharpe_std": null_std,
        "null_sharpe_z": z_sh,
        "null_net_mean": float(null_net.mean()),
        "null_net_p95": float(np.percentile(null_net, 95)),
        "static_avg_weights": {SYMBOLS[i]: round(float(avg_w[i]), 4) for i in range(len(SYMBOLS)) if avg_w[i] > 1e-4},
        "static_avg_sharpe": st_sh,
        "static_avg_net_return": st_net,
        "static_avg_mdd": st_mdd,
        "timing_sharpe_gain_vs_static": float(res["obs_sharpe"] - st_sh),
        "n_rebal_steps": int(m),
    })
    return combo_id, res


def run_analysis(out_json: Path, save_navs: bool = True, workers: int | None = None) -> dict[str, Any]:
    td = _require_td_root()
    adj_o, adj_c, qa, prov = H8.load_train_panel()
    dates = adj_c.index
    op, cl = adj_o.to_numpy(dtype=float), adj_c.to_numpy(dtype=float)

    sleeves, ext_prov = regenerate_five_sleeves(adj_o, adj_c)
    benchmarks = H8.simulate_benchmarks(adj_o, adj_c, COMBO_START_IDX)
    spy_c, b6_c = benchmarks["SPY"]["base"], benchmarks["BAL_60_40"]["base"]

    # 1. 5-cluster correlation matrix & >0.70 clustering across windows
    base_nav_map = {k: sleeves[k].nav_paths["base"] for k in SLEEVE_ORDER_5}
    corrs = {
        "full_common_20060912": H6.correlation_analysis(base_nav_map, list(SLEEVE_ORDER_5), "2006-09-12", "2018-10-26"),
        "full_5sleeve_20060602": H6.correlation_analysis(base_nav_map, list(SLEEVE_ORDER_5), "2006-06-02", "2018-10-26"),
        "era1_2006_2011": H6.correlation_analysis(base_nav_map, list(SLEEVE_ORDER_5), "2006-09-12", "2011-12-30"),
        "era2_2012_2018": H6.correlation_analysis(base_nav_map, list(SLEEVE_ORDER_5), "2012-01-01", "2018-10-26"),
        "ex2008_2009_2018": H6.correlation_analysis(base_nav_map, list(SLEEVE_ORDER_5), "2009-01-01", "2018-10-26"),
    }

    # Verify merge rule on primary full common TRAIN correlation matrix
    full_pairs_over = corrs["full_common_20060912"]["pairs_above_threshold"]
    full_clusters = corrs["full_common_20060912"]["single_linkage_clusters"]

    # 2. Individual sleeve metrics on the exact same windows
    sleeve_reports: dict[str, Any] = {}
    for name in SLEEVE_ORDER_5:
        s = sleeves[name]
        win_by_sc = {
            sc: {wk: M.window_metrics(s.nav_paths[sc], spy_c, b6_c, a, b) for wk, (a, b) in WINDOWS.items()}
            for sc in SCENARIOS
        }
        sleeve_reports[name] = {
            "first_fill": s.first_fill,
            "n_rebal_steps": int(len(s.days)),
            "turnovers": s.turnovers,
            "parity_max_diff_csv": s.parity_max_diff_csv,
            "parity_max_diff_json": s.parity_max_diff_json,
            "windows": win_by_sc,
            "annual_common": M.annual_summary(s.nav_paths["base"].loc["2006-09-12":], spy_c, b6_c),
        }

    bench_reports = {
        bn: {
            "windows": {wk: M.window_metrics(benchmarks[bn]["base"], spy_c, b6_c, a, b) for wk, (a, b) in WINDOWS.items()},
            "annual_common": M.annual_summary(benchmarks[bn]["base"], spy_c, b6_c),
        }
        for bn in ("SPY", "BAL_60_40", "SPY60_QQQ40")
    }

    # 3. Build & simulate all 14 combinations (2 H8 refs + 12 new N1 cells)
    combo_schedules: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    combo_reports: dict[str, Any] = {}
    null_tasks = []
    nav_dir = td / "hx_nav"

    for idx_c, cspec in enumerate(COMBO_SPECS):
        c_sleeves = [sleeves[s] for s in cspec.sleeves]
        days, tgts, alpha_hist = build_combo_targets(c_sleeves, cspec.scheme, COMBO_START_IDX, INVVOL_WIN)
        combo_schedules[cspec.combo_id] = (days, tgts, alpha_hist)

        sc_navs: dict[str, pd.Series] = {}
        sc_turns: dict[str, float] = {}
        sc_first = ""
        for sc_name, (fee, lag) in SCENARIOS.items():
            nav, first, _, turn = L.simulate(op, cl, days, tgts, fee, lag)
            sc_navs[sc_name] = pd.Series(nav[COMBO_START_IDX:], index=dates[COMBO_START_IDX:], dtype=float)
            sc_turns[sc_name] = float(turn)
            if sc_name == "base":
                sc_first = dates[first].date().isoformat()
                nav_f, first_f, turn_f = M.simulate_fast(op, cl, days, tgts, fee, lag)
                if first_f != first or float(np.max(np.abs(nav - nav_f))) > 1e-12:
                    raise ValueError(f"simulate_fast mismatch for {cspec.combo_id}")

        # Verify H8 baseline exact parity against H6 JSON
        if cspec.combo_id in ("N1REF-01", "N1REF-02"):
            h6_ref = _train_json("hx_us_h6_combo_20261206.json")
            h6_id = "H6C-03" if cspec.combo_id == "N1REF-01" else "H6C-04"
            ref_net = float(h6_ref["combos"][h6_id]["periods"]["base"]["full_combo"]["net_return"])
            got_net = float(sc_navs["base"].iloc[-1] / sc_navs["base"].iloc[0] - 1.0)
            if abs(got_net - ref_net) >= 1e-10:
                raise ValueError(f"H6 parity failed for {cspec.combo_id} vs {h6_id}: {abs(got_net - ref_net)}")

        nn_b = simulate_non_netted_blend(c_sleeves, days, alpha_hist, dates, "base", *SCENARIOS["base"])
        nn_2 = simulate_non_netted_blend(c_sleeves, days, alpha_hist, dates, "cost_2x", *SCENARIOS["cost_2x"])

        win_by_sc = {
            sc: {wk: M.window_metrics(sc_navs[sc], spy_c, b6_c, a, b) for wk, (a, b) in WINDOWS.items()}
            for sc in SCENARIOS
        }
        nn_wins = {
            "base": {wk: M.window_metrics(nn_b, spy_c, b6_c, a, b) for wk, (a, b) in WINDOWS.items()},
            "cost_2x": {wk: M.window_metrics(nn_2, spy_c, b6_c, a, b) for wk, (a, b) in WINDOWS.items()},
        }
        ann_b = M.annual_summary(sc_navs["base"], spy_c, b6_c)
        ann_2x = M.annual_summary(sc_navs["cost_2x"], spy_c, b6_c)

        # 2008 log-excess dependency
        m_full = win_by_sc["base"]["full_common"]
        m_08 = win_by_sc["base"]["y2008"]
        m_ex08 = win_by_sc["base"]["ex2008_2009_2018"]
        m_e2 = win_by_sc["base"]["era2_2012_2018"]
        m_e2_2x = win_by_sc["cost_2x"]["era2_2012_2018"]
        m_e2_d1 = win_by_sc["delay_1bar"]["era2_2012_2018"]

        log_ex_full = math.log((1.0 + m_full["net_return"]) / (1.0 + m_full["spy_net_return"]))
        log_ex_08 = math.log((1.0 + m_08["net_return"]) / (1.0 + m_08["spy_net_return"]))
        dep_2008 = float(log_ex_08 / log_ex_full) if log_ex_full > 1e-6 else None

        # Constituent correlations (full common and era2)
        c_full_mat = corrs["full_common_20060912"]["matrix"]
        c_e2_mat = corrs["era2_2012_2018"]["matrix"]
        pair_full = [c_full_mat[a][b] for i, a in enumerate(cspec.sleeves) for b in cspec.sleeves[i + 1:]]
        pair_e2 = [c_e2_mat[a][b] for i, a in enumerate(cspec.sleeves) for b in cspec.sleeves[i + 1:]]

        # Save combo NAV CSV (us_n1_<slug>.csv) for new combos
        nav_meta = None
        if save_navs and cspec.is_new_cell:
            csv_df = pd.DataFrame({
                "date": sc_navs["base"].index.strftime("%Y-%m-%d"),
                "nav_base": sc_navs["base"].to_numpy(dtype=float),
                "ret_base": sc_navs["base"].pct_change().fillna(0.0).to_numpy(dtype=float),
                "nav_cost_2x": sc_navs["cost_2x"].to_numpy(dtype=float),
                "nav_delay_1bar": sc_navs["delay_1bar"].to_numpy(dtype=float),
            })
            csv_path = nav_dir / f"us_n1_{cspec.slug}.csv"
            csv_sha = _atomic_write_text(csv_path, csv_df.to_csv(index=False))
            nav_meta = {"path": str(csv_path), "rows": int(len(csv_df)), "sha256_12": csv_sha[:12]}

        combo_reports[cspec.combo_id] = {
            "combo_id": cspec.combo_id,
            "slug": cspec.slug,
            "sleeves": list(cspec.sleeves),
            "n_clusters": len(cspec.sleeves),
            "scheme": cspec.scheme,
            "is_new_cell": cspec.is_new_cell,
            "description": cspec.description,
            "first_fill": sc_first,
            "n_rebal_steps": int(len(days)),
            "max_constituent_corr_full": float(max(pair_full)),
            "max_constituent_corr_era2": float(max(pair_e2)),
            "mean_sleeve_weights": {s: round(float(alpha_hist[:, i].mean()), 4) for i, s in enumerate(cspec.sleeves)},
            "turnovers": sc_turns,
            "windows": win_by_sc,
            "non_netted_check": nn_wins,
            "annual_base": ann_b,
            "annual_cost_2x": ann_2x,
            "era2_vs_60_40_summary": {
                "base_beats_net": bool(m_e2["net_return"] > m_e2["b6040_net_return"]),
                "base_beats_mdd": bool(m_e2["mdd"] <= m_e2["b6040_mdd"]),
                "base_beats_sharpe": bool(m_e2["sharpe"] > m_e2["b6040_sharpe"]),
                "base_beats_all3": bool(
                    m_e2["net_return"] > m_e2["b6040_net_return"]
                    and m_e2["mdd"] <= m_e2["b6040_mdd"]
                    and m_e2["sharpe"] > m_e2["b6040_sharpe"]
                ),
                "cost2x_beats_sharpe": bool(m_e2_2x["sharpe"] > m_e2_2x["b6040_sharpe"]),
                "cost2x_beats_all3": bool(
                    m_e2_2x["net_return"] > m_e2_2x["b6040_net_return"]
                    and m_e2_2x["mdd"] <= m_e2_2x["b6040_mdd"]
                    and m_e2_2x["sharpe"] > m_e2_2x["b6040_sharpe"]
                ),
                "delay1_beats_all3": bool(
                    m_e2_d1["net_return"] > m_e2_d1["b6040_net_return"]
                    and m_e2_d1["mdd"] <= m_e2_d1["b6040_mdd"]
                    and m_e2_d1["sharpe"] > m_e2_d1["b6040_sharpe"]
                ),
            },
            "ex2008_vs_60_40_summary": {
                "base_beats_net": bool(m_ex08["net_return"] > m_ex08["b6040_net_return"]),
                "base_beats_mdd": bool(m_ex08["mdd"] <= m_ex08["b6040_mdd"]),
                "base_beats_sharpe": bool(m_ex08["sharpe"] > m_ex08["b6040_sharpe"]),
                "share_of_full_log_excess_from_2008": dep_2008,
            },
            "nav_csv": nav_meta,
        }

        null_tasks.append((
            cspec.combo_id, op, cl, days, tgts, BASE_FEE, BASE_LAG, NULL_RUNS, NULL_SEED_BASE + idx_c,
        ))

    # 4. Run 1,000x circular-shift null in parallel across all 14 combinations
    max_w = workers if workers is not None else min(os.cpu_count() or 4, len(null_tasks))
    with ProcessPoolExecutor(max_workers=max_w) as ex:
        for cid, nres in ex.map(_null_worker, null_tasks):
            combo_reports[cid]["circular_shift_null"] = nres

    # Holm-Bonferroni across the 12 new combos (and across all 14)
    p_new = {c.combo_id: combo_reports[c.combo_id]["circular_shift_null"]["emp_p_sharpe"]
             for c in COMBO_SPECS if c.is_new_cell}
    p_all = {c.combo_id: combo_reports[c.combo_id]["circular_shift_null"]["emp_p_sharpe"]
             for c in COMBO_SPECS}
    holm_new = M.holm_bonferroni(p_new)
    holm_all = M.holm_bonferroni(p_all)
    for cid in combo_reports:
        combo_reports[cid]["circular_shift_null"]["holm_p_12_new"] = holm_new.get(cid)
        combo_reports[cid]["circular_shift_null"]["holm_p_14_all"] = holm_all[cid]

    new_cells = sum(1 for c in COMBO_SPECS if c.is_new_cell)
    payload: dict[str, Any] = {
        "lane": "N1",
        "scope": "TRAIN_ONLY_NOT_G",
        "exploratory": True,
        "train_cutoff": L.CUTOFF.date().isoformat(),
        "cells_counted_in_denominator": new_cells,
        "reference_reproduced_cells_zero_new": len(COMBO_SPECS) - new_cells,
        "precommitted_m2_choice": {
            "selected": "M231_13 (M2-USDBOND-OUTER, win=78, thr=1.0)",
            "rejected_alternative_unrun": "M218_06 (M2-USD-PUREIEF, win=52, thr=0.5)",
            "reason": "Pre-committed prior to N1 combo runs based on M2 DIAG=True interior plateau, #1 circular-shift null (p=0.001, z=+3.87), 0/13 negative years, lowest turnover (2.75x).",
        },
        "cluster_merge_audit": {
            "threshold": CORR_MERGE_THR,
            "full_common_pairs_over_070": full_pairs_over,
            "full_common_clusters": full_clusters,
            "n_independent_clusters_full_common": len(full_clusters),
            "era2_pairs_over_070": corrs["era2_2012_2018"]["pairs_above_threshold"],
        },
        "combo_start_date": dates[COMBO_START_IDX].date().isoformat(),
        "null_runs": NULL_RUNS,
        "null_seed_base": NULL_SEED_BASE,
        "code_sha256": file_digest(Path(__file__).open("rb"), "sha256").hexdigest(),
        "provenance": {"etf": prov, "external": ext_prov},
        "data_quality": qa,
        "correlations": corrs,
        "benchmarks": bench_reports,
        "sleeves": sleeve_reports,
        "combos": combo_reports,
    }
    json_sha = _atomic_write_text(out_json, json.dumps(payload, indent=2, allow_nan=False) + "\n")
    payload["output_json_sha256"] = json_sha
    return payload


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--no-save-navs", action="store_true")
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args(argv)
    res = run_analysis(args.out, save_navs=not args.no_save_navs, workers=args.workers)
    print(f"N1 analysis OK: out={args.out} sha={res['output_json_sha256'][:12]} cells={res['cells_counted_in_denominator']}")


if __name__ == "__main__":
    main()
