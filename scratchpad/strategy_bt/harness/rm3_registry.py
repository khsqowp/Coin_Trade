"""Sparse exploration inventory. Planning and replay never admit research trials."""
from collections import Counter
from dataclasses import asdict, dataclass
from decimal import Decimal
from enum import Enum
from fractions import Fraction
from functools import cache
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from rm0_contract import ParamAxis, _ordered_axes, _require_hash, compute_cell_id

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orderblock_loop"))
from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                            require_within_trading_data)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class AxisIndex:
    """Index a finite progression without allocating its values."""

    def __init__(self, axis, special):
        self.axis = axis
        self.start = Fraction(str(int(axis.min) if axis.dtype is bool else axis.min))
        stop = Fraction(str(int(axis.max) if axis.dtype is bool else axis.max))
        self.step = Fraction(str(axis.step))
        self.size = (stop - self.start) // self.step + 1
        if axis.dtype is float and self.size > 1:
            scale = min(Decimal(str(value)).normalize().as_tuple().exponent
                        for value in (axis.min, axis.step))
            units = max(abs(self.start), abs(self.start + (self.size - 1) * self.step))
            if units / (Fraction(10) ** scale) >= 10**15:
                raise ValueError("float axis exceeds the supported decimal precision")
        self.special = tuple(sorted({self.raw(value) for value in special}))
        self.skip = tuple(sorted(set(self.special) | {
            self.raw(value) for value in axis.constraints
            if axis.min <= value <= axis.max and self.raw(value) is not None
        }))
        self.generic = self.size - len(self.skip)

    def raw(self, value):
        number = int(value) if self.axis.dtype is bool else value
        index = (Fraction(str(number)) - self.start) / self.step
        return int(index) if index.denominator == 1 else None

    def value(self, index):
        value = self.axis.dtype(self.start + index * self.step)
        if not self.axis.accepts(value):
            raise ValueError("axis point exceeds dtype precision")
        return 0.0 if self.axis.dtype is float and value == 0 else value

    def generic_raw(self, index):
        for excluded in self.skip:
            if excluded > index:
                break
            index += 1
        return index


class Space:
    """Arithmetic count and ordinal decoding for RM0's conditional axes."""

    def __init__(self, axes):
        self.axes = tuple(_ordered_axes(axes).items())
        self.relevant = tuple(
            {key for _, axis in self.axes[i:] for key, _ in axis.active_if}
            for i in range(len(self.axes) + 1)
        )
        self.indexes = tuple(AxisIndex(axis, [
            value for _, child in self.axes for key, value in child.active_if if key == name
        ]) for name, axis in self.axes)
        self._count = cache(self._count_suffix)

    def _branches(self, index, selected):
        name, axis = self.axes[index]
        retained = {key: value for key, value in selected
                    if key in self.relevant[index + 1]}
        if not axis.active(dict(selected)):
            yield None, 1, tuple(retained.items())
            return
        grid = self.indexes[index]
        for raw in grid.special:
            value = grid.value(raw)
            yield raw, 1, tuple({**retained, name: value}.items())
        if grid.generic:
            yield -1, grid.generic, tuple(retained.items())

    def _count_suffix(self, index, selected):
        if index == len(self.axes):
            return 1
        return sum(width * self._count(index + 1, child)
                   for _, width, child in self._branches(index, selected))

    @property
    def total(self):
        return self._count(0, ())

    def params_at(self, ordinal):
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise IndexError("cell ordinal outside declared space")
        params, selected = {}, ()
        for index, (name, _) in enumerate(self.axes):
            for raw, width, child in self._branches(index, selected):
                block = self._count(index + 1, child)
                if ordinal >= width * block:
                    ordinal -= width * block
                    continue
                offset, ordinal = divmod(ordinal, block)
                grid = self.indexes[index]
                if raw is not None:
                    params[name] = grid.value(grid.generic_raw(offset) if raw == -1 else raw)
                selected = child
                break
        return params

    def declaration(self):
        return {name: {**asdict(axis), "dtype": axis.dtype.__name__}
                for name, axis in self.axes}

    @classmethod
    def restore(cls, declaration):
        types = {"bool": bool, "int": int, "float": float}
        return cls({name: ParamAxis(**(axis | {"dtype": types[axis["dtype"]]}))
                    for name, axis in declaration.items()})


