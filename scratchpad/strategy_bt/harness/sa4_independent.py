"""Additional independent numeric and contract reproductions."""
from dataclasses import replace
import json
import os

import sa4_audit as audit
import numpy as np
import pandas as pd

from research_paths import create_exclusive_data_file


def reproduce():
    ev, ld, reg, fx = audit.ev, audit.ld, audit.reg, audit.fx
    p = fx._make_flat_coin_panel(n_days=16, n_syms=2, price=100.)
    days = np.array([1, 5, 9])
    shorts = np.tile([-1., 0.], (3, 1))
    gap = p.mark_opens.copy()
    gap[3, 0] = 225.
    busted = replace(p, opens=gap, mark_opens=gap)
    obs = ev.simulate_coin_weights(busted, days, shorts, fee=0.)
    null = ev.circular_shift_null_coin(busted, days, shorts, fee=0., n_shifts=1000)
    out = {"B2": {"observed": obs["metrics"]["net_return"], "null_median": null["null_net_median"],
                  "p_net": null["emp_p_net"]}}
    coin_panel = audit.synth_coin()
    spec = reg.get_plugin("ba2_coin_momentum")
    cell = audit.cell(spec, coin_panel)
    wrong = replace(coin_panel, min_qvol_usd=77.)
    try:
        ev.evaluate_cell(cell, wrong)
        out["B4"] = "accepted"
    except ValueError as exc:
        out["B4"] = str(exc)

    us = audit.synth_us()
    date = pd.bdate_range("2007-12-14", periods=50)
    nav = np.cumprod(np.r_[1., np.tile([1.003, 1.001], 25)[:49]])
    result = ev.time_oos_split(nav, 252., bench_nav=nav * np.linspace(1, 1.2, 50), dates=date)
    split = ev.symbol_half_split_us(us, reg.get_plugin("ba2_us_cross_asset_mom"),
                                   reg.get_plugin("ba2_us_cross_asset_mom").default_params, seed=3)
    out["M2"] = {"time_gate": result["time_oos_pass"],
                 "half_excess": [result["time_first_half_excess"], result["time_second_half_excess"]],
                 "non_ief_intersection": sorted(set(split["symbol_half_a_symbols"]) & set(split["symbol_half_b_symbols"])),
                 "actual_reference": "IEF retained in both halves; reference price inputs retained"}
    out["M3"] = dict(coin_panel.provenance)
    delist = fx._make_flat_coin_panel(n_days=16, n_syms=2, price=100., delist_day=(None, 7))
    long = np.array([[0., 1.]])
    exit_result = ev.simulate_coin_weights(delist, np.array([2]), long, fee=0., haircut=.25)
    out["M4"] = {"forced": exit_result["metrics"]["forced_delist_exits"],
                 "nav": float(exit_result["nav"][-1]),
                 "annual_turnover": exit_result["metrics"]["annual_turnover"],
                 "synthetic_production_style_delist_day_eligibility":
                     [bool(coin_panel.eligible[d, j]) for j, d in enumerate(coin_panel.delist_day) if d is not None]}
    try:
        ev.evaluate_cell_safe(cell, wrong, n_null_shifts=1000)
        contract_error = "accepted"
    except ValueError as exc:
        contract_error = str(exc)
    from unittest.mock import patch
    with patch.object(ev, "simulate_coin_weights", side_effect=ValueError("synthetic execution failure")):
        guard = ev.evaluate_cell_safe(cell, coin_panel, n_null_shifts=1000)
    out["M5"] = {"draws": null["n_shifts"], "unique": null["n_unique_sampled_shifts"],
                 "resolution": null["min_achievable_p"], "failed_cell_counted": guard["counts_in_denominator"],
                 "contract_failure_escaped": contract_error}
    survivors = audit.synth_coin("survivor_only")
    out["M6"] = {k: bool(np.array_equal(getattr(coin_panel, k)[..., :survivors.n_symbols],
                                       getattr(survivors, k), equal_nan=True))
                 for k in ("opens", "closes", "eligible", "settlements", "spot_closes")}
    funding = p.settlements.copy()
    funding[4, 0, 0] = 2.5
    funding[4, 1, 0] = 1.5
    q = replace(p, settlements=funding)
    exposure = np.array([[1., 0.]])
    flat_days = np.array([1])
    pnl = ev.simulate_coin_weights(q, flat_days, exposure, fee=0.)["nav"]
    out["M7"] = {"funded_final": float(pnl[-1]), "expected": .96}
    pnl_batch, _ = ev._simulate_coin_batch(q, flat_days, exposure[:, None, :], fee=0., lag=1, haircut=0.)
    out["M8"] = {"full_nav_max_error": float(np.max(np.abs(pnl - pnl_batch[:, 0]))),
                 "terminal_policy": coin_panel.provenance["final_liquidation_row_policy"]}
    out["m1"] = {p.name: fx._find_unused_imports(p) for p in sorted(audit.HERE.glob("ba2_*.py"))}
    season = reg.get_plugin("ba2_coin_time_seasonality")
    ds = np.arange(100, 410)
    a = season.weights_fn(coin_panel, ds, {**season.default_params, "pattern": "midweek_ls", "trend_win": 0})
    b = season.weights_fn(coin_panel, ds, {**season.default_params, "pattern": "midweek_ls", "trend_win": 60})
    out["m2"] = {"changed_rows": int(np.any(a != b, axis=1).sum())}
    out["m3"] = {"exact": bool(np.array_equal(coin_panel.index_ms, coin_panel.dates.as_unit("ms").asi8))}
    return out


if __name__ == "__main__":
    path = audit.DATA / "sa4_independent_final_20261207.json"

    sys_audit_output = audit.OUTPUT
    audit.OUTPUT = path
    result = reproduce()
    with os.fdopen(create_exclusive_data_file(path), "w") as output:
        json.dump(result, output, indent=2, allow_nan=False)
    audit.OUTPUT = sys_audit_output
