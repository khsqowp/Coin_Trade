"""BA2 interoperability adapters for BA1 (batch engine) and BA3 (blocked grid runner).

Lives strictly in ba2_*.py (never modifies ba1_* or ba3_* files) and bridges:
  - B1: BA1 Panel / cell / validate_metrics contract <-> BA2 plugins & evaluators
  - M1: BA2 Coin/US panels & records <-> BA3 Panel NPZ schema & disambiguated eval_instance_id
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from typing import Any, Callable

import numpy as np
import pandas as pd

from ba2_eval import (
    COIN_BASE_FEE,
    US_BASE_FEE,
    _build_daily_clock_shift_events,
    _simulate_coin_batch,
    _simulate_us_batch,
    compute_circular_null_resolution,
    simulate_coin_static_ew,
    simulate_coin_weights,
    simulate_us_60_40,
    simulate_us_weights,
    symbol_half_split_coin,
    symbol_half_split_us,
    time_oos_split,
)
from ba2_loaders import (
    COIN_TRAIN_CUTOFF,
    INTERFACE_VERSION,
    SEALED_START,
    US_TRAIN_CUTOFF,
    CoinUniversePanel,
    UsEtfUniversePanel,
    assert_train_dates_coin,
    assert_train_dates_us,
    compute_pit_liquidity_mask,
)
from ba2_registry import get_plugin, list_plugins

BA1_MARKET_TO_BA2 = {"crypto": "coin", "us": "us_etf"}
BA2_MARKET_TO_BA1 = {"coin": "crypto", "us_etf": "us"}
BA1_BAR_FIELDS = (
    "open", "close", "high", "low", "volume", "qvol",
    "funding", "settle0", "settle8", "settle16", "active", "exit",
)


@dataclass(frozen=True)
class BA1CompatPanel:
    """Duck-typed BA1 Panel container matching ba1_panel.Panel fields and .select()."""
    dates: pd.DatetimeIndex
    symbols: tuple[str, ...]
    values: dict[str, np.ndarray]
    delisted: tuple[str, ...]
    universe: str

    def select(self, symbols: list[str] | tuple[str, ...], start: int = 0, stop: int | None = None) -> "BA1CompatPanel":
        indices = [self.symbols.index(s) for s in symbols]
        return BA1CompatPanel(
            dates=self.dates[start:stop],
            symbols=tuple(symbols),
            values={k: v[start:stop, indices] for k, v in self.values.items()},
            delisted=tuple(s for s in symbols if s in self.delisted),
            universe=self.universe,
        )


def _positive_marks(arr: np.ndarray) -> np.ndarray:
    """Forward/backward-fill non-positive/NaN marks for rectangular BA1/BA3 compatibility."""
    clean = np.where(np.isfinite(arr) & (arr > 0.0), arr, np.nan)
    filled = pd.DataFrame(clean).ffill().bfill().fillna(1.0).to_numpy(dtype=float, copy=True)
    return filled


# ---------------------------------------------------------------------------
# B1: BA1 <-> BA2 panel, grid config, and cell evaluator adapters
# ---------------------------------------------------------------------------
def ba2_coin_panel_to_ba1_panel(panel: CoinUniversePanel) -> BA1CompatPanel:
    """Convert a BA2 CoinUniversePanel into a BA1-compatible rectangular Panel."""
    n_rows, n_syms = panel.opens.shape
    active = panel.tradable.astype(float, copy=True)
    exits = np.zeros((n_rows, n_syms), dtype=float)
    opens = _positive_marks(np.where(panel.tradable, panel.opens, panel.mark_opens))
    closes = _positive_marks(np.where(panel.tradable, panel.closes, panel.mark_closes))
    terminal_marks = panel.mark_opens[-1]
    marked = np.isfinite(terminal_marks) & (terminal_marks > 0.)
    opens[-1, marked] = terminal_marks[marked]

    highs = np.vstack([_positive_marks(panel.highs), closes[-1:]])
    lows = np.vstack([_positive_marks(panel.lows), closes[-1:]])
    volume = np.vstack([np.nan_to_num(panel.volume, nan=0.0), np.zeros((1, n_syms), dtype=float)])
    qvol = np.vstack([np.nan_to_num(panel.qvol_eff, nan=0.0), np.zeros((1, n_syms), dtype=float)])
    funding = np.vstack([np.nan_to_num(panel.funding, nan=0.0), np.zeros((1, n_syms), dtype=float)])
    settle0 = np.nan_to_num(panel.settlements[:, 0, :], nan=0.0).copy()
    settle8 = np.nan_to_num(panel.settlements[:, 1, :], nan=0.0).copy()
    settle16 = np.nan_to_num(panel.settlements[:, 2, :], nan=0.0).copy()

    delisted_syms: list[str] = []
    for j in range(n_syms):
        dd = panel.delist_day[j]
        if dd is not None and dd + 1 < n_rows:
            active[dd + 1 :, j] = 0.0
            exits[dd + 1, j] = 1.0
            opens[dd + 1, j] = closes[dd, j]
            settle0[dd + 1, j] = 0.0
            delisted_syms.append(panel.symbols[j])

    spot_close = np.vstack([
        np.asarray(panel.spot_closes, dtype=float).copy(),
        np.full((1, n_syms), np.nan, dtype=float),
    ])

    values = {
        "open": opens,
        "close": closes,
        "high": highs,
        "low": lows,
        "volume": volume,
        "qvol": qvol,
        "funding": funding,
        "settle0": settle0,
        "settle8": settle8,
        "settle16": settle16,
        "active": active,
        "exit": exits,
        "spot_close": spot_close,
    }
    return BA1CompatPanel(
        dates=panel.dates.copy(),
        symbols=panel.symbols,
        values=values,
        delisted=tuple(sorted(delisted_syms)),
        universe="um",
    )


def ba1_panel_to_ba2_coin_panel(
    ba1_panel: Any,
    *,
    mode: str = "with_delisted",
    min_qvol_usd: float = 1_000_000.0,
    liq_window: int = 21,
    min_obs_7d: int = 6,
) -> CoinUniversePanel:
    """Convert a BA1 rectangular Panel into a BA2 CoinUniversePanel with causal PIT mask."""
    dates = pd.DatetimeIndex(ba1_panel.dates)
    if dates.tz is None:
        dates = dates.tz_localize("UTC")
    assert_train_dates_coin(dates)

    symbols = tuple(str(s) for s in ba1_panel.symbols)
    v = ba1_panel.values
    n_rows, n_syms = v["open"].shape
    n_complete = n_rows - 1
    active = np.asarray(v["active"], dtype=float) > 0.5
    exits = np.asarray(v["exit"], dtype=float) > 0.5
    delisted_set = set(str(s) for s in ba1_panel.delisted)

    opens = np.asarray(v["open"], dtype=float).copy()
    closes = np.asarray(v["close"], dtype=float).copy()
    highs = np.asarray(v["high"][:n_complete], dtype=float).copy()
    lows = np.asarray(v["low"][:n_complete], dtype=float).copy()
    volume = np.asarray(v["volume"][:n_complete], dtype=float).copy()
    qvol_eff = np.asarray(v["qvol"][:n_complete], dtype=float).copy()
    funding = np.asarray(v["funding"][:n_complete], dtype=float).copy()
    settlements = np.stack(
        [
            np.asarray(v["settle0"], dtype=float),
            np.asarray(v["settle8"], dtype=float),
            np.asarray(v["settle16"], dtype=float),
        ],
        axis=1,
    )

    tradable = active.copy()
    tradable[-1, :] = False

    delist_day_list: list[int | None] = []
    is_delisted_list: list[bool] = []
    for j, sym in enumerate(symbols):
        ex_rows = np.flatnonzero(exits[:, j])
        if len(ex_rows) > 0 and sym in delisted_set:
            dd = max(0, int(ex_rows[0]) - 1)
            delist_day_list.append(dd)
            is_delisted_list.append(True)
            tradable[dd + 1 :, j] = False
        else:
            delist_day_list.append(None)
            is_delisted_list.append(sym in delisted_set)

    mark_opens = _positive_marks(opens)
    mark_closes = _positive_marks(closes)
    spot_raw = v.get("spot_close")
    if spot_raw is not None:
        spot_closes = np.asarray(spot_raw[:n_complete], dtype=float).copy()
    else:
        spot_closes = np.full((n_complete, n_syms), np.nan, dtype=float)

    eligible = compute_pit_liquidity_mask(
        qvol_eff,
        closes[:-1],
        tradable[:-1],
        min_qvol_usd=min_qvol_usd,
        window=liq_window,
        min_obs_7d=min_obs_7d,
        delist_day=delist_day_list,
    )
    btc_idx = symbols.index("BTCUSDT") if "BTCUSDT" in symbols else -1
    index_ms = dates.as_unit("ms").asi8.copy()
    return CoinUniversePanel(
        mode=mode,
        symbols=symbols,
        index_ms=index_ms,
        dates=dates,
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=volume,
        qvol_eff=qvol_eff,
        settlements=settlements,
        funding=funding,
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=tuple(delist_day_list),
        is_delisted_symbol=tuple(is_delisted_list),
        spot_closes=spot_closes,
        eligible=eligible,
        btc_idx=btc_idx,
        min_qvol_usd=float(min_qvol_usd),
        provenance={
            "interface_version": INTERFACE_VERSION,
            "adapter": "ba1_panel_to_ba2_coin_panel",
            "mode": mode,
            "min_qvol_usd": float(min_qvol_usd),
            "liq_window": int(liq_window),
            "min_obs_7d": int(min_obs_7d),
            "final_liquidation_row_policy": "ba1_explicit_terminal_open",
        },
    )


def ba2_us_panel_to_ba1_panel(panel: UsEtfUniversePanel) -> BA1CompatPanel:
    """Convert a BA2 UsEtfUniversePanel into a BA1-compatible rectangular Panel."""
    opens = panel.adj_opens.to_numpy(dtype=float, copy=True)
    closes = panel.adj_closes.to_numpy(dtype=float, copy=True)
    shape = opens.shape
    zeros = np.zeros(shape, dtype=float)
    ones = np.ones(shape, dtype=float)
    values = {
        "open": opens,
        "close": closes,
        "high": np.maximum(opens, closes),
        "low": np.minimum(opens, closes),
        "volume": ones.copy(),
        "qvol": ones.copy(),
        "funding": zeros.copy(),
        "settle0": zeros.copy(),
        "settle8": zeros.copy(),
        "settle16": zeros.copy(),
        "active": ones.copy(),
        "exit": zeros.copy(),
    }
    dates = panel.dates.tz_localize("UTC") if panel.dates.tz is None else panel.dates.copy()
    return BA1CompatPanel(
        dates=dates,
        symbols=panel.symbols,
        values=values,
        delisted=(),
        universe="us_etf",
    )


def ba1_panel_to_ba2_us_panel(ba1_panel: Any, *, mode: str = "survivor_only") -> UsEtfUniversePanel:
    """Convert a BA1 US Panel into a BA2 UsEtfUniversePanel."""
    dates = pd.DatetimeIndex(ba1_panel.dates)
    if dates.tz is not None:
        dates = dates.tz_convert("UTC").tz_localize(None)
    assert_train_dates_us(dates)
    symbols = tuple(str(s) for s in ba1_panel.symbols)
    v = ba1_panel.values
    df_o = pd.DataFrame(np.asarray(v["open"], dtype=float), index=dates, columns=symbols)
    df_c = pd.DataFrame(np.asarray(v["close"], dtype=float), index=dates, columns=symbols)
    return UsEtfUniversePanel(
        mode=mode,
        symbols=symbols,
        dates=dates,
        adj_opens=df_o.copy(),
        adj_closes=df_c.copy(),
        raw_opens=df_o.copy(),
        raw_closes=df_c.copy(),
        delisted_panel_available=False,
        provenance={
            "interface_version": INTERFACE_VERSION,
            "adapter": "ba1_panel_to_ba2_us_panel",
            "mode": mode,
        },
    )


def _ba1_concentration_shares(nav: np.ndarray, dates: pd.DatetimeIndex) -> list[float]:
    """Compute annual and semi-annual positive log-return concentration shares (matching BA1)."""
    if len(nav) < 2 or not np.isfinite(nav).all() or (nav <= 0.0).any():
        return [1.0, 1.0]
    naive_dates = dates.tz_convert("UTC").tz_localize(None) if dates.tz is not None else dates
    series = pd.Series(np.log(nav), index=naive_dates[: len(nav)])
    gains = series.diff().fillna(0.0)
    shares: list[float] = []
    for labels in (naive_dates[: len(nav)].year, naive_dates[: len(nav)].year * 2 + (naive_dates[: len(nav)].month > 6)):
        pos = gains.groupby(labels).sum().clip(lower=0.0)
        tot = float(pos.sum())
        shares.append(float(pos.max() / tot) if tot > 1e-12 else 1.0)
    return shares


def evaluate_ba1_cell(
    ba1_panel: Any,
    ba1_cell: dict[str, Any],
    *,
    min_qvol_usd: float = 1_000_000.0,
    delist_haircut: float = 0.0,
    null_draws: int = 1000,
    seed: int = 20261207,
) -> dict[str, Any]:
    """Evaluate a BA1-schema cell targeting any BA2 plugin and return BA1-valid metrics dict."""
    ba1_market = str(ba1_cell["market"])
    if ba1_market not in BA1_MARKET_TO_BA2:
        raise ValueError(f"Unsupported BA1 market for BA2 adapter: {ba1_market!r}")
    ba2_market = BA1_MARKET_TO_BA2[ba1_market]
    cutoff = COIN_TRAIN_CUTOFF if ba2_market == "coin" else US_TRAIN_CUTOFF
    te_raw = str(ba1_cell["train_end"]).strip()
    te_ts = pd.Timestamp(te_raw)
    if pd.isna(te_ts):
        raise ValueError(f"Invalid train_end timestamp: {ba1_cell['train_end']!r}")
    te_naive = te_ts.tz_convert("UTC").tz_localize(None) if te_ts.tzinfo is not None else te_ts
    if te_naive >= pd.Timestamp(SEALED_START):
        raise ValueError(f"Sealed train_end blocked: {ba1_cell['train_end']!r} >= {SEALED_START}")
    if te_naive > pd.Timestamp(cutoff):
        raise ValueError(f"TRAIN cutoff exceeded: {ba1_cell['train_end']!r} > {cutoff}")

    spec = get_plugin(str(ba1_cell["family"]))
    if spec.market != ba2_market:
        raise ValueError(f"Plugin {spec.name} market {spec.market} != {ba2_market}")
    mode = str(ba1_cell["mode"])
    if mode not in spec.supported_universe_modes:
        raise ValueError(f"Plugin {spec.name} does not support mode {mode!r}")

    params = dict(ba1_cell["params"])
    if isinstance(ba1_cell["cost"], bool) or isinstance(ba1_cell["delay"], bool):
        raise ValueError("bool is not allowed for BA1 scenario cost or delay")
    cost_mult = float(ba1_cell["cost"])
    lag = 1 + int(ba1_cell["delay"])
    step = int(spec.step_fn(params))

    if ba2_market == "coin":
        sub_panel = (
            ba1_panel.select([s for s in ba1_panel.symbols if s not in ba1_panel.delisted])
            if mode == "survivor_only" and getattr(ba1_panel, "delisted", ())
            else ba1_panel
        )
        panel = ba1_panel_to_ba2_coin_panel(sub_panel, mode=mode, min_qvol_usd=min_qvol_usd)
        fee = COIN_BASE_FEE * cost_mult
        days = np.arange(spec.warmup, panel.n_complete, step, dtype=int)
        weights = spec.weights_fn(panel, days, params)
        sim = simulate_coin_weights(panel, days, weights, fee=fee, lag=lag, haircut=delist_haircut)
        bench = simulate_coin_static_ew(panel, spec.warmup, fee=fee, lag=lag, haircut=delist_haircut)
        if sim["failed"]:
            raise ArithmeticError("observed coin NAV failed")
        nav = sim["nav"]
        bench_net = float(bench["metrics"]["net_return"])
        obs_net = float(sim["metrics"]["net_return"])

        rng = np.random.default_rng(seed)
        final_bar = len(panel.opens) - 1
        res_info = compute_circular_null_resolution(days, final_bar=final_bar, lag=lag, n_shifts=int(null_draws))
        if res_info["null_enumeration"] == "skipped":
            raise ValueError("insufficient rebalance steps for circular-shift null")
        act_mask = (days >= 0) & (days < int(res_info["end_day"]))
        act_days = days[act_mask]
        act_weights = weights[act_mask]
        span = int(res_info["span_days"])
        first = int(res_info["first_day"])
        if res_info["null_enumeration"] == "sampled_unique":
            shifts = rng.choice(np.arange(1, span, dtype=int), size=int(null_draws), replace=False)
        else:
            shifts = rng.integers(1, span, size=int(null_draws))
        day_events = _build_daily_clock_shift_events(act_days, first=first, span=span, lag=lag, shifts=shifts)
        null_nav, null_failed = _simulate_coin_batch(
            panel,
            act_days,
            None,
            fee=fee,
            lag=lag,
            haircut=delist_haircut,
            day_events=day_events,
            base_targets=act_weights,
            n_paths_override=int(len(shifts)),
        )
        null_nets = np.where((~null_failed) & (null_nav[-1] > 0.0), null_nav[-1] / null_nav[0] - 1.0, -1.0)
        null_excess = [float(x - bench_net) for x in null_nets]

        t_oos = time_oos_split(nav, ann_factor=365.0, bench_nav=bench["nav"], dates=panel.dates, event_year=2021)
        s_oos = symbol_half_split_coin(
            panel, spec, params, fee=fee, lag=lag, haircut=delist_haircut, seed=seed
        )
        daily_rets = (np.diff(nav) / nav[:-1]).tolist()
        conc = _ba1_concentration_shares(nav, panel.dates)
    else:
        panel = ba1_panel_to_ba2_us_panel(ba1_panel, mode=mode)
        fee = US_BASE_FEE * cost_mult
        days = np.arange(spec.warmup, panel.n_complete - 2, step, dtype=int)
        weights = spec.weights_fn(panel, days, params)
        sim = simulate_us_weights(panel, days, weights, fee=fee, lag=lag)
        bench = simulate_us_60_40(panel, spec.warmup, fee=fee, lag=lag)
        if sim["failed"]:
            raise ArithmeticError("observed US NAV failed")
        nav = sim["nav"]
        bench_net = float(bench["metrics"]["net_return"])
        obs_net = float(sim["metrics"]["net_return"])

        rng = np.random.default_rng(seed)
        final_bar = int(panel.adj_closes.shape[0]) - 1
        res_info = compute_circular_null_resolution(days, final_bar=final_bar, lag=lag, n_shifts=int(null_draws))
        if res_info["null_enumeration"] == "skipped":
            raise ValueError("insufficient rebalance steps for circular-shift null")
        act_mask = (days >= 0) & (days < int(res_info["end_day"]))
        act_days = days[act_mask]
        act_weights = weights[act_mask]
        span = int(res_info["span_days"])
        first = int(res_info["first_day"])
        if res_info["null_enumeration"] == "sampled_unique":
            shifts = rng.choice(np.arange(1, span, dtype=int), size=int(null_draws), replace=False)
        else:
            shifts = rng.integers(1, span, size=int(null_draws))
        day_events = _build_daily_clock_shift_events(act_days, first=first, span=span, lag=lag, shifts=shifts)
        null_nav, null_failed = _simulate_us_batch(
            panel,
            act_days,
            None,
            fee=fee,
            lag=lag,
            day_events=day_events,
            base_targets=act_weights,
            n_paths_override=int(len(shifts)),
        )
        null_nets = np.where((~null_failed) & (null_nav[-1] > 0.0), null_nav[-1] / null_nav[0] - 1.0, -1.0)
        null_excess = [float(x - bench_net) for x in null_nets]

        t_oos = time_oos_split(nav, ann_factor=252.0, bench_nav=bench["nav"], dates=panel.dates, event_year=2008)
        s_oos = symbol_half_split_us(panel, spec, params, fee=fee, lag=lag, seed=seed)
        daily_rets = (np.diff(nav) / nav[:-1]).tolist()
        conc = _ba1_concentration_shares(nav, panel.dates)

    return {
        "net": obs_net,
        "excess": float(obs_net - bench_net),
        "returns": [float(r) for r in daily_rets],
        "null": null_excess,
        "time": [float(t_oos["time_first_half_excess"]), float(t_oos["time_second_half_excess"])],
        "symbols": [float(s_oos["symbol_half_a_excess"]), float(s_oos["symbol_half_b_excess"])],
        "symbol_split_valid": bool(s_oos["symbol_split_valid"]),
        "concentration": [float(c) for c in conc],
    }


def build_ba1_adapter_evaluator(
    config: dict[str, Any],
    ba1_panel: Any,
    *,
    min_qvol_usd: float = 1_000_000.0,
    delist_haircut: float = 0.0,
    seed: int = 20261207,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Build a drop-in BA1 shard evaluator callable supporting all BA2 registered plugins."""
    null_draws = int(config.get("null_draws", 1000))
    for fam in config.get("families", {}):
        get_plugin(str(fam))

    def _eval(cell: dict[str, Any]) -> dict[str, Any]:
        return evaluate_ba1_cell(
            ba1_panel,
            cell,
            min_qvol_usd=min_qvol_usd,
            delist_haircut=delist_haircut,
            null_draws=null_draws,
            seed=seed,
        )

    return _eval


