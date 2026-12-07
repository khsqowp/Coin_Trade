"""Y3 self tests and mutation tests. Synthetic evaluators only; no market data.

Run: TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B y3_test.py
Each invariant must pass on the real code and fail (raise) under every planted mutant.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "orderblock_loop"))

import y3_axes as ax  # noqa: E402
import y3_batch as bt  # noqa: E402
from research_paths import require_trading_data_dir  # noqa: E402
from rm0_contract import ParamAxis  # noqa: E402
from rm3_registry import Space  # noqa: E402
from s1_search import Recorder, cell_id  # noqa: E402

EVAL_ID = "ridge-v1"
RIDGE = {"mode": ParamAxis(0, 1, 1, int),
         "width": ParamAxis(10, 50, 10, int, active_if=(("mode", 1),)),
         "thr": ParamAxis(-1., 1., 0.1, float, active_if=(("mode", 1),)),
         "base": ParamAxis(0., 1., 0.25, float)}
NESTED = {"a": ParamAxis(0, 2, 1, int), "b": ParamAxis(0, 2, 1, int, active_if=(("a", 1),)),
          "c": ParamAxis(0, 2, 1, int, active_if=(("b", 1),)), "d": ParamAxis(0., 1., .5, float),
          "e": ParamAxis(False, True, 1, bool, active_if=(("a", 2),))}
SCENARIOS = ((1, 1), (2, 2), (1, 2))


def ridge_factory(fail_below=None, kill_after=None):
    """Planted wide conditional ridge at thr=0.3 under mode=1. mode=0 is flat negative."""
    state = {"n": 0}

    def evaluate(cell):
        state["n"] += 1
        if kill_after is not None and state["n"] >= kill_after:
            os._exit(17)
        if fail_below is not None and cell.get("thr", 0) < fail_below:
            raise ValueError("planted failure")
        if cell["mode"] == 0:
            return {"excess_vs_benchmark": -1.0}
        excess = 1.0 - abs(cell["thr"] - 0.3) - 0.01 * abs(cell["width"] - 30) + 0.1 * cell["base"]
        return {"excess_vs_benchmark": excess - (0.2 if cell.get("cost", 1) == 2 else 0.0)}
    return evaluate


def make_grid():
    return bt.Grid(RIDGE, SCENARIOS, group_size=16)


def scratch():
    base = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR")) / "y3_tests"
    base.mkdir(exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="run_", dir=base))


def identity(grid):
    return grid.identity(EVAL_ID)


def capturing(evaluate, sink):
    def wrapped(cell):
        sink.append(dict(cell))
        return evaluate(cell)
    return wrapped


# ---- axes invariants --------------------------------------------------------------------

def check_axes_counts():
    for axes in (RIDGE, NESTED, {"x": ParamAxis(0, 4, 2, int)}):
        assert ax.enumerated_count(axes) == Space(axes).total, "enumerated count differs from Space"
    assert ax.space_total(RIDGE) == 5 + 5 * 21 * 5, "RIDGE count"


def check_inactive_absent():
    cells = []
    rec = Recorder(capturing(ridge_factory(), cells))
    ax.staged_search(RIDGE, rec, divisors=(1, 10))
    assert cells, "no cells evaluated"
    for cell in cells:
        expect = {"mode", "base"} | ({"width", "thr"} if cell["mode"] == 1 else set())
        assert set(cell) == expect, f"inactive key present: {sorted(cell)}"


def check_planted_ridge():
    staged = ax.staged_search(RIDGE, Recorder(ridge_factory()), divisors=(1, 10))
    assert staged["final_plateaus"], "planted conditional ridge not found"
    assert all(p["params"]["mode"] == 1 for p in staged["final_plateaus"]), "plateau in dead gate"
    best = max(staged["final_plateaus"], key=lambda p: p["excess"])["params"]
    assert abs(best["thr"] - 0.3) <= 0.011, f"ridge centre off: {best}"
    full = ax.full_enumeration(RIDGE, Recorder(ridge_factory()))
    assert full["plateaus"] and all(p["params"]["mode"] == 1 for p in full["plateaus"])
    try:
        from s1_search import staged_search
        staged_search(RIDGE, Recorder(ridge_factory()))
        raise AssertionError("S1 must still refuse conditional axes")
    except NotImplementedError:
        pass


def check_refinement():
    assert ax.refined_axis(ParamAxis(10, 50, 15, int), 10).step == 15, "non-divisible int refined"
    assert ax.refined_axis(ParamAxis(10, 50, 20, int), 10).step == 2, "int 20 / 10 must give step 2"
    assert ax.refined_axis(ParamAxis(10, 50, 20, int), 4).step == 5, "int step 5 expected"
    declared = ParamAxis(0., 1., 1., float)
    assert ax.refined_axis(declared, 10).step == 0.1, "float 1 / 10 must give 0.1"
    assert ax.refined_axis(ParamAxis(0., 1., 1., float), 100).step == 0.01
    assert len(list(ax.refined_axis(ParamAxis(0., 1., 1., float), 100).values())) == 101
    cells = []
    ax.staged_search(RIDGE, Recorder(capturing(ridge_factory(), cells)), divisors=(1, 10))
    assert {c["mode"] for c in cells} <= {0, 1}, "gate left its declared lattice"


def check_divisors_refused():
    for bad in ((1, 3, 4), (1, 5, 10, 10), (2,)):
        try:
            ax.staged_search(RIDGE, Recorder(ridge_factory()), divisors=bad)
            raise AssertionError(f"accepted divisors {bad}")
        except ValueError:
            pass


# ---- batch invariants -------------------------------------------------------------------

def check_bijection():
    grid = bt.Grid(RIDGE, SCENARIOS, group_size=64)
    ids = [cell_id(grid.cell(o)) for o in range(grid.total)]
    assert len(set(ids)) == grid.total == Space(RIDGE).total * len(SCENARIOS), "grid not bijective"
    assert grid.cell(0) == {**Space(RIDGE).params_at(0), "cost": 1, "delay": 1}


def check_shard_equivalence():
    grid, ident = make_grid(), None
    ident = identity(grid)
    a, b = scratch(), scratch()
    bt.run_shard(grid, (ridge_factory, ()), a, 0, 1, ident, workers=2)
    for i in range(4):
        bt.run_shard(grid, (ridge_factory, ()), b, i, 4, ident, workers=2)
    ma, mb = bt.merge(grid, a, ident), bt.merge(grid, b, ident)
    assert ma["sha256"] == mb["sha256"], "single and 4-shard ledgers differ"
    assert ma["rows"] == grid.total and ma["ok"] + ma["failed"] == grid.total
    shutil.rmtree(a), shutil.rmtree(b)


def check_resume_no_rewrite():
    grid = make_grid()
    ident = identity(grid)
    root = scratch()
    first = bt.run_shard(grid, (ridge_factory, ()), root, 0, 1, ident, workers=2)
    assert first["written"] == grid.groups, "first run must write every group"
    before = {p.name: p.read_bytes() for p in (root / "parts").glob("*.parquet")}
    second = bt.run_shard(grid, (ridge_factory, ()), root, 0, 1, ident, workers=2)
    assert second["written"] == 0 and second["evaluated"] == 0, f"finished parts rewritten: {second}"
    after = {p.name: p.read_bytes() for p in (root / "parts").glob("*.parquet")}
    assert before == after, "finished part bytes changed on resume"
    shutil.rmtree(root)


def check_retry_failed():
    grid = make_grid()
    ident = identity(grid)
    root = scratch()
    bt.run_shard(grid, (ridge_factory, (-0.5,)), root, 0, 1, ident, workers=2)
    failed = bt.merge(grid, root, ident)["failed"]
    assert failed > 0, "planted failures missing"
    again = bt.run_shard(grid, (ridge_factory, ()), root, 0, 1, ident, workers=2)
    assert again["evaluated"] == 0, "retry without flag re-evaluated"
    retry = bt.run_shard(grid, (ridge_factory, ()), root, 0, 1, ident, workers=2, retry_failed=True)
    assert retry["evaluated"] == failed, "retry did not target exactly the failed cells"
    assert bt.merge(grid, root, ident)["failed"] == 0, "retry left failures"
    shutil.rmtree(root)


def check_kill_and_resume():
    grid = make_grid()
    ident = identity(grid)
    ref, root = scratch(), scratch()
    bt.run_shard(grid, (ridge_factory, ()), ref, 0, 1, ident, workers=2)
    expected = bt.merge(grid, ref, ident)["sha256"]
    env = dict(os.environ)
    child = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--kill-child",
                            str(root), "40"], env=env, capture_output=True, timeout=600)
    assert child.returncode != 0, "child was not killed"
    done = len(list((root / "parts").glob("y3_part_*.parquet")))
    assert 0 < done < grid.groups, f"kill did not interrupt mid-run (parts={done})"
    bt.run_shard(grid, (ridge_factory, ()), root, 0, 1, ident, workers=3)
    assert bt.merge(grid, root, ident)["sha256"] == expected, "resumed ledger differs"
    shutil.rmtree(ref), shutil.rmtree(root)


CHECKS = [check_axes_counts, check_inactive_absent, check_planted_ridge, check_refinement,
          check_divisors_refused, check_bijection, check_shard_equivalence,
          check_resume_no_rewrite, check_retry_failed, check_kill_and_resume]


# ---- mutants: each must make its invariant raise ----------------------------------------

def _drop_one(orig):
    def write(out, group, rows, ident):
        orig(out, group, [r for r in rows if r["ordinal"] != 3], ident)
    return write


def _duplicate_one(orig):
    def write(out, group, rows, ident):
        orig(out, group, rows + rows[:1], ident)
    return write


def _shuffled(orig):
    def read(grid, out, group, ident):
        rows = orig(grid, out, group, ident)
        return None if rows is None else list(reversed(rows))
    return read


def _forget_finished(orig):
    def read(grid, out, group, ident):
        return None  # treats every finished part as absent, forcing a rewrite
    return read


def _ignore_active(orig):
    return lambda ordered, free, gate: list(free)


def _round_int_refine(orig):
    def refine(axis, divisor):
        if axis.dtype is int and divisor != 1:
            return replace(axis, step=max(1, axis.step // divisor))
        return orig(axis, divisor)
    return refine


def _count_plus_one(orig):
    return lambda axes: orig(axes) + 1


MUTANTS = [
    ("dropped_cell", bt, "write_part", _drop_one, check_shard_equivalence),
    ("duplicate_cell", bt, "write_part", _duplicate_one, check_shard_equivalence),
    ("nondeterministic_order", bt, "read_part", _shuffled, check_shard_equivalence),
    ("resume_rewrites_finished", bt, "read_part", _forget_finished, check_resume_no_rewrite),
    ("ignore_active_guard", ax, "_active_free", _ignore_active, check_inactive_absent),
    ("int_refine_rounds", ax, "refined_axis", _round_int_refine, check_refinement),
    ("count_off_by_one", ax, "enumerated_count", _count_plus_one, check_axes_counts),
]


def run_mutants():
    survivors = []
    for name, module, attr, make, check in MUTANTS:
        with mock.patch.object(module, attr, make(getattr(module, attr))):
            try:
                check()
            except Exception as exc:  # any raise means the planted defect was detected
                print(f"MUTANT {name}: detected by {check.__name__} ({type(exc).__name__})")
                continue
        survivors.append(name)
    return survivors


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--kill-child":
        bt.run_shard(make_grid(), (ridge_factory, (None, int(sys.argv[3]))), Path(sys.argv[2]),
                     0, 1, identity(make_grid()), workers=3)
        return
    for check in CHECKS:
        check()
        print(f"OK {check.__name__}")
    survivors = run_mutants()
    assert not survivors, f"undetected mutants: {survivors}"
    print(f"{len(CHECKS)} invariants OK, {len(MUTANTS)}/{len(MUTANTS)} mutants detected")


if __name__ == "__main__":
    main()