class State(str, Enum):
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    VALID_CANDIDATE = "VALID_CANDIDATE"
    UNEXPLORED = "UNEXPLORED"
    EXCLUDED = "EXCLUDED"
    DATA_INSUFFICIENT = "DATA_INSUFFICIENT"
    STALE = "STALE"


@dataclass(frozen=True)
class Component:
    name: str
    version: str

    def __post_init__(self):
        if any(not isinstance(value, str) or not value.strip()
               for value in (self.name, self.version)):
            raise ValueError("component name and version are required")


@dataclass(frozen=True)
class Versions:
    kernel: Component
    benchmark: Component
    cost: Component
    validation: Component

    def __post_init__(self):
        if any(not isinstance(value, Component) for value in vars(self).values()):
            raise TypeError("declare named, versioned components")


@dataclass(frozen=True)
class Identity:
    v2: str
    versions: Versions

    def __post_init__(self):
        _require_hash(self.v2)
        if not isinstance(self.versions, Versions):
            raise TypeError("versions are required")

    @property
    def v21(self):
        payload = {"schema": "rmsre/v2.1", "v2": self.v2, "versions": asdict(self.versions)}
        return sha256(canonical(payload).encode()).hexdigest()

    @classmethod
    def restore(cls, payload):
        versions = Versions(**{role: Component(**item)
                               for role, item in payload["versions"].items()})
        return cls(payload["v2"], versions)


def identify(tree, data_hash, scenario, versions):
    return Identity(compute_cell_id(tree, data_hash, scenario), versions)


@dataclass(frozen=True)
class Result:
    identity: Identity
    state: State

    def __post_init__(self):
        if not isinstance(self.identity, Identity) or not isinstance(self.state, State):
            raise TypeError("expected identity and exploration state")
        if self.state is State.UNEXPLORED:
            raise ValueError("unexplored cells have no result")