def export_ba1_families_config(market: str) -> dict[str, dict[str, list[Any]]]:
    """Export BA2 plugin axes in BA1 YAML/JSON config['families'] schema."""
    ba2_market = BA1_MARKET_TO_BA2.get(market, market)
    return {
        p.name: {k: list(vals) for k, vals in p.axes.items()}
        for p in list_plugins(ba2_market)
    }


# ---------------------------------------------------------------------------
# M1: BA2 <-> BA3 NPZ Panel export and evaluation-instance schema mapping
# ---------------------------------------------------------------------------
def ba2_coin_panel_to_ba3_arrays(
    panel: CoinUniversePanel,
    *,
    haircut: float = 0.0,
) -> dict[str, np.ndarray]:
    """Export a BA2 CoinUniversePanel to BA3 NPZ array dict passing ba3_engine.Panel.validate()."""
    if not (0.0 <= haircut <= 1.0):
        raise ValueError(f"Invalid haircut={haircut}")
    naive_dates = panel.dates.tz_convert("UTC").tz_localize(None) if panel.dates.tz is not None else panel.dates
    dates = naive_dates.to_numpy(dtype="datetime64[D]")
    n_rows, n_syms = panel.opens.shape

    opens = _positive_marks(panel.mark_opens)
    closes = _positive_marks(panel.mark_closes)
    settlements = np.nan_to_num(panel.settlements, nan=0.0).copy()
    tradable = panel.tradable.astype(bool, copy=True)
    eligible = np.vstack([panel.eligible.astype(bool, copy=True), np.zeros((1, n_syms), dtype=bool)])
    retire = np.zeros((n_rows, n_syms), dtype=bool)
    survivors = np.ones(n_syms, dtype=bool)

    for j in range(n_syms):
        dd = panel.delist_day[j]
        if dd is not None:
            survivors[j] = False
            ret_idx = min(int(dd) + 1, n_rows - 1)
            retire[ret_idx, j] = True
            opens[ret_idx, j] = closes[dd, j]
            settlements[ret_idx, 0, j] = 0.0
            tradable[ret_idx:, j] = False
            eligible[ret_idx:, j] = False
            if ret_idx + 1 < n_rows:
                settlements[ret_idx + 1 :, :, j] = 0.0
        elif panel.is_delisted_symbol[j]:
            survivors[j] = False

    if not survivors.any():
        raise ValueError("BA3 Panel requires at least one surviving symbol")
    return {
        "dates": dates,
        "symbols": np.asarray(panel.symbols, dtype=str),
        "opens": opens,
        "closes": closes,
        "settlements": settlements,
        "tradable": tradable,
        "eligible": eligible,
        "retire": retire,
        "survivors": survivors,
    }


