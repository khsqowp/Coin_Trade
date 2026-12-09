"""Index-decoded K3 TRAIN work with deterministic, atomic Parquet checkpoints."""
from collections import OrderedDict
from dataclasses import asdict, replace
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
import fcntl
from io import BytesIO
import json
import math
from pathlib import Path
import time

import pyarrow as pa
import pyarrow.parquet as pq

from ba5_common import MAX_PART, SCOPE, atomic, data, encode
import k3_pilot as k3
from k3_hash import cell_identity, source_hash, transitive_tree
from rm0_contract import ParamAxis, Scenario
from rm3_registry import Space
from z8_budget import BudgetStop
import z15_modules

SAMPLES = ("full", "time_early", "time_late", "symbol_0", "symbol_1")
ARMS = (("full", 1, 1), ("full", 2, 1), ("full", 1, 2),
        *((sample, 1, 1) for sample in SAMPLES[1:]))
AXES = {"lookback": ParamAxis(5, 60, 5, int), "threshold": ParamAxis(-2., 2., .5, float)}
ALLOWED_AXES = {"lookback": ParamAxis(5, 60, 1, int),
                "threshold": ParamAxis(-2., 2., .05, float), "top_k": ParamAxis(1, 10, 1, int)}
SCHEMA = pa.schema([
    ("ordinal", pa.int64()), ("cell_id", pa.string()), ("v2", pa.string()),
    ("data_hash", pa.string()), ("cell", pa.string()), ("status", pa.string()),
    ("evidence", pa.string()), ("error", pa.string()), ("denominator", pa.bool_()),
    ("scope", pa.string()), ("market", pa.string()), ("versions", pa.string()),
])


def checked_space(axes):
    if not AXES.keys() <= axes.keys() <= ALLOWED_AXES.keys():
        raise ValueError("unknown or missing K3 grid axis")
    for name, axis in axes.items():
        allowed = ALLOWED_AXES[name]
        if (axis.active_if or not allowed.accepts(axis.min) or not allowed.accepts(axis.max)
                or Decimal(str(axis.step)) % Decimal(str(allowed.step)) != 0):
            raise ValueError(f"{name} must be a subset of the declared K2 axis")
    return Space(axes)


def tree_factory(market, refined=False):
    if refined:
        return z15_modules.tree_factory(market)
    base = k3.tree_factory(market)

    def tree(cell):
        root = base(cell)
        if "top_k" in cell:
            root = replace(root, params={**root.params, "k": cell["top_k"]})
        return root

    return tree


