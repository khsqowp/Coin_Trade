"""Z64 backward-transfer run: one frozen TRAIN fit, applied forward-only to B then A (no A/B labels used)."""
import json
import os
from itertools import product
from pathlib import Path

import numpy as np

from ba2_eval import holm_adjust
from z33_signal_ic import cross_section
from z37_portfolio import symbol_groups
from z43_model import HORIZONS, outcomes
from z43_portfolio import targets, window
from z64_data import sample
from z64_model import GRID, features, fit
from z64_portfolio import account, reference_logs, stats

FAMILY = tuple(product(GRID, HORIZONS, ("long", "spread"), (6, 12)))
DENOMINATORS = (4_327_751, 5_205_418)
PURGE, MAX_H = 5, max(HORIZONS)
MIN_NAMES = 10
OUT = Path(os.environ["TRADING_DATA_DIR"]) / "cache/z64_20261215"


def fit_frozen(source, panel, spot):
    """Ridge 100 and GBM 24 fitted once on all TRAIN labels whose 7d label ends >= PURGE days before end."""
    values, ready = features(source, panel, spot)
    ranks, _ = outcomes(panel, ready)
    end = len(ready) - PURGE - MAX_H
    return {kind: fit(values[:end], ranks[:end], kind, param) for kind, param in GRID.items()}, end


def scores_of(models, source, panel, spot):
    values, ready = features(source, panel, spot)
    ranks, raw = outcomes(panel, ready)
    scores = {k: np.where(ready[..., None], m.predict(values), np.nan) for k, m in models.items()}
    return scores, ready, raw


def evaluate(models, source, panel, spot):
    scores, ready, raw = scores_of(models, source, panel, spot)
    size = len(ready)
    start = int(np.flatnonzero(ready.sum(axis=1) >= MIN_NAMES)[0])
    wp = window(panel, start, size)
    years = wp.dates[1:].year.to_numpy().copy()
    years[-1] = wp.dates[-2].year  # synthetic liquidation row keeps the last calendar year
    groups = symbol_groups(panel.symbols)
    groups["delay"] = groups["full"]
    table = {}
    for group in ("full", "symbol_0", "symbol_1", "delay"):
        allowed, delay = groups[group], (2 if group == "delay" else 1)
        costs = (6,) if group == "delay" else (6, 12)
        refs = {c: reference_logs(panel, spot, allowed, start, size, c, delay) for c in costs}
        for cell in FAMILY:
            model, horizon, rule, cost = cell
            if cost not in refs:
                continue
            j = HORIZONS.index(horizon)
            tape = targets(panel, scores[model][..., j], allowed, start, size, horizon, rule)
            logs, mdd, extra = account(wp, tape, cost, delay)
            st = stats(logs, refs[cost], years, mdd)
            ic = cross_section(np.where(allowed, scores[model][start:, :, j], np.nan),
                               raw[start:, :, j])[0]
            valid = np.isfinite(ic)
            st.update(ic=float(ic[valid].mean()) if valid.any() else None, ic_days=int(valid.sum()),
                      start=str(panel.dates[start].date()), extra=extra)
            table[(group, cell)] = st
    return table, dict(start=str(panel.dates[start].date()), end=str(panel.dates[size-1].date()))


def cell_ok(table, cell):
    """All per-window conditions except the Holm and cumulative gates."""
    full = table[("full", cell)]
    partner = (cell[0], cell[1], cell[2], 12 if cell[3] == 6 else 6)
    pos = lambda d: all(x > 0 for x in d.values())  # noqa: E731
    return dict(
        full=full["net"] > 0 and pos(full["excess"]) and full["mdd"] > -.5,
        halves=all(pos(h) for h in full["halves"]),
        leave_best_year_out=pos(full["leave_best_year_out"]),
        symbol_halves=all(pos(table[(g, cell)]["excess"]) for g in ("symbol_0", "symbol_1")),
        delay=pos(table[("delay", (cell[0], cell[1], cell[2], 6))]["excess"]),  # 6bp delay stress
        other_cost=table[("full", partner)]["net"] > 0 and pos(table[("full", partner)]["excess"]),
    )


def judge(early, late):
    decisions = []
    holm = {}
    for name, table in (("early", early), ("pre2020", late)):
        p = [table[("full", cell)]["p"] for cell in FAMILY]
        holm[name] = holm_adjust(p, len(FAMILY))
    for i, cell in enumerate(FAMILY):
        checks = {name: cell_ok(table, cell) for name, table in (("early", early), ("pre2020", late))}
        p = max(early[("full", cell)]["p"], late[("full", cell)]["p"])
        cumulative = [min(1., p * d) for d in DENOMINATORS]
        passed = (all(all(c.values()) for c in checks.values())
                  and holm["early"][i] <= .05 and holm["pre2020"][i] <= .05 and max(cumulative) <= .05)
        decisions.append(dict(cell=cell, checks=checks, holm_early=holm["early"][i],
                              holm_pre2020=holm["pre2020"][i], cumulative=cumulative, passed=bool(passed)))
    return decisions


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    tsource, tpanel, tspot, taudit = sample("train")
    models, end = fit_frozen(tsource, tpanel, tspot)
    train_scores, train_ready, train_raw = scores_of(models, tsource, tpanel, tspot)
    insample_ic = {}
    for name, sc in train_scores.items():
        for j, h in enumerate(HORIZONS):
            ic = [cross_section(sc[t:t+1, :, j], train_raw[t:t+1, :, j])[0][0] for t in range(len(sc))]
            ic = [x for x in ic if np.isfinite(x)]
            insample_ic[f"{name}_{h}d"] = float(np.mean(ic)) if ic else None
    summary = dict(frozen=GRID, fit_end_index=int(end), train_audit=taudit, train_insample_ic=insample_ic)
    results, windows = {}, {}
    for name in ("early", "pre2020"):
        source, panel, spot, audit = sample(name)
        results[name], windows[name] = evaluate(models, source, panel, spot)
        windows[name].update(audit=audit)
    decisions = judge(results["early"], results["pre2020"])
    def serial(table):
        return [dict(group=g, cell=list(c), result=v) for (g, c), v in table.items()]
    summary.update(windows=windows, early=serial(results["early"]), pre2020=serial(results["pre2020"]),
                   decisions=decisions, g_pass=0)
    (OUT / "result.json").write_text(json.dumps(summary, default=str, indent=1, ensure_ascii=False))
    print("cells", len(FAMILY), "passed", sum(d["passed"] for d in decisions), "g_pass", 0)


if __name__ == "__main__":
    main()