def ba2_us_panel_to_ba3_arrays(panel: UsEtfUniversePanel) -> dict[str, np.ndarray]:
    """Export a BA2 UsEtfUniversePanel to BA3 NPZ array dict passing ba3_engine.Panel.validate()."""
    naive_dates = panel.dates.tz_convert("UTC").tz_localize(None) if panel.dates.tz is not None else panel.dates
    dates = naive_dates.to_numpy(dtype="datetime64[D]")
    opens = _positive_marks(panel.adj_opens.to_numpy(dtype=float))
    closes = _positive_marks(panel.adj_closes.to_numpy(dtype=float))
    n_rows, n_syms = opens.shape
    elig = (
        np.ones((n_rows, n_syms), dtype=bool)
        if panel.eligible is None
        else panel.eligible.astype(bool, copy=True)
    )
    elig[-1, :] = False
    return {
        "dates": dates,
        "symbols": np.asarray(panel.symbols, dtype=str),
        "opens": opens,
        "closes": closes,
        "settlements": np.zeros((n_rows, 3, n_syms), dtype=float),
        "tradable": np.ones((n_rows, n_syms), dtype=bool),
        "eligible": elig,
        "retire": np.zeros((n_rows, n_syms), dtype=bool),
        "survivors": np.ones(n_syms, dtype=bool),
    }