class Grid:
    def __init__(self, market, count, group_size=16, *, axes=None, arms=ARMS, expansion=None):
        if market not in k3.MODULES:
            raise ValueError("unsupported K3 market")
        self.market = market
        self.space = checked_space(AXES if axes is None else axes)
        names = sorted(k3.MODULES[market])
        self.modules = (tuple(names), *((name,) for name in names), ())
        self.arms = tuple(tuple(arm) for arm in arms)
        if (not self.arms or len(set(self.arms)) != len(self.arms)
                or any(arm not in ARMS for arm in self.arms)):
            raise ValueError("invalid diagnostic arms")
        self.plan = None
        if expansion is not None:
            if set(expansion) != {"precision_cells", "expansion_cells"} or self.space.declaration() != Space(AXES).declaration():
                raise ValueError("invalid r3 grid extension")
            if self.arms != ARMS:
                raise ValueError("r3 requires all seven scenarios")
            self.plan = z15_modules.Plan(market, **expansion, arms=self.arms)
        capacity = (self.plan.fine_cells + self.plan.broad_cells if self.plan else
                    self.space.total * len(self.arms) * len(self.modules))
        if (type(count) is not int or not 1 <= count <= capacity
                or self.plan is not None and count != capacity
                or type(group_size) is not int or group_size < 1):
            raise ValueError("invalid grid dimensions")
        self.total, self.group_size = count, group_size
        self.groups = -(-count // group_size)

    def cell(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("ordinal outside grid")
        if self.plan:
            params, arm = self.plan.cell(ordinal, self.modules)
            sample, cost, delay = self.arms[arm]
            return dict(params, sample=sample, cost=cost, delay=delay)
        point, arm = divmod(ordinal, len(self.arms))
        module, param = divmod(point, self.space.total)
        sample, cost, delay = self.arms[arm]
        return dict(self.space.params_at(param), modules=list(self.modules[module]),
                    sample=sample, cost=cost, delay=delay)

    def ordinals(self, group):
        if type(group) is not int or not 0 <= group < self.groups:
            raise IndexError("group outside grid")
        return range(group * self.group_size, min(self.total, (group + 1) * self.group_size))

    def groups_for(self, index, shards):
        if type(index) is not int or type(shards) is not int or not 0 <= index < shards:
            raise ValueError("invalid shard")
        return range(index, self.groups, shards)


class Run:
    def __init__(self, grid, evaluator, versions, fingerprints, budget):
        self.grid, self.evaluate, self.versions = grid, evaluator, versions
        self.fingerprints, self.budget = fingerprints, budget
        self.hashes = {}
        self.identity_tree = lru_cache(maxsize=32)(self._identity_tree) if grid.plan else None
        self.version_bytes = encode(asdict(versions)).decode()
        extension = {"r3": grid.plan.declaration()} if grid.plan else {}
        self.batch = sha256(encode(dict(interface="z8/v1", market=grid.market,
            axes=grid.space.declaration(), arms=grid.arms, modules=grid.modules,
            count=grid.total, group_size=grid.group_size, versions=asdict(versions),
            data=fingerprints, **extension))).hexdigest()
        self.schema = SCHEMA.with_metadata({b"z8_batch": self.batch.encode()})

    def _identity_tree(self, key):
        return transitive_tree(self.evaluate.tree_for(json.loads(key)), k3.ROOT, self.hashes)

    def expected(self, ordinal):
        cell = self.grid.cell(ordinal)
        fingerprint = self.fingerprints[cell["sample"]]
        scenario = Scenario(self.versions.cost.name, cell["cost"], cell["delay"])
        if self.identity_tree:
            from rm3_registry import identify
            key = encode({key: value for key, value in cell.items()
                          if key not in ("sample", "cost", "delay")})
            identity = identify(self.identity_tree(key), fingerprint, scenario, self.versions)
        else:
            identity = cell_identity(self.evaluate.tree_for(cell), k3.ROOT, fingerprint,
                                     scenario, self.versions, self.hashes)
        return dict(ordinal=ordinal, cell_id=identity.v21, v2=identity.v2,
                    data_hash=fingerprint, cell=encode(cell).decode(), denominator=True,
                    scope=SCOPE, market=self.grid.market, versions=self.version_bytes)

    def part(self, group):
        return f"z8_{self.grid.market}_{group:08d}.parquet"

    def decode(self, blob, group):
        if len(blob) > MAX_PART:
            raise ValueError("oversize Z8 part")
        parquet = pq.ParquetFile(BytesIO(blob))
        if parquet.metadata.num_rows != len(self.grid.ordinals(group)):
            raise ValueError("Z8 checkpoint row count mismatch")
        table = parquet.read(use_threads=False)
        expected = self.grid.ordinals(group)
        if not table.schema.equals(self.schema, check_metadata=True) or len(table) != len(expected):
            raise ValueError("Z8 checkpoint schema, plan or length mismatch")
        rows = table.to_pylist()
        for ordinal, row in zip(expected, rows, strict=True):
            if any(row[key] != value for key, value in self.expected(ordinal).items()):
                raise ValueError("Z8 checkpoint identity or ordinal mismatch")
            if row["status"] == "ok" and row["error"] is None:
                score = json.loads(row["evidence"] or "null")
                excess = score.get("excess_vs_benchmark") if isinstance(score, dict) else None
                if type(excess) not in (int, float) or not math.isfinite(excess):
                    raise ValueError("invalid Z8 evidence")
            elif row["status"] != "failed" or row["evidence"] is not None or not row["error"]:
                raise ValueError("invalid Z8 outcome")
        return rows

    def evaluate_group(self, group, timing=None):
        rows = []
        for ordinal in self.grid.ordinals(group):
            self.budget.check()
            started = time.process_time() if timing is not None else 0
            row = self.expected(ordinal)
            cell = json.loads(row["cell"])
            try:
                evidence = self.evaluate(cell)
                score = {key: value for key, value in evidence.items() if key not in ("nav", "dates")}
                if not math.isfinite(score["excess_vs_benchmark"]):
                    raise ArithmeticError("nonfinite benchmark-relative score")
                row.update(status="ok", evidence=encode(score).decode(), error=None)
            except BudgetStop:
                raise
            except (ValueError, ArithmeticError) as exc:
                row.update(status="failed", evidence=None, error=type(exc).__name__)
            if timing is not None:
                kind = "expansion" if "combination" in cell else "precision"
                stat = timing.setdefault(kind, {"cells": 0, "cpu_seconds": 0.})
                stat["cells"] += 1
                stat["cpu_seconds"] += time.process_time() - started
            rows.append(row)
        stream = BytesIO()
        pq.write_table(pa.Table.from_pylist(rows, schema=self.schema), stream, compression="zstd")
        return stream.getvalue()

    def shard(self, output, index, shards, *, store=None):
        self.budget.check()
        output = data(output)
        output.mkdir(parents=True, exist_ok=True)
        keys = set(store.keys("results/")) if store is not None else set()
        evaluated = 0
        for group in self.grid.groups_for(index, shards):
            self.budget.check()
            name = self.part(group)
            key = "results/" + name
            target = data(output / name)
            lock = data(target.with_suffix(".lock"))
            with lock.open("a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                evaluated += self.checkpoint(group, target, store, key, keys)
        return evaluated

    def checkpoint(self, group, target, store, key, keys):
        if key in keys:
            self.decode(store.get(key, MAX_PART), group)
            return 0
        if target.exists():
            with target.open("rb") as handle:
                blob = handle.read(MAX_PART + 1)
            self.decode(blob, group)
            evaluated = 0
        else:
            blob = self.evaluate_group(group)
            self.budget.check()
            atomic(target, blob)
            evaluated = len(self.grid.ordinals(group))
        if store is not None:
            self.budget.check()
            store.put(key, blob, exclusive=True)
        return evaluated


def local_inputs(market):
    panels, _, _ = k3.data_for(market)
    benches, labels, primary = k3.references(market)
    return panels, benches, labels, primary


class ViewCache(OrderedDict):
    """Bound expanded K2 history by one panel-length of views."""

    def __init__(self, limit):
        super().__init__()
        self.limit = limit

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        if len(self) > self.limit:
            self.popitem(last=False)


def load_run(grid, budget, *, collecting=False, inputs=None):
    data(".")
    budget.check(collecting=collecting)
    market = grid.market
    panels, benches, labels, primary = local_inputs(market) if inputs is None else inputs
    refined = grid.plan is not None or any(
        name in AXES and any(not AXES[name].accepts(value) for value in axis.values())
        for name, axis in grid.space.axes)
    if refined:
        for panel, views in panels.values():
            views.cache = ViewCache(len(panel.dates))
    evaluator = k3.Evaluator(market, panels, benches, labels, primary, tree_factory(market, refined),
                             k3.FEES[market], start=253 if market == "us" else 0)
    fingerprints = {}
    for sample in SAMPLES:
        panel, views, start, stop = evaluator.segment({"sample": sample})
        fingerprints[sample] = k3.fingerprint(panel, views, benches, start, stop)
    versions = k3.versions_for(market)
    validation_name, validation_hash = "z8-k3-train/v1", versions.validation.version
    if refined:
        axes = grid.plan.declaration() if grid.plan else grid.space.declaration()
        for key in ("precision_cells", "expansion_cells"):
            axes.pop(key, None)
        validation_name = "z15-k3-train/axes-sha256:" + sha256(encode(axes)).hexdigest()
        validation_hash = source_hash(Path(z15_modules.__file__), k3.ROOT)
    versions = replace(versions, validation=replace(
        versions.validation, name=validation_name, version=validation_hash))
    return Run(grid, evaluator, versions, fingerprints, budget)
