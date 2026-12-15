"""Z56 read-only replay of TRAIN analyses. No ledger writes or new trials."""
from contextlib import closing
from importlib import import_module
import json
import sqlite3
import sys
from types import FunctionType

from ba5_common import data, digest, encode

PIN = "81368de883d0e8e4a4204a4395756354a974431080c9a8fd1144e10037ff20d8"
LEDGER = "c7740fb156da3647fc4135b94244071d4349101edef1e61b4893f2af6577abde"


def source(z, name):
    return data(f"cache/z{z}_20261214/{name}")


def count():
    from z25_analysis import denominator
    path = source(34, "z34_merge.json")
    n = denominator(path, PIN)
    if json.loads(path.read_bytes())["shared"]["sha256"] != LEDGER or n != 7263586:
        raise ValueError("unexpected shared snapshot")
    return n


class Projection:
    """Keep only fields consumed by the multi-pass analyses under the memory cap."""
    def __init__(self, lane):
        self.lane = lane
        self.windows = {}

    def loads(self, raw):
        row = json.loads(raw)
        if "benchmarks" not in row:
            return row
        refs = {}
        for name, ref in row["benchmarks"].items():
            dates = tuple(ref["dates"])
            refs[sys.intern(name)] = dict(dates=self.windows.setdefault(dates, dates),
                                          excess_cagr=ref["excess_cagr"],
                                          days=ref.get("days"), excess_sharpe=ref.get("excess_sharpe"))
        slim = dict(benchmarks=refs, excess_vs_benchmark=row["excess_vs_benchmark"])
        if self.lane == 31:
            slim.update(metrics=dict(mdd=row["metrics"]["mdd"]), wf_defense=row.get("wf_defense"),
                        hac_intersection_p=row.get("hac_intersection_p"))
        else:
            slim["year_metrics"] = {
                sys.intern(k): dict(excess_by_year=v["excess_by_year"],
                                    without_largest_year=v.get("without_largest_year"))
                for k, v in row["year_metrics"].items()}
            for key in ("paired_btc_daily", "rebalance_decisions", "mean_target_exposure"):
                if key in row:
                    slim[key] = row[key]
        return slim


def projected(fn, lane):
    return FunctionType(fn.__code__, dict(fn.__globals__, json=Projection(lane)),
                        fn.__name__, fn.__defaults__, fn.__closure__)


def replay(z, db, n):
    a = import_module(f"z{z}_analysis")
    if z == 26:
        states, keep = a.process(db)
        return dict(states=states, keep_count=len(keep), top=keep[:3])
    if z in (27, 29):
        result = a.process(db, n)
        return result
    if z == 32:
        return a.process(db)
    if z == 31:
        splits, total, complete = projected(a.load_settings, z)(db)
        return dict(total=total, complete=complete, funnel=a.evaluate_funnel(splits, n))
    _, _, run, _ = a.prepare_job(source(z, f"job_r{z-13}"))
    rows = projected(a.process, z)(db, a.year_adjustment(run))
    keep, _, tapes = rows[-3:]
    stats = a.paired_stats(tapes, n)
    return dict(states=rows[0], keep_count=len(keep), top=keep[:3], representatives=len(tapes),
                statistics=stats, holm_dsr=a.holm_dsr(stats))


def run(z):
    n = count()
    if z == 25:
        from z25_analysis import analyze
        result = analyze(source(z, "job_r12"), source(z, "aws_r12/results"), n)
    else:
        merge = json.loads(source(z, f"z{z}_merge.json").read_bytes())
        expected = merge["denominator"]["cells_counted_in_denominator"]
        if merge["denominator"]["rows"] != {f"r{z-13}.ok": expected}:
            raise ValueError("incomplete merge")
        path = source(z, f"z{z}_merged.sqlite3")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA temp_store=MEMORY")
            if db.execute("SELECT count(*) FROM cells").fetchone()[0] != expected:
                raise ValueError("cell count mismatch")
            result = replay(z, db, n)
    raw = encode(dict(shared_sha256=LEDGER, shared_count=n, lane=z, result=result))
    with data(f"cache/z56_full_{z}_20261215.json").open("xb") as output:
        output.write(raw)
    print(z, digest(raw), flush=True)


if __name__ == "__main__":
    for lane in map(int, sys.argv[1:]):
        if lane not in range(25, 33):
            raise ValueError("unsupported lane")
        run(lane)
