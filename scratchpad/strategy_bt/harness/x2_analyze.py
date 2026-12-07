"""Print X2 candidate tables from trading_data/x2_switch_20261207.json (read only)."""
import json
import os
from pathlib import Path

ROOT = Path(os.environ["TRADING_DATA_DIR"])
DATA = json.loads((ROOT / "x2_switch_20261207.json").read_text())
BENCH = ("BTC", "ALT_EW", "BTC_CASH_50_50")


def key(c):
    return (c["det"], c["window"], c["thr"], c["hold"], c["low"], c["high"])


def rows(pred):
    return [r for r in DATA["cells"] if pred(r["cell"])]


def base(c):
    return c.get("sample") is None and c["cost"] == 1 and c["delay"] == 1


def line(r):
    rec = r["record"]
    b = rec["benchmarks"]
    cagr = rec["metrics"]["cagr"]
    drops = [rec["drop_year"][n][y] for n in BENCH for y in ("2021", "2022")]
    part = {n: rec["regime_metrics"][n] for n in BENCH}
    return (f"{str(key(r['cell'])):58s} exc={rec['excess_vs_benchmark']:+.3f} cagr={cagr or 0:+.3f} "
            f"sh={rec['metrics']['sharpe'] or 0:.2f} mdd={rec['metrics']['mdd'] or 0:.3f} sw={rec['switches']} "
            f"minDrop={min(drops):+.3f} "
            + " ".join(f"{n}:{b[n]['excess_cagr']:+.3f}" for n in BENCH))


if __name__ == "__main__":
    print("summary", json.dumps(DATA["summary"]["static_references_excess"]))
    print("parity", json.dumps(DATA["parity"]))
    print("ledger", json.dumps(DATA["ledger"]), "denominator", DATA["cells_counted_in_denominator"])
    ranked = sorted((r for r in rows(base) if r["cell"]["det"] != "none"),
                    key=lambda r: -r["record"]["excess_vs_benchmark"])
    print("n_positive_base", sum(r["record"]["excess_vs_benchmark"] > 0 for r in ranked), "of", len(ranked))
    print("TOP 12 base:")
    for r in ranked[:12]:
        print(" ", line(r))
    print("STATIC:")
    for r in rows(lambda c: base(c) and c["det"] == "none"):
        print(" ", line(r))
    print("STRESS top 5 base:")
    for r in ranked[:5]:
        for kind in ("cost", "delay"):
            s = rows(lambda c, r=r, kind=kind: c["det"] == r["cell"]["det"] and c["window"] == r["cell"]["window"]
                     and c["thr"] == r["cell"]["thr"] and c["hold"] == r["cell"]["hold"]
                     and c["low"] == r["cell"]["low"] and c["high"] == r["cell"]["high"]
                     and c.get(kind) == (2 if kind == "cost" else 2) and c.get("sample") is None)
            for x in s:
                print(" ", kind, line(x)[:200])
    print("DIAG (symbol halves):")
    for r in rows(lambda c: c.get("sample") is not None):
        print(" ", r["cell"].get("sample"), line(r)[:200])
    print("HALVES top1 time:", json.dumps(ranked[0]["record"]["time_halves_vs_alt"]))
    print("NEIGHBOR:", json.dumps(DATA["summary"]["neighbor_retention"]))
