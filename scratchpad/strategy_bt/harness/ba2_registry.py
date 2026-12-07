"""BA2 unified declarative plugin registry and deterministic cell ID generator.

Implements the contract specified in BA_INTERFACE.md for consumption by BA1 (batch engine)
and BA2 (tests and smoke verification).
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from typing import Any, Callable

from ba2_loaders import INTERFACE_VERSION
from ba2_plugins_coin import COIN_PLUGIN_DEFS
from ba2_plugins_us import US_PLUGIN_DEFS


@dataclass(frozen=True)
class BatchPluginSpec:
    name: str
    family_id: str
    category: str
    market: str
    supported_universe_modes: tuple[str, ...]
    axes: dict[str, tuple[Any, ...]]
    default_params: dict[str, Any]
    warmup: int
    step_fn: Callable[[dict[str, Any]], int]
    long_only: bool
    required_fields: tuple[str, ...]
    weights_fn: Callable[[Any, Any, dict[str, Any]], Any]
    description: str

    def param_grid_size(self) -> int:
        n = 1
        for vals in self.axes.values():
            n *= len(vals)
        return n

    def iter_param_dicts(self) -> list[dict[str, Any]]:
        keys = list(self.axes.keys())
        combos = product(*(self.axes[k] for k in keys))
        return [dict(zip(keys, vals)) for vals in combos]

    def to_catalog_entry(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "family_id": self.family_id,
            "category": self.category,
            "market": self.market,
            "supported_universe_modes": list(self.supported_universe_modes),
            "axes": {k: list(v) for k, v in self.axes.items()},
            "default_params": dict(self.default_params),
            "param_grid_size": self.param_grid_size(),
            "warmup": self.warmup,
            "long_only": self.long_only,
            "required_fields": list(self.required_fields),
            "description": self.description,
        }


@dataclass(frozen=True)
class CellSpec:
    cell_id: str
    pair_key: str
    market: str
    plugin: str
    universe_mode: str
    params: dict[str, Any]
    cost_mult: float
    lag: int
    min_qvol_usd: float
    delist_haircut: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "interface_version": INTERFACE_VERSION,
            "cell_id": self.cell_id,
            "pair_key": self.pair_key,
            "market": self.market,
            "plugin": self.plugin,
            "universe_mode": self.universe_mode,
            "params": {k: self.params[k] for k in sorted(self.params)},
            "cost_mult": float(self.cost_mult),
            "lag": int(self.lag),
            "min_qvol_usd": float(self.min_qvol_usd),
            "delist_haircut": float(self.delist_haircut),
        }


def compute_cell_id(payload: dict[str, Any]) -> str:
    """Deterministic 16-hex SHA-256 cell ID matching BA_INTERFACE.md."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(raw.encode("utf-8")).hexdigest()[:16]


def make_cell_spec(
    *,
    market: str,
    plugin: str,
    universe_mode: str,
    params: dict[str, Any],
    cost_mult: float = 1.0,
    lag: int = 1,
    min_qvol_usd: float = 1_000_000.0,
    delist_haircut: float = 0.0,
) -> CellSpec:
    for _arg_name, _arg_val in (
        ("cost_mult", cost_mult),
        ("lag", lag),
        ("min_qvol_usd", min_qvol_usd),
        ("delist_haircut", delist_haircut),
    ):
        if isinstance(_arg_val, bool):
            raise TypeError(f"bool is not allowed for {_arg_name}: {_arg_val!r}")
    sorted_params = {k: params[k] for k in sorted(params)}
    base = {
        "interface_version": INTERFACE_VERSION,
        "market": str(market),
        "plugin": str(plugin),
        "params": sorted_params,
        "cost_mult": float(cost_mult),
        "lag": int(lag),
        "min_qvol_usd": float(min_qvol_usd),
        "delist_haircut": float(delist_haircut),
    }
    pair_key = compute_cell_id(base)
    full = dict(base)
    full["universe_mode"] = str(universe_mode)
    cell_id = compute_cell_id(full)
    return CellSpec(
        cell_id=cell_id,
        pair_key=pair_key,
        market=str(market),
        plugin=str(plugin),
        universe_mode=str(universe_mode),
        params=sorted_params,
        cost_mult=float(cost_mult),
        lag=int(lag),
        min_qvol_usd=float(min_qvol_usd),
        delist_haircut=float(delist_haircut),
    )


