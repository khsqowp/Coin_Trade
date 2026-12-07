"""RM0 research module and experiment identity contract."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from hashlib import sha256
from inspect import getsourcefile
import json
from math import isfinite
from pathlib import Path
import re
from types import MappingProxyType
from typing import Iterator, Mapping, Protocol

INTERFACE_VERSION = "rmsre/v2"
_REPO = Path(__file__).resolve().parents[3]
Scalar = int | float | bool


class Slot(str, Enum):
    UNIVERSE = "Universe"
    INDICATOR = "Indicator"
    CONDITION = "Condition"
    SIGNAL = "Signal"
    ENTRY = "Entry"
    STOP = "Stop"
    TAKE_PROFIT = "TakeProfit"
    EXIT = "Exit"
    SIZING = "Sizing"
    HOLDING_PERIOD = "HoldingPeriod"
    TIMEFRAME = "Timeframe"
    MARKET_ADAPTER = "MarketAdapter"


def _decimal(value: Scalar) -> Decimal:
    return Decimal(str(value))


@dataclass(frozen=True)
class ParamAxis:
    min: Scalar
    max: Scalar
    step: int | float
    dtype: type
    constraints: tuple[Scalar, ...] = ()
    active_if: tuple[tuple[str, Scalar], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "constraints", tuple(self.constraints))
        object.__setattr__(self, "active_if", tuple((key, value) for key, value in self.active_if))
        if self.dtype not in (int, float, bool):
            raise TypeError("unsupported axis dtype")
        if any(type(v) is not self.dtype for v in (self.min, self.max, *self.constraints)):
            raise TypeError("axis bounds and exclusions must match dtype")
        if type(self.step) not in (int, float) or not _finite(self.step) or self.step <= 0:
            raise ValueError("axis step must be positive and finite")
        if self.dtype in (int, bool) and type(self.step) is not int:
            raise TypeError("integer and boolean axes require integer step")
        if self.dtype is bool and self.step != 1:
            raise ValueError("boolean axes require step 1")
        if not all(_finite(v) for v in (self.min, self.max, *self.constraints)):
            raise ValueError("axis bounds and exclusions must be finite")
        if self.min > self.max:
            raise ValueError("axis bounds are reversed")
        keys = [key for key, _ in self.active_if]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate active_if dependency")

    def active(self, params: Mapping[str, Scalar]) -> bool:
        return all(type(params.get(key)) is type(value) and params[key] == value
                   for key, value in self.active_if)

    def accepts(self, value: Scalar) -> bool:
        if (type(value) is not self.dtype or not _finite(value)
                or not self.min <= value <= self.max or value in self.constraints):
            return False
        if self.dtype is bool:
            return True
        return (_decimal(value) - _decimal(self.min)) % _decimal(self.step) == 0

    def values(self) -> Iterator[Scalar]:
        if self.dtype is bool:
            yield from (value for value in (False, True) if self.accepts(value))
            return
        start = _decimal(self.min)
        step = _decimal(self.step)
        count = int((_decimal(self.max) - start) // step) + 1
        previous = None
        for index in range(count):
            value = self.dtype(start + index * step)
            if value == previous or not self.min <= value <= self.max:
                raise ValueError("axis step exceeds dtype precision")
            previous = value
            if self.accepts(value):
                yield value
            elif value not in self.constraints:
                raise ValueError("axis point exceeds dtype precision")


def _finite(value: Scalar) -> bool:
    return type(value) is not float or isfinite(value)


class CausalView(Protocol):
    """Read-only core view of fields available at the current decision."""

    def history(self, field: str, bars: int) -> tuple[object, ...]: ...


@dataclass(frozen=True)
class _ModuleView:
    _core: CausalView
    _fields: tuple[str, ...]

    def history(self, field: str, bars: int) -> tuple[object, ...]:
        if field not in self._fields:
            raise ValueError(f"undeclared field {field}")
        if type(bars) is not int or bars < 1:
            raise ValueError("history length must be a positive bar count")
        return self._core.history(field, bars)


class Module(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def version(self) -> str: ...
    @property
    def slot(self) -> Slot: ...
    @property
    def param_axes(self) -> Mapping[str, ParamAxis]: ...
    @property
    def requires_fields(self) -> tuple[str, ...]: ...
    @property
    def warmup(self) -> int: ...

    def evaluate(self, view: CausalView, params: Mapping[str, Scalar],
                 inputs: Mapping[str, object]) -> object: ...


def _source_hash(module: Module) -> str:
    filename = getsourcefile(type(module))
    if not filename:
        raise ValueError("module must have Python source")
    path = Path(filename).resolve(strict=True)
    if not path.is_relative_to(_REPO) or path.suffix != ".py":
        raise ValueError("module source must be a Python file inside the repository")
    # Detect same-file helper edits as well as edits to the module class.
    class_name = type(module).__qualname__.encode("utf-8")
    return sha256(class_name + b"\0" + path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class RegisteredModule:
    implementation: Module
    name: str
    version: str
    slot: Slot
    code_hash: str
    param_axes: Mapping[str, ParamAxis]
    requires_fields: tuple[str, ...]
    warmup: int


def _ordered_axes(axes: Mapping[str, ParamAxis]) -> dict[str, ParamAxis]:
    if any(not isinstance(key, str) or not key or not isinstance(axis, ParamAxis)
           for key, axis in axes.items()):
        raise ValueError("expected named parameter axes")
    pending = dict(sorted(axes.items()))
    ordered = {}
    while pending:
        ready = [key for key, axis in pending.items()
                 if all(dependency in ordered for dependency, _ in axis.active_if)]
        if not ready:
            raise ValueError("active_if dependencies must exist and be acyclic")
        for key in ready:
            axis = pending.pop(key)
            if any(not ordered[dependency].accepts(value)
                   for dependency, value in axis.active_if):
                raise ValueError("active_if references an invalid axis value")
            ordered[key] = axis
    return ordered


def _validated_children(children):
    children = tuple((port, child) for port, child in children)
    ports = [port for port, _ in children]
    if any(not isinstance(port, str) or not port for port in ports):
        raise ValueError("input port names must be nonempty strings")
    if len(set(ports)) != len(ports):
        raise ValueError("duplicate input port")
    if any(not isinstance(child, ModuleNode) for _, child in children):
        raise TypeError("child must be a ModuleNode")
    return children


@dataclass(frozen=True)
class ModuleNode:
    module: RegisteredModule
    params: Mapping[str, Scalar]
    # Edges are ordered and carry explicit input port names.
    children: tuple[tuple[str, ModuleNode], ...] = ()

    def __post_init__(self) -> None:
        params = {}
        for name, axis in self.module.param_axes.items():
            if axis.active(params):
                if name not in self.params or not axis.accepts(self.params[name]):
                    raise ValueError(f"invalid or missing parameter {name}")
                value = self.params[name]
                params[name] = 0.0 if type(value) is float and value == 0 else value
        if params.keys() != self.params.keys():
            raise ValueError("unknown or inactive parameter")
        object.__setattr__(self, "params", MappingProxyType(params))
        object.__setattr__(self, "children", _validated_children(self.children))

    def _payload(self) -> dict:
        return {
            "name": self.module.name, "version": self.module.version,
            "slot": self.module.slot.value, "code_hash": self.module.code_hash,
            "params": dict(self.params),
            "children": [{"port": port, "module": child._payload()}
                         for port, child in self.children],
        }

    def canonical_json(self) -> str:
        return _canonical_json(self._payload())

    def evaluate(self, view: CausalView) -> object:
        inputs = {port: child.evaluate(view) for port, child in self.children}
        scoped = _ModuleView(view, self.module.requires_fields)
        return self.module.implementation.evaluate(scoped, self.params, MappingProxyType(inputs))


def _params(axes: tuple[tuple[str, ParamAxis], ...], selected: dict,
            index: int = 0) -> Iterator[dict]:
    if index == len(axes):
        yield selected
        return
    name, axis = axes[index]
    if not axis.active(selected):
        yield from _params(axes, selected, index + 1)
        return
    for value in axis.values():
        yield from _params(axes, {**selected, name: value}, index + 1)


class ModuleRegistry:
    def __init__(self) -> None:
        self._modules: dict[tuple[str, str], tuple[RegisteredModule, tuple]] = {}

    def register(self, module: Module, *,
                 children: tuple[tuple[str, ModuleNode], ...] = ()) -> RegisteredModule:
        for value in (module.name, module.version):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("module name and version must be nonempty")
        key = module.name, module.version
        if key in self._modules:
            raise ValueError(f"duplicate module {key}")
        if type(module.warmup) is not int or module.warmup < 0:
            raise ValueError("warmup must be a nonnegative bar count")
        if isinstance(module.requires_fields, str):
            raise TypeError("requires_fields must be a collection of field names")
        fields = tuple(module.requires_fields)
        if any(not isinstance(field, str) or not field for field in fields):
            raise ValueError("required fields must be nonempty strings")
        registered = RegisteredModule(
            module, *key, Slot(module.slot), _source_hash(module),
            MappingProxyType(_ordered_axes(module.param_axes)),
            tuple(sorted(set(fields))), module.warmup,
        )
        self._modules[key] = registered, _validated_children(children)
        return registered

    def iter_nodes(self, slot: Slot) -> Iterator[ModuleNode]:
        """Enumerate slot candidates from all registered versions."""
        for _, (module, children) in sorted(self._modules.items()):
            if module.slot == slot:
                for params in _params(tuple(module.param_axes.items()), {}):
                    yield ModuleNode(module, params, children)


def _canonical_json(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False)


def _require_hash(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("expected lowercase SHA-256 digest")


@dataclass(frozen=True)
class Scenario:
    cost_model: str
    cost_multiplier: float
    delay_bars: int

    def __post_init__(self) -> None:
        if not isinstance(self.cost_model, str) or not self.cost_model.strip():
            raise ValueError("cost model must be a versioned identifier")
        if (type(self.cost_multiplier) not in (int, float)
                or not _finite(self.cost_multiplier) or self.cost_multiplier < 0):
            raise ValueError("invalid cost multiplier")
        if type(self.delay_bars) is not int or self.delay_bars < 1:
            raise ValueError("fill delay must be at least one bar")

    def payload(self) -> dict:
        return {"cost_model": self.cost_model,
                "cost_multiplier": float(self.cost_multiplier) or 0.0,
                "delay_bars": self.delay_bars}


def compute_cell_id(tree: ModuleNode, data_hash: str, scenario: Scenario,
                    interface_version: str = INTERFACE_VERSION) -> str:
    _require_hash(data_hash)
    if not isinstance(interface_version, str) or not interface_version.strip():
        raise ValueError("missing interface version")
    payload = {"module_tree": tree._payload(), "data_hash": data_hash,
               "scenario": scenario.payload(), "interface_version": interface_version}
    return sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def map_legacy_id(cell_id: str, v1_payload: dict, *,
                  expected_v1_id: str | None = None) -> dict[str, str]:
    """Attach the original BA2 full-cell payload's ID to an explicit v2 ID."""
    _require_hash(cell_id)
    from ba2_registry import compute_cell_id as compute_v1_id

    fields = {"interface_version", "market", "plugin", "params", "cost_mult", "lag",
              "min_qvol_usd", "delist_haircut", "universe_mode"}
    if v1_payload.keys() != fields or v1_payload["interface_version"] != "ba_interface/v1":
        raise ValueError("expected a BA2 full-cell payload including universe_mode")
    _canonical_json(v1_payload)
    legacy_id = compute_v1_id(v1_payload)
    if expected_v1_id is not None and legacy_id != expected_v1_id:
        raise ValueError("BA2 legacy ID does not match payload")
    return {"cell_id": cell_id, "legacy_id": legacy_id}


