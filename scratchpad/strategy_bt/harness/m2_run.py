"""Lane M2 US CFTC COT runner (TRAIN <= 2018-10-26, frozen lane_t_us_etf import-only).

Reuses frozen lane_t_us_etf.evaluate_family with exact weekly Friday signal days
(Tuesday as-of -> Friday close signal -> Monday open execution via lag=1).
Every evaluated cell is counted in cells_counted_in_denominator.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
for _p in (str(HERE), str(AWS_SPRINT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hx_us
import lane_t_us_etf as L  # frozen; import-only
import m2_cot_data as C
import m2_plugins as P
import nulltest_us as NU  # import-only; reuses simulate_fast & spy_benchmark_nav


def is_flag_cell(cell: dict) -> bool:
    """Exact report_us.py FLAG predicate."""
    b = cell["paths"]["base"]
    x = cell["paths"]["cost_2x"]
    y = cell["paths"]["delay_1bar"]
    br = b["bear_relative"]
    sp = b["spy"]
    return bool(
        b["net_return"] > sp["net_return"]
        and b["max_drawdown"] <= 0.8 * sp["max_drawdown"]
        and x["net_return"] > 0.0
        and y["net_return"] > 0.0
        and all(v is not None and v >= 0.0 for v in br.values())
    )


def ex2008_metrics(nav: np.ndarray, spy_nav: np.ndarray, dates: pd.DatetimeIndex, start: int) -> dict:
    """Compute exact 2008 vs 2009-01..2018-10 (ex-2008) performance breakdown."""
    s_nav = pd.Series(nav[start:], index=dates[start:])
    b_nav = pd.Series(spy_nav[start:], index=dates[start:])
    r_s = s_nav.pct_change().dropna()
    r_b = b_nav.pct_change().dropna()

    def _window_stats(mask: np.ndarray) -> dict:
        rs = r_s.loc[mask]
        rb = r_b.loc[mask]
        if len(rs) < 20:
            return {"n_days": int(len(rs)), "net": None, "spy_net": None, "rel_net": None, "mdd": None, "sharpe": None, "spy_sharpe": None}
        eq = (1.0 + rs).cumprod()
        beq = (1.0 + rb).cumprod()
        peaks = np.maximum.accumulate(eq.to_numpy(dtype=float))
        mdd = float(np.max(1.0 - eq.to_numpy(dtype=float) / peaks))
        sd = float(rs.std(ddof=1))
        bsd = float(rb.std(ddof=1))
        sh = float(rs.mean() / sd * math.sqrt(252.0)) if sd > 0 else 0.0
        bsh = float(rb.mean() / bsd * math.sqrt(252.0)) if bsd > 0 else 0.0
        net = float(eq.iloc[-1] - 1.0)
        bnet = float(beq.iloc[-1] - 1.0)
        return {
            "n_days": int(len(rs)),
            "net": net,
            "spy_net": bnet,
            "rel_net": net - bnet,
            "mdd": mdd,
            "sharpe": sh,
            "spy_sharpe": bsh,
        }

    ex08_mask = np.asarray(r_s.index >= pd.Timestamp("2009-01-01"), dtype=bool)
    y08_mask = np.asarray(r_s.index.year == 2008, dtype=bool)
    full_log_ex = math.log(float(s_nav.iloc[-1])) - math.log(float(b_nav.iloc[-1]))
    st_08 = _window_stats(y08_mask)
    st_ex08 = _window_stats(ex08_mask)
    if st_08["net"] is not None and abs(full_log_ex) > 1e-9:
        log_ex_08 = math.log(1.0 + st_08["net"]) - math.log(1.0 + st_08["spy_net"])
        dep_08 = float(log_ex_08 / full_log_ex)
    else:
        dep_08 = None
    return {
        "y2008": st_08,
        "ex2008_2009_2018": st_ex08,
        "y2008_log_excess_share": dep_08,
    }


def run_m2_plugins(
    plugins: list[P.M2Plugin],
    panel,
    extra_lag_days: int = 0,
) -> tuple[dict, dict, dict]:
    """Run M2 plugins through frozen lane_t_us_etf.evaluate_family."""
    _, _, adj_o, adj_c, qa = panel
    cot_cache: dict[str, dict[str, pd.DataFrame]] = {}
    cot_qas: dict[str, dict] = {}
    out: dict[str, dict] = {}

    opens_np = adj_o.to_numpy(dtype=float)
    closes_np = adj_c.to_numpy(dtype=float)

    for p in plugins:
        if p.cot_kind not in cot_cache:
            tabs, cqa = C.load_cot_weekly(kind=p.cot_kind, extra_lag_days=extra_lag_days)
            cot_cache[p.cot_kind] = tabs
            cot_qas[p.cot_kind] = cqa
        cot_tabs = cot_cache[p.cot_kind]

        fam_res = L.evaluate_family(
            p.prefix, adj_o, adj_c, p.axes, p.axis_names,
            lambda a, b, p=p: C.friday_signal_days(adj_c.index, p.warmup, p.cadence_weeks(a, b)),
            lambda days, a, b, p=p, ct=cot_tabs: p.weights(adj_c, adj_o, days, a, b, cot=ct),
        )
        # Annotate every cell with FLAG and ex-2008 diagnostics (zero extra search!)
        a0_name, a1_name = p.axis_names
        for cell in fam_res["cells"]:
            a = cell[a0_name]
            b = cell[a1_name]
            days = C.friday_signal_days(adj_c.index, p.warmup, p.cadence_weeks(a, b))
            targets = p.weights(adj_c, adj_o, days, a, b, cot=cot_tabs)
            nav, first, _ = NU.simulate_fast(opens_np, closes_np, days, targets, NU.BASE_FEE, NU.BASE_LAG)
            spy_nav = NU.spy_benchmark_nav(opens_np, closes_np, first, NU.BASE_FEE)
            cell["flag"] = is_flag_cell(cell)
            cell["ex2008"] = ex2008_metrics(nav, spy_nav, adj_c.index, int(days[0]))
            r_all = NU.nav_to_daily_returns(nav, int(days[0]))
            sd_all = float(np.std(r_all, ddof=1))
            cell["base_sharpe_ann"] = float(np.mean(r_all) / sd_all * math.sqrt(252.0)) if sd_all > 0 else 0.0
        fam_res["cot_kind"] = p.cot_kind
        fam_res["axis_names"] = list(p.axis_names)
        fam_res["description"] = p.description
        fam_res["flagged_cells"] = int(sum(1 for c in fam_res["cells"] if c["flag"]))
        out[p.name] = fam_res

    return out, qa, cot_qas


def print_summary(fams: dict) -> None:
    total_cells = sum(f["settings"] for f in fams.values())
    total_flags = sum(f["flagged_cells"] for f in fams.values())
    print(f"=== M2 SUMMARY: families={len(fams)} cells={total_cells} flagged={total_flags} ===")
    for fam, f in fams.items():
        cells = f["cells"]
        a0_name, a1_name = f["axis_names"]
        nets = sorted(c["paths"]["base"]["net_return"] for c in cells)
        mdds = sorted(c["paths"]["base"]["max_drawdown"] for c in cells)
        med_net = nets[len(nets) // 2]
        med_mdd = mdds[len(mdds) // 2]
        top = sorted(
            cells,
            key=lambda c: (c["flag"], c["base_sharpe_ann"], c["paths"]["base"]["net_return"]),
            reverse=True,
        )[:2]
        print(f"{fam} ({f['cot_kind']}): n={len(cells)} flag={f['flagged_cells']} medNet={med_net:.2f} medMDD={med_mdd:.2f}")
        for c in top:
            b = c["paths"]["base"]
            x = c["paths"]["cost_2x"]
            y = c["paths"]["delay_1bar"]
            br = b["bear_relative"]
            b08 = br.get(2008, br.get("2008", 0.0))
            b18 = br.get(2018, br.get("2018", 0.0))
            ex = c["ex2008"]["ex2008_2009_2018"]
            print(
                f"   {c['id']} ({a0_name}={c[a0_name]}, {a1_name}={c[a1_name]}) net={b['net_return']:.2f} mdd={b['max_drawdown']:.2f} "
                f"sh={c['base_sharpe_ann']:.2f} 2x={x['net_return']:.2f} d1={y['net_return']:.2f} "
                f"b08={b08:+.2f} b18={b18:+.3f} "
                f"ex08_net={ex['net']:.2f}(spy={ex['spy_net']:.2f}) ex08_sh={ex['sharpe']:.2f} "
                f"turn={b['annualized_turnover']:.1f} {'FLAG' if c['flag'] else ''}"
            )


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--round", choices=("r1", "r2", "r3", "all"), default="r1")
    ap.add_argument("--only", default="")
    ap.add_argument("--extra-lag-days", type=int, default=0)
    args = ap.parse_args(argv)

    out_path = L.data_path(args.out)
    if out_path.exists():
        raise SystemExit(f"output already exists: {out_path}")

    pool_map = {
        "r1": P.PLUGINS_R1,
        "r2": getattr(P, "PLUGINS_R2", []),
        "r3": getattr(P, "PLUGINS_R3", []),
        "all": P.ALL_PLUGINS,
    }
    pool = pool_map[args.round]
    only = {s.strip() for s in args.only.split(",") if s.strip()}
    sel = [p for p in pool if not only or p.name in only]
    if not sel:
        raise SystemExit(f"no plugins selected for round={args.round} only={args.only}")

    fams, qa, cot_qas = run_m2_plugins(sel, hx_us.load_panel(), extra_lag_days=args.extra_lag_days)
    cells = sum(f["settings"] for f in fams.values())
    payload = {
        "lane": "M2",
        "harness": "m2_cot_us",
        "round": args.round,
        "scope": "TRAIN_ONLY_NOT_G",
        "exploratory": True,
        "train_cutoff": L.CUTOFF.date().isoformat(),
        "extra_lag_days": int(args.extra_lag_days),
        "cells_counted_in_denominator": cells,
        "flagged_cells_total": sum(f["flagged_cells"] for f in fams.values()),
        "data_quality": qa,
        "cot_quality": cot_qas,
        "families": fams,
    }
    L.write_output(out_path, json.dumps(payload, allow_nan=False))
    print_summary(fams)
    print(f"Wrote {out_path} ({out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