def compute_eval_instance_id(
    cell_id: str,
    *,
    fold: int = 0,
    stage: str = "full",
    window: str = "full",
    start: str | None = None,
    end: str | None = None,
) -> str:
    """Deterministic 16-hex evaluation instance ID disambiguating repeated cell_id across folds/stages/windows."""
    payload = {
        "interface_version": INTERFACE_VERSION,
        "cell_id": str(cell_id),
        "fold": int(fold),
        "stage": str(stage),
        "window": str(window),
        "start": None if start is None else str(start),
        "end": None if end is None else str(end),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return sha256(raw.encode("utf-8")).hexdigest()[:16]


def ba2_record_to_unified_row(
    record: dict[str, Any],
    *,
    fold: int = 0,
    stage: str = "full",
    window: str = "full",
    start: str | None = None,
    end: str | None = None,
) -> dict[str, Any]:
    """Map a BA2 evaluation record to a unified BA2/BA3 aggregation row with explicit eval_instance_id."""
    cid = str(record["cell_id"])
    return {
        "interface_version": str(record.get("interface_version", INTERFACE_VERSION)),
        "schema_origin": "ba2",
        "eval_instance_id": compute_eval_instance_id(cid, fold=fold, stage=stage, window=window, start=start, end=end),
        "cell_id": cid,
        "pair_key": str(record["pair_key"]),
        "market": str(record["market"]),
        "plugin": str(record["plugin"]),
        "family_id": str(record["family_id"]),
        "category": str(record["category"]),
        "universe_mode": str(record["universe_mode"]),
        "scope_label": str(record.get("scope_label", "TRAIN_ONLY_NOT_G")),
        "g_eligible": bool(record.get("g_eligible", False)),
        "survivorship_warning": record.get("survivorship_warning"),
        "params": dict(record["params"]),
        "params_json": json.dumps(record["params"], sort_keys=True, separators=(",", ":"), ensure_ascii=True),
        "cost_mult": float(record["cost_mult"]),
        "fee_bps": float(record["fee_bps"]),
        "lag": int(record["lag"]),
        "min_qvol_usd": float(record["min_qvol_usd"]),
        "delist_haircut": float(record["delist_haircut"]),
        "fold": int(fold),
        "stage": str(stage),
        "window": str(window),
        "start": start,
        "end": end,
        "status": str(record["status"]),
        "metrics": dict(record["metrics"]),
        "benchmarks": dict(record.get("benchmarks", {})),
        "oos_checks": dict(record.get("oos_checks", {})),
        "null_stats": dict(record.get("null_stats", {})),
        "counts_in_denominator": bool(record.get("counts_in_denominator", True)),
    }


def ba3_row_to_ba2_envelope(ba3_row: dict[str, Any]) -> dict[str, Any]:
    """Normalize a BA3 row into the unified BA2/BA3 envelope without dropping fold/stage/window identity."""
    cid = str(ba3_row["cell_id"])
    fold = int(ba3_row.get("fold", 0))
    stage = str(ba3_row.get("stage", "full"))
    window = str(ba3_row.get("window", "full"))
    start = None if ba3_row.get("start") is None else str(ba3_row["start"])
    end = None if ba3_row.get("end") is None else str(ba3_row["end"])
    params = dict(ba3_row.get("params", {}))
    return {
        "interface_version": str(ba3_row.get("interface_version", INTERFACE_VERSION)),
        "schema_origin": "ba3",
        "eval_instance_id": compute_eval_instance_id(cid, fold=fold, stage=stage, window=window, start=start, end=end),
        "cell_id": cid,
        "pair_key": str(ba3_row["pair_key"]),
        "market": str(ba3_row["market"]),
        "plugin": str(ba3_row["plugin"]),
        "family_id": str(ba3_row.get("family_id", "")),
        "category": str(ba3_row.get("category", "")),
        "universe_mode": str(ba3_row["universe_mode"]),
        "scope_label": str(ba3_row.get("scope_label", "TRAIN_ONLY_NOT_G")),
        "g_eligible": bool(ba3_row.get("g_eligible", False)),
        "survivorship_warning": ba3_row.get("survivorship_warning"),
        "params": params,
        "params_json": json.dumps(params, sort_keys=True, separators=(",", ":"), ensure_ascii=True),
        "cost_mult": float(ba3_row["cost_mult"]),
        "fee_bps": float(ba3_row["fee_bps"]),
        "lag": int(ba3_row["lag"]),
        "min_qvol_usd": float(ba3_row.get("min_qvol_usd", 0.0)),
        "delist_haircut": float(ba3_row.get("delist_haircut", 0.0)),
        "fold": fold,
        "stage": stage,
        "window": window,
        "start": start,
        "end": end,
        "status": str(ba3_row.get("status", "OK")),
        "metrics": dict(ba3_row.get("metrics", {})),
        "benchmarks": dict(ba3_row.get("benchmarks", {})),
        "oos_checks": dict(ba3_row.get("oos_checks", {})),
        "null_stats": dict(ba3_row.get("null_stats", {})),
        "counts_in_denominator": bool(ba3_row.get("counts_in_denominator", True)),
    }