def _build_registry() -> dict[str, BatchPluginSpec]:
    reg: dict[str, BatchPluginSpec] = {}
    for raw in (*COIN_PLUGIN_DEFS, *US_PLUGIN_DEFS):
        spec = BatchPluginSpec(**raw)
        if spec.name in reg:
            raise ValueError(f"Duplicate plugin name: {spec.name}")
        reg[spec.name] = spec
    return reg


_REGISTRY: dict[str, BatchPluginSpec] = _build_registry()


def list_plugins(market: str | None = None) -> tuple[BatchPluginSpec, ...]:
    if market is None:
        return tuple(_REGISTRY.values())
    if market not in ("coin", "us_etf"):
        raise ValueError(f"Unknown market: {market!r}")
    return tuple(p for p in _REGISTRY.values() if p.market == market)


def get_plugin(name: str) -> BatchPluginSpec:
    if isinstance(name, str) and name.startswith("ba4_") and name not in _REGISTRY:
        from ba4_registry import get_plugin as get_ba4_plugin

        return get_ba4_plugin(name)
    if name not in _REGISTRY:
        raise KeyError(f"Unknown BA2 plugin: {name!r}")
    return _REGISTRY[name]


def expand_plugin_grid(
    plugin_or_name: BatchPluginSpec | str,
    *,
    universe_modes: tuple[str, ...] | None = None,
    cost_mults: tuple[float, ...] = (1.0, 2.0),
    lags: tuple[int, ...] = (1, 2),
    min_qvol_usds: tuple[float, ...] | None = None,
    delist_haircuts: tuple[float, ...] = (0.0,),
) -> list[CellSpec]:
    """Expand declarative plugin axes into deterministic CellSpecs."""
    spec = get_plugin(plugin_or_name) if isinstance(plugin_or_name, str) else plugin_or_name
    modes = spec.supported_universe_modes if universe_modes is None else tuple(universe_modes)
    for m in modes:
        if m not in spec.supported_universe_modes:
            raise ValueError(f"Mode {m!r} not supported by {spec.name}")
    liqs = (1_000_000.0,) if (min_qvol_usds is None and spec.market == "coin") else (
        (0.0,) if min_qvol_usds is None else tuple(min_qvol_usds)
    )
    cells: list[CellSpec] = []
    for params in spec.iter_param_dicts():
        for mode, cm, lag, lq, hc in product(modes, cost_mults, lags, liqs, delist_haircuts):
            cells.append(
                make_cell_spec(
                    market=spec.market,
                    plugin=spec.name,
                    universe_mode=mode,
                    params=params,
                    cost_mult=cm,
                    lag=lag,
                    min_qvol_usd=lq,
                    delist_haircut=hc,
                )
            )
    return cells


def export_catalog_dict() -> dict[str, Any]:
    """Export full declarative catalog for BA1 YAML/JSON grid generators."""
    coin_plugins = list_plugins("coin")
    us_plugins = list_plugins("us_etf")
    total_coin = sum(p.param_grid_size() for p in coin_plugins)
    total_us = sum(p.param_grid_size() for p in us_plugins)
    return {
        "interface_version": INTERFACE_VERSION,
        "coin_family_count": len(coin_plugins),
        "us_etf_family_count": len(us_plugins),
        "total_param_combos_coin": total_coin,
        "total_param_combos_us_etf": total_us,
        "unique_effective_combos_coin": total_coin,
        "unique_effective_combos_us_etf": total_us,
        "plugins": [p.to_catalog_entry() for p in list_plugins()],
    }
