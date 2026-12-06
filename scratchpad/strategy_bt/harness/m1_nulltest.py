"""Lane M1 1,000x circular-shift null test, DSR, year-block bootstrap, regime-switch audit,
and correlation matrix vs existing US (X01/B01X/B25X/LOWDUR/SPY) and Coin (I37/I06/C12/C28) NAVs.

Zero new strategy cells are searched (cells_counted_in_denominator = 0).
Reuses nulltest_us.py and frozen lane_t_us_etf.py read-only.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hx_us  # noqa: E402
import lane_t_us_etf as L  # noqa: E402  (frozen; import-only)
import m1_data  # noqa: E402
import m1_plugins  # noqa: E402
import m1_run  # noqa: E402
import nulltest_us as NT  # noqa: E402  (import-only)

M1_TOTAL_CELLS = 402  # R1 (260) + R2 (142)


def _plugin_map() -> dict[str, m1_plugins.M1Plugin]:
    return {p.name: p for p in (*m1_plugins.PLUGINS_R1, *m1_plugins.PLUGINS_R2)}


# 16 FLAG representatives spanning all 8 FLAG-producing M1 pillars (incl. QQQ=0%, TLT=0% ablations)
FLAG_SPECS_DEF: tuple[tuple[str, str, str, object, object], ...] = (
    ("m123_06_rybe_spy", "M1-REALYIELD-BE-SPYONLY", "M123-06", 42, 0.25),
    ("m123_14_rybe_spy126", "M1-REALYIELD-BE-SPYONLY", "M123-14", 126, 0.25),
    ("m117_07_be_ext21", "M1-BREAKEVEN-INFL-EXT", "M117-07", 21, 0.20),
    ("m117_14_be_ext42", "M1-BREAKEVEN-INFL-EXT", "M117-14", 42, 0.50),
    ("m117_24_be_ext126", "M1-BREAKEVEN-INFL-EXT", "M117-24", 126, 0.50),
    ("m109_02_be_r1", "M1-BREAKEVEN-INFL", "M109-02", 21, 0.20),
    ("m109_11_be_r1_126", "M1-BREAKEVEN-INFL", "M109-11", 126, 0.35),
    ("m108_03_realyield", "M1-REALYIELD-DIR", "M108-03", 21, 0.40),
    ("m102_15_postinv", "M1-YC-POST-INVERSION", "M102-15", 378, 0.50),
    ("m119_12_postinv_spy", "M1-POSTINV-EXT-SPYONLY", "M119-12", 378, 0.75),
    ("m120_17_vixterm", "M1-VIX-TERM-1Y-LOWDUR", "M120-17", 42, 0.95),
    ("m121_13_vixterm_spy", "M1-VIX-TERM-1Y-SPYONLY", "M121-13", 42, 0.95),
    ("m105_20_baa", "M1-CREDIT-BAA-CHG", "M105-20", 252, 1.50),
    ("m107_14_baalvl", "M1-CREDIT-LVL-MOM", "M107-14", 252, 0.65),
    ("m122_10_qualspr_spy", "M1-QUALITY-SPR-SPYONLY", "M122-10", 126, 0.50),
    ("m116_15_comp3p", "M1-MACRO-COMPOSITE-3P", "M116-15", 252, 0.75),
)


def _count_regime_switches(targets: np.ndarray) -> dict[str, Any]:
    changes = 0
    for i in range(1, len(targets)):
        if not np.allclose(targets[i], targets[i - 1], atol=1e-9):
            changes += 1
    # Unique allocation states & time share
    uniq: list[np.ndarray] = []
    counts: list[int] = []
    for row in targets:
        found = False
        for j, u in enumerate(uniq):
            if np.allclose(row, u, atol=1e-9):
                counts[j] += 1
                found = True
                break
        if not found:
            uniq.append(row.copy())
            counts.append(1)
    shares = [round(c / len(targets), 4) for c in counts]
    return {
        "n_rebal_steps": int(len(targets)),
        "n_regime_switches": int(changes),
        "n_unique_states": int(len(uniq)),
        "state_time_shares": shares,
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Lane M1 1,000x null test & correlation auditor")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n-circ", type=int, default=1000)
    ap.add_argument("--n-rand", type=int, default=1000)
    ap.add_argument("--n-boot", type=int, default=5000)
    ap.add_argument("--save-navs", action="store_true")
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args(argv)

    out = L.data_path(args.out)
    if out.exists():
        raise SystemExit(f"output already exists: {out}")

    _, _, adj_o, adj_c, qa = hx_us.load_panel()
    raw = m1_data.load_external_raw()
    feat = m1_data.build_pit_features(raw, adj_c.index)
    ref_rets = m1_run.load_existing_nav_returns()
    pmap = _plugin_map()

    specs = [(lbl, pmap[fam], cid, p0, p1) for lbl, fam, cid, p0, p1 in FLAG_SPECS_DEF]
    payload = m1_run.run_nulltest_batch(
        specs, adj_o, adj_c, feat, ref_rets,
        m1_total_cells=M1_TOTAL_CELLS,
        n_circ=args.n_circ,
        n_rand=args.n_rand,
        n_boot=args.n_boot,
        save_nav_prefix=args.save_navs,
        workers=args.workers,
    )

    # Add regime switch counts & Holm-Bonferroni across all 16 candidates
    n_tot = len(adj_c)
    for lbl, fam, cid, p0, p1 in FLAG_SPECS_DEF:
        p = pmap[fam]
        days = np.arange(p.warmup, n_tot - 2, int(p.step(p0, p1)), dtype=int)
        tgts = p.weights(adj_c, adj_o, feat, days, p0, p1)
        payload["candidates"][lbl]["regime_activity"] = _count_regime_switches(tgts)

    cands = payload["candidates"]
    p_maps = {
        "raw_sharpe_param": {k: v["observed"]["sharpe"]["p_raw_sr"] for k, v in cands.items()},
        "circular_shift_emp": {k: v["nulls"]["circular_shift"]["p_emp_sharpe"] for k, v in cands.items()},
        "circular_shift_norm_approx": {k: v["nulls"]["circular_shift"]["p_norm_approx_sharpe"] for k, v in cands.items()},
    }
    payload["multiple_testing"] = {
        dk: {mk: NT.bonferroni_holm_adjust(pm, nt) for mk, pm in p_maps.items()}
        for dk, nt in payload["denominators"].items()
    }
    payload["data_quality"] = qa
    payload["external_provenance"] = raw.provenance

    L.write_output(out, json.dumps(payload, indent=2, allow_nan=False) + "\n")

    print("\n=== Lane M1 Null Test Results (1,000x Circular Shift + Correlations) ===")
    hdr = (
        f"{'label':22s} {'net':>6s} {'mdd':>5s} {'Sh':>5s} {'b08':>6s} {'b18':>6s} {'ex08':>6s} "
        f"{'sw':>3s} {'pCircSh':>7s} {'pCircNt':>7s} {'zCirc':>6s} {'pEp':>6s} {'DSR_all':>7s} "
        f"{'cX01':>5s} {'cLOW':>5s} {'cB01':>5s} {'cB25':>5s} {'cSPY':>5s} {'cC28':>5s}"
    )
    print(hdr)
    for lbl, v in sorted(cands.items(), key=lambda kv: kv[1]["nulls"]["circular_shift"]["p_emp_sharpe"]):
        obs = v["observed"]
        nc = v["nulls"]["circular_shift"]
        ne = v["nulls"]["random_episode_permute"]
        ex = obs["ex2008"]
        sw = v["regime_activity"]["n_regime_switches"]
        dsr = v["dsr_raw"]["us_cumulative_with_m1"]["dsr"]
        co = v["correlations_vs_existing"]
        fmt_c = lambda k: f"{co[k]['corr']:+.2f}" if co[k]["corr"] is not None else "  N/A"
        print(
            f"{lbl:22s} {obs['net_return']:+6.2f} {obs['max_drawdown']:5.2f} {obs['sharpe']['sharpe_ann']:5.2f} "
            f"{obs['bear_relative']['2008']:+6.2f} {obs['bear_relative']['2018']:+6.3f} {ex['ex08_net']:+6.2f} "
            f"{sw:3d} {nc['p_emp_sharpe']:7.4f} {nc['p_emp_net']:7.4f} {nc['z_sharpe']:+6.2f} {ne['p_emp_sharpe']:6.4f} {dsr:7.3f} "
            f"{fmt_c('X01'):>5s} {fmt_c('LOWDUR'):>5s} {fmt_c('B01X'):>5s} {fmt_c('B25X'):>5s} {fmt_c('SPY'):>5s} {fmt_c('C28-06'):>5s}"
        )
    print(f"\nSaved: {out} (cells_counted_in_denominator=0)")


if __name__ == "__main__":
    main()
