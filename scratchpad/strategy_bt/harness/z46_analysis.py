"""Read-only summary of frozen r46 outputs (stdlib only). Runs no backtest and reads no raw bars."""
import json
import sys
from pathlib import Path

DENOMS = (4327751, 5205418)
EXTRA = 38406  # ledger rows from this run, sensitivity only
ALPHA = .05
MAX_SHARE = .7
UNIVERSE = {0: "BTC", 1: "ETH", 2: "CS4"}
SIGNAL = {0: "continuation", 1: "reversal", 2: "breakout", 3: "volume_z", 4: "buy_pressure"}
GATES = ("holm", "positive", "share", "balanced")


def load(results, phase):
    return json.loads((Path(results) / f"{phase}_frozen.json").read_text())


def index_rows(frozen):
    return {(tuple(r["cell"]), r["part"]): r for r in frozen["rows"]}


def balanced(row, index):
    cell = tuple(row["cell"])
    if cell[1] == 2:
        return all(min(index[cell, part]["excess"]) > 0 for part in (1, 2))
    return index[(cell[0], 1 - cell[1], *cell[2:]), 0]["base"]


def gate_status(row, index, phase):
    """Ordered pass/fail per gate for one part-0 row, mirroring z44_z46_run.adjust."""
    share = phase == "early" or row["max_share"] <= MAX_SHARE
    return dict(holm=row["holm"] <= ALPHA, positive=row["positive"], share=share,
                balanced=balanced(row, index))


def first_fail(status):
    return next((g for g in GATES if not status[g]), "pass")


def summarize(results):
    out = {}
    for phase in ("train", "early"):
        frozen = load(results, phase)
        index = index_rows(frozen)
        full = [r for r in frozen["rows"] if r["part"] == 0]
        status = {tuple(r["cell"]): gate_status(r, index, phase) for r in full}
        counts = {g: sum(s[g] for s in status.values()) for g in GATES}
        recomputed = sum(all(s.values()) for s in status.values())
        stored = sum(r["pass"] for r in full)
        attrition = {"first_fail": {}, "only_fail": {}}
        for s in status.values():
            key = first_fail(s)
            attrition["first_fail"][key] = attrition["first_fail"].get(key, 0) + 1
            failed = [g for g in GATES if not s[g]]
            if len(failed) == 1:
                attrition["only_fail"][failed[0]] = attrition["only_fail"].get(failed[0], 0) + 1
        out[phase] = dict(rows=len(frozen["rows"]), full=len(full), gate_counts=counts,
                          pass_recomputed=recomputed, pass_stored=stored,
                          attrition=attrition, min_p=min(r["p"] for r in full),
                          min_holm=min(r["holm"] for r in full),
                          benchmarks=frozen["benchmarks"], ledger=frozen["ledger"],
                          rows_by_cell={tuple(r["cell"]): r for r in full})
    return out


def family_table(full, key):
    groups = {}
    for r in full:
        groups.setdefault(key(tuple(r["cell"])), []).append(r)
    table = {}
    for name, rows in sorted(groups.items(), key=lambda kv: str(kv[0])):
        best_p = min(rows, key=lambda r: r["p"])
        best_net = max(rows, key=lambda r: r["net"])
        table[str(name)] = dict(n=len(rows), min_p=best_p["p"], min_p_cell=best_p["cell"],
                                min_p_net=best_p["net"], best_net=best_net["net"],
                                best_net_cell=best_net["cell"],
                                n_base=sum(r["base"] for r in rows),
                                median_trades=sorted(r["trades"] for r in rows)[len(rows)//2])
    return table


def cumulative(p):
    return {str(n): min(1., p*n) for n in DENOMS + tuple(n+EXTRA for n in DENOMS)}


def main(results):
    s = summarize(results)
    tr = s["train"]
    rows = tr["rows_by_cell"]
    early_rows = s["early"]["rows_by_cell"]
    top = sorted(rows.values(), key=lambda r: r["net"], reverse=True)[:10]
    report = dict(
        gates=dict(train=tr["gate_counts"], early=s["early"]["gate_counts"],
                   train_attrition=tr["attrition"], early_attrition=s["early"]["attrition"],
                   pass_recomputed=tr["pass_recomputed"], pass_stored=tr["pass_stored"],
                   early_pass_recomputed=s["early"]["pass_recomputed"],
                   early_pass_stored=s["early"]["pass_stored"]),
        min_p=dict(train=tr["min_p"], early=s["early"]["min_p"],
                   min_holm_train=tr["min_holm"], min_holm_early=s["early"]["min_holm"]),
        min_p_cumulative=cumulative(tr["min_p"]),
        benchmarks_train=tr["benchmarks"], benchmarks_early=s["early"]["benchmarks"],
        family_signal_train=family_table(rows.values(), lambda c: SIGNAL[c[2]]),
        family_universe_train=family_table(rows.values(), lambda c: UNIVERSE[c[1]]),
        family_width_train=family_table(rows.values(), lambda c: f"{c[0]}h"),
        top10_train_net=[dict(cell=r["cell"], net=r["net"], p=r["p"], holm=r["holm"],
                              positive=r["positive"], max_share=r["max_share"],
                              trades=r["trades"], funding=r["funding"],
                              early_net=early_rows[tuple(r["cell"])]["net"],
                              early_p=early_rows[tuple(r["cell"])]["p"],
                              early_holm=early_rows[tuple(r["cell"])]["holm"])
                         for r in top],
        ledger=tr["ledger"],
    )
    return report


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1]), indent=1, default=str))