class TrialState(str, Enum):
    UNTESTED = "UNTESTED"
    SCREENED = "SCREENED"
    CONFIRMED = "CONFIRMED"
    FAILED = "FAILED"
    DATA_INSUFFICIENT = "DATA_INSUFFICIENT"


class FailureCode(str, Enum):
    DATA_BOUNDARY = "DATA_BOUNDARY"
    DATA_FIELDS = "DATA_FIELDS"
    DATA_SAMPLE = "DATA_SAMPLE"
    DATA_SURVIVORSHIP = "DATA_SURVIVORSHIP"
    CAUSALITY = "CAUSALITY"
    CONTRACT = "CONTRACT"
    BENCHMARK = "BENCHMARK"
    TIME_OOS = "TIME_OOS"
    SYMBOL_OOS = "SYMBOL_OOS"
    NULL_TEST = "NULL_TEST"
    MULTIPLE_TESTING = "MULTIPLE_TESTING"
    COST_STRESS = "COST_STRESS"
    DELAY_STRESS = "DELAY_STRESS"
    DRAWDOWN = "DRAWDOWN"
    CONCENTRATION = "CONCENTRATION"
    APPROVAL = "APPROVAL"
    EXECUTION = "EXECUTION"


@dataclass(frozen=True)
class TrialRecord:
    cell_id: str
    state: TrialState = TrialState.UNTESTED
    failure_codes: tuple[FailureCode, ...] = ()
    cpu_seconds: float = 0.0
    cost_micros: int = 0