class Registry:
    """Single-writer catalog. Each named space is a declared experiment scope."""

    def __init__(self):
        self.spaces = {}
        self.results = {}
        self.claims = {}
        self.positions = {}

    def declare(self, name, space):
        if not name or name in self.spaces:
            raise ValueError("unique space name required")
        self.spaces[name] = space
        self.results[name] = {}
        self.claims[name] = {}

    def record(self, name, ordinal, result):
        self.spaces[name].params_at(ordinal)
        key = result.identity.v21
        position = self.positions.get(key, (name, ordinal))
        if position != (name, ordinal):
            raise ValueError("duplicate experiment identity")
        reserved = self.claims[name].get(ordinal)
        if reserved is not None and reserved != result.identity:
            raise ValueError("result differs from the reserved identity")
        prior = self.results[name].get(ordinal)
        if prior is not None and prior != result:
            raise ValueError("ordinal already has a different result")
        self.positions[key] = position
        self.results[name][ordinal] = result
        self.claims[name].pop(ordinal, None)

    def next_range(self, name, limit):
        """Claim a half-open ordinal range. Replay restores outstanding claims."""
        if type(limit) is not int or limit < 1:
            raise ValueError("limit must be a positive integer")
        stop = self.spaces[name].total
        start = 0
        for ordinal in sorted(self.results[name].keys() | self.claims[name].keys()):
            if ordinal > start:
                stop = ordinal
                break
            start = ordinal + 1
        end = min(stop, start + limit)
        if start == end:
            return None
        self.claims[name].update(dict.fromkeys(range(start, end)))
        return start, end

    def bind_claim(self, name, ordinal, identity):
        """Bind the canonical ID before dispatch, rejecting overlaps across spaces."""
        current = self.claims[name][ordinal]
        position = (name, ordinal)
        prior = self.positions.get(identity.v21, position)
        if prior != position or (current is not None and current != identity):
            raise ValueError("duplicate or changed claim identity")
        self.positions[identity.v21] = position
        self.claims[name][ordinal] = identity

    def release(self, name, ordinal):
        identity = self.claims[name].pop(ordinal)
        if identity is not None:
            del self.positions[identity.v21]

    def summary(self, name):
        counts = dict.fromkeys((state.value for state in State), 0)
        results = self.results[name]
        total = self.spaces[name].total
        counts.update(Counter(result.state.value for result in results.values()))
        counts[State.UNEXPLORED.value] = total - len(results)
        evaluated = sum(counts[state.value] for state in
                        (State.COMPLETED, State.FAILED, State.VALID_CANDIDATE))
        return {"total": total, "counts": counts, "reserved": len(self.claims[name]),
                "progress": evaluated / total if total else 0.0}

    def mark_stale(self, role, replacement):
        """Invalidate only evidence naming the changed component and old version."""
        if role not in Versions.__dataclass_fields__ or not isinstance(replacement, Component):
            raise ValueError("unknown component role or replacement")
        changed = 0
        for results in self.results.values():
            for ordinal, result in results.items():
                used = getattr(result.identity.versions, role)
                if (used.name == replacement.name and used.version != replacement.version
                        and result.state not in (State.STALE, State.EXCLUDED)):
                    results[ordinal] = Result(result.identity, State.STALE)
                    changed += 1
        return changed

    def snapshot(self, path):
        def rows():
            for name, space in self.spaces.items():
                yield row("space", name, payload=space.declaration())
                for ordinal, result in sorted(self.results[name].items()):
                    yield row("cell", name, ordinal, result.state.value,
                              result.identity.v21, asdict(result.identity))
                for ordinal, identity in sorted(self.claims[name].items()):
                    yield row("claim", name, ordinal,
                              identity=identity.v21 if identity else None,
                              payload=asdict(identity) if identity else None)

        return write_rows(path, rows())

    @classmethod
    def restore(cls, path):
        import pyarrow.parquet as pq

        target = data_path(path, ".parquet")
        registry = cls()
        with target.open("rb") as source:
            rows = pq.ParquetFile(source).read().to_pylist()
        for item in rows:
            name, kind = item["scope"], item["kind"]
            ordinal = int(item["ordinal"]) if item["ordinal"] is not None else None
            if kind == "space":
                registry.declare(name, Space.restore(json.loads(item["payload"])))
            elif kind == "cell":
                identity = Identity.restore(json.loads(item["payload"]))
                if identity.v21 != item["identity"]:
                    raise ValueError("snapshot cell hash mismatch")
                registry.record(name, ordinal, Result(identity, State(item["status"])))
            elif kind == "claim":
                registry.spaces[name].params_at(ordinal)
                if ordinal in registry.results[name] or ordinal in registry.claims[name]:
                    raise ValueError("duplicate snapshot claim")
                registry.claims[name][ordinal] = None
                if item["identity"] is not None:
                    identity = Identity.restore(json.loads(item["payload"]))
                    if identity.v21 != item["identity"]:
                        raise ValueError("snapshot claim hash mismatch")
                    registry.bind_claim(name, ordinal, identity)
            else:
                raise ValueError("unknown exploration snapshot row")
        return registry


def data_path(path, suffix):
    target = require_within_trading_data(Path(path))
    if not target.name.startswith("rm3_") or target.suffix != suffix:
        raise ValueError("expected RM3 data artifact")
    return target


def row(kind, scope, ordinal=None, status=None, identity=None, payload=None):
    return {"kind": kind, "scope": scope,
            "ordinal": str(ordinal) if ordinal is not None else None,
            "status": status, "identity": identity,
            "payload": canonical(payload) if payload is not None else None}


def write_rows(path, rows):
    target = data_path(path, ".parquet")
    import pyarrow as pa
    import pyarrow.parquet as pq

    columns = ("kind", "scope", "ordinal", "status", "identity", "payload")
    schema = pa.schema([(name, pa.string()) for name in columns])
    table = pa.Table.from_pylist(list(rows), schema=schema)
    if target.exists():
        raise FileExistsError(target)
    # Write an immutable staging file, then publish atomically, without overwriting.
    staged = data_path(target.with_name(target.stem + ".pending.parquet"), ".parquet")
    with os.fdopen(create_exclusive_data_file(staged), "wb") as output:
        pq.write_table(table, output, compression="zstd")
        output.flush()
        os.fsync(output.fileno())
    with staged.open("rb") as source:
        digest = sha256(source.read()).hexdigest()
        source.seek(0)
        if not pq.ParquetFile(source).read().equals(table):
            raise RuntimeError("Parquet publication verification failed")
    os.link(staged, target)
    staged.unlink()
    return {"rows": table.num_rows, "sha256": digest}