class TrialLedger:
    """In-memory, single-writer projection for newly admitted research cells."""

    def __init__(self) -> None:
        self._records: dict[str, TrialRecord] = {}

    def admit(self, cell_id: str) -> TrialRecord:
        _require_hash(cell_id)
        return self._records.setdefault(cell_id, TrialRecord(cell_id))

    def update(self, record: TrialRecord) -> None:
        _require_hash(record.cell_id)
        previous = self._records[record.cell_id]
        terminal_failure = (TrialState.FAILED, TrialState.DATA_INSUFFICIENT)
        allowed = {
            TrialState.UNTESTED: (TrialState.UNTESTED, TrialState.SCREENED, *terminal_failure),
            TrialState.SCREENED: (TrialState.SCREENED, TrialState.CONFIRMED, *terminal_failure),
        }
        if type(record.state) is not TrialState:
            raise ValueError("invalid trial state")
        if (type(record.failure_codes) is not tuple
                or any(type(code) is not FailureCode for code in record.failure_codes)
                or bool(record.failure_codes) != (record.state in terminal_failure)):
            raise ValueError("failure states require reason codes")
        if record.state is TrialState.DATA_INSUFFICIENT and any(
                not code.value.startswith("DATA_") for code in record.failure_codes):
            raise ValueError("insufficient data requires data reason codes")
        if (type(record.cpu_seconds) not in (int, float) or not _finite(record.cpu_seconds)
                or record.cpu_seconds < previous.cpu_seconds
                or type(record.cost_micros) is not int or record.cost_micros < previous.cost_micros):
            raise ValueError("invalid cumulative resource usage")
        if record == previous:
            return
        if record.state not in allowed.get(previous.state, ()):
            raise ValueError("invalid trial state transition")
        self._records[record.cell_id] = record

    def summary(self) -> dict[str, int | float]:
        return {
            "cells_counted_in_denominator": len(self._records),
            "cpu_seconds": sum(row.cpu_seconds for row in self._records.values()),
            "cost_micros": sum(row.cost_micros for row in self._records.values()),
        }
