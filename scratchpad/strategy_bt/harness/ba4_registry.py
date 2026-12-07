"""Combined BA2/BA4 catalog and explicit registration for frozen batch runners."""
from __future__ import annotations

from functools import partial

import numpy as np

import ba2_registry as ba2
from ba2_registry import BatchPluginSpec, INTERFACE_VERSION
from ba4_signals import (Features, basket, change, correlation, positive, ranked_weights, ratio, rolling,
                         zscore)


def _window_mean(values, window):
    return rolling(values, window, "mean")


def _weights(panel, days, params, *, coin, score, long_only, scale):
    return ranked_weights(Features(panel, coin), days, params, score,
                          long_only=long_only, scale=scale)


def _plugin(market, index, name, description, score, *, fields=(), windows=(10, 21, 42),
            extra_warmup=0, warmup_offset=1, long_only=True, scale=None, extra_axes=None):
    coin = market == "coin"
    axes = {"lb": windows, "k": (1, 2, 3), "rebal_step": (1, 5, 10), **(extra_axes or {})}
    return BatchPluginSpec(
        name=f"ba4_{market}_{name}", family_id=f"BA4{'C' if coin else 'U'}{index:02d}",
        category=name, market=market, axes=axes,
        default_params={key: vals[len(vals) // 2] for key, vals in axes.items()},
        warmup=max(windows) + extra_warmup + warmup_offset,
        step_fn=lambda p: p["rebal_step"], long_only=long_only,
        supported_universe_modes=("survivor_only", "with_delisted") if coin else ("survivor_only",),
        required_fields=(("closes",) if coin else ("adj_closes",)) + fields,
        weights_fn=partial(_weights, coin=coin, score=score, long_only=long_only, scale=scale),
        description=description,
    )


def _coin(index, name, description, score, **kwargs):
    return _plugin("coin", index, name, description, score, **kwargs)


def _us(index, name, description, score, **kwargs):
    # IEF is reserved for the cash sleeve and excluded from risk ranks.
    def risk_score(feature, window):
        return np.where(feature.cash_mask, np.nan, score(feature, window))
    return _plugin("us_etf", index, name, description, risk_score, **kwargs)


def _target_scale(f, p):
    realized = rolling(f.equity_market, p["lb"], "std") * np.sqrt(252)
    return np.nan_to_num(np.clip(ratio(p["target_vol"], realized), 0, 1))


def _crash_scale(f, p):
    realized = rolling(f.equity_market, p["lb"], "std")
    drawdown = np.expm1(rolling(f.equity_market, p["lb"], "sum"))
    rebound = rolling(f.equity_market, 5, "sum")
    warning = (drawdown < -p["drawdown"]) & (rebound > 2 * realized)
    return np.where(np.isfinite(drawdown), np.where(warning, 0.25, 1.0), 0.0)


NEW_PLUGINS = (
    _coin(1, "funding_change", "Fade changes in average daily funding.",
          lambda f, w: -change(_window_mean(f.signal_input(f.panel.funding), w), w),
          fields=("funding",), extra_warmup=42, long_only=False),
    _coin(2, "basis_momentum", "Rank widening against narrowing futures premiums.",
          lambda f, w: change(f.basis, w), fields=("spot_closes",), long_only=False),
    _coin(3, "vol_breakout", "Buy new trailing closing highs scaled by realized volatility.",
          lambda f, w: ratio(f.breakout(w), f.vol(w)), warmup_offset=0),
    _coin(4, "volume_shock", "Follow the return on a positive dollar-volume surprise.",
          lambda f, w: np.maximum(zscore(f.qvol, w), 0) * f.returns, fields=("qvol_eff",)),
    _coin(5, "gap_fade", "Fade open versus previous close discontinuities relative to volatility.",
          lambda f, w: -ratio(f.gap(), f.vol(w)), fields=("opens",), long_only=False),
    _coin(6, "intraday_momentum", "Follow average same-session open-to-close return.",
          lambda f, w: _window_mean(f.intraday(), w), fields=("opens",)),
    _coin(7, "liquidity_growth", "Rank trailing median dollar-volume growth.",
          lambda f, w: change(rolling(f.qvol, w, "median"), w),
          fields=("qvol_eff",), extra_warmup=42, long_only=False),
    _coin(8, "beta_defensive", "Prefer low trailing beta to the eligible coin basket.",
          lambda f, w: -f.beta(w), extra_warmup=3, long_only=False),
    _coin(9, "residual_momentum", "Rank trailing returns after basket beta adjustment.",
          lambda f, w: f.momentum(w) - f.beta(w) * rolling(f.market, w, "sum"), extra_warmup=3, long_only=False),
    _coin(10, "correlation_break", "Trend follow only when basket correlation is falling.",
          lambda f, w: np.where(change(f.market_corr(w), w) < 0, f.momentum(w), np.nan),
          extra_warmup=45),
    _coin(11, "multi_horizon", "Combine short, medium and long volatility-scaled momentum.",
          lambda f, w: ratio(sum(f.momentum(n) / np.sqrt(n) for n in (w // 2, w, w * 2)), f.vol(w)),
          extra_warmup=42),
    _coin(12, "year_high", "Rotate into coins closest to a trailing annual closing high.",
          lambda f, w: f.log_close - rolling(f.log_close, w, "max"),
          windows=(180, 270, 365), long_only=False),
    _coin(13, "trend_efficiency", "Favor directional moves with little backtracking.",
          lambda f, w: f.efficiency(w)),
    _coin(14, "mean_reversion", "Fade deviations from a coin's own trailing log price.",
          lambda f, w: -zscore(f.log_close, w), long_only=False),
    _coin(15, "weekday", "Rank past returns on the signal weekday.",
          lambda f, w: f.weekday(w), windows=(4, 8, 12), extra_warmup=78),
    _coin(16, "funding_dispersion", "Fade cross-sectional funding deviations amplified by persistence.",
          lambda f, w: -ratio(_window_mean(f.signal_input(f.panel.funding), w),
                              rolling(f.signal_input(f.panel.funding), w, "std")),
          fields=("funding",), long_only=False),
    _coin(17, "btc_rotation", "Rotate with BTC versus the eligible altcoin basket using relative returns.",
          lambda f, w: _btc_rotation(f, w), extra_warmup=3),
    _coin(18, "range_compression", "Buy rising closes after a contraction in intraday range.",
          lambda f, w: _compression(f, w), fields=("highs", "lows")),
    _coin(19, "downside_risk", "Prefer positive momentum per unit of downside risk.",
          lambda f, w: ratio(f.momentum(w),
                             np.sqrt(_window_mean(np.minimum(f.returns, 0) ** 2, w)))),
    _coin(20, "amihud_reversal", "Favor short-term reversal where price impact per dollar is high.",
          lambda f, w: -f.returns * _window_mean(ratio(np.abs(f.returns), np.exp(f.qvol)), w),
          fields=("qvol_eff",), long_only=False),
    _coin(21, "volume_price_confirmation", "Require increasing dollar volume to confirm momentum.",
          lambda f, w: np.where(_window_mean(change(f.qvol), w) > 0, f.momentum(w), np.nan),
          fields=("qvol_eff",)),
    _coin(22, "spot_perp_divergence", "Follow spot momentum ahead of perpetual momentum only when spot trends up.",
          lambda f, w: _spot_lead(f, w),
          fields=("spot_closes",), long_only=False),
    _us(1, "dual_momentum", "Require both positive momentum and outperformance of IEF.",
        lambda f, w: f.momentum(w) - np.maximum(0, _ief_momentum(f, w)), windows=(21, 63, 126)),
    _us(2, "equity_rotation", "Rotate among approved equity style and regional ETFs on relative momentum.",
        lambda f, w: np.where(f.equity, f.relative_momentum(w), np.nan), windows=(21, 63, 126)),
    _us(3, "bond_corr_defense", "Favor bonds and gold when equity and bond returns move together.",
        lambda f, w: np.where((f.equity_bond_corr(w) > 0) & f.equity, np.nan, f.momentum(w))),
    _us(4, "vol_target", "Scale equity momentum exposure by realized basket volatility.",
        lambda f, w: np.where(f.equity, f.momentum(w), np.nan), scale=_target_scale,
        extra_axes={"target_vol": (0.08, 0.12, 0.16)}),
    _us(5, "ma_band", "Buy only above an upper moving-average band measured in price volatility.",
        lambda f, w: zscore(f.log_close, w) - 1.0, windows=(21, 63, 126)),
    _us(6, "crash_defense", "Cut momentum exposure when equity rebounds sharply after a drawdown.",
        lambda f, w: f.momentum(w), scale=_crash_scale,
        extra_axes={"drawdown": (0.03, 0.06, 0.10)}),
    _us(7, "downside_adjusted", "Rank trend by returns divided by downside semideviation.",
        lambda f, w: ratio(f.momentum(w),
                           np.sqrt(_window_mean(np.minimum(f.returns, 0) ** 2, w)))),
    _us(8, "reversal_in_uptrend", "Buy short pullbacks within positive medium-term trends.",
        lambda f, w: np.where(f.momentum(w) > 0, -f.momentum(5), np.nan)),
    _us(9, "drawdown_recovery", "Buy recent positive rebounds below a prior rolling high.",
        lambda f, w: -f.breakout(w) * np.maximum(f.momentum(5), 0)),
    _us(10, "trend_efficiency", "Rotate to the most directionally efficient positive trends.",
        lambda f, w: f.efficiency(w), windows=(21, 63, 126)),
    _us(11, "acceleration", "Rank positive acceleration over the preceding equal-length window.",
        lambda f, w: change(f.momentum(w), w), extra_warmup=42),
    _us(12, "diversifier", "Tilt positive momentum toward low equity-beta diversifiers.",
        lambda f, w: f.momentum(w) * (1 - np.maximum(_equity_corr(f, w), 0))),
    _us(13, "duration_rotation", "Rotate among bonds and gold when eligible equities are losing.",
        lambda f, w: np.where((rolling(f.equity_market, w, "sum") < 0) & ~f.equity,
                              f.momentum(w), np.nan)),
    _us(14, "breadth_trend", "Require majority positive equity breadth before buying equity trends.",
        lambda f, w: np.where((rolling(f.equity_market, w, "sum") > 0)
                              & (_breadth(f, w) > 0.5), f.momentum(w), np.nan), warmup_offset=0),
)


def _equity_corr(f, w):

    return correlation(f.returns, f.equity_market, w)


def _breadth(f, w):
    momentum = f.momentum(w)
    mask = f.eligible & f.equity & np.isfinite(momentum)
    return ratio(((momentum > 0) & mask).sum(axis=1, keepdims=True),
                 mask.sum(axis=1, keepdims=True))


def _compression(f, w):
    ranges = np.log(ratio(positive(f.signal_input(f.panel.highs)), positive(f.signal_input(f.panel.lows))))
    contraction = _window_mean(ranges, max(2, w // 4)) < _window_mean(ranges, w)
    return np.where(contraction, f.momentum(w), np.nan)


def _btc_rotation(f, w):
    btc = f.panel.btc_idx
    if not 0 <= btc < f.panel.n_symbols or f.panel.symbols[btc] != "BTCUSDT":
        return np.full_like(f.close, np.nan)
    alt = np.arange(f.panel.n_symbols) != btc

    alt_market = basket(f.returns, f.eligible & alt)
    btc_return = f.returns[:, [btc]]
    spread = rolling(btc_return - alt_market, w, "sum")
    return np.where(alt, np.where(spread < 0, f.momentum(w), np.nan), spread)


def _ief_momentum(f, w):
    if "IEF" not in f.panel.symbols:
        return np.full((f.n, 1), np.nan)
    return f.momentum(w)[:, [f.panel.symbols.index("IEF")]]


_BASE = ba2.list_plugins()
_COMBINED = {p.name: p for p in (*_BASE, *NEW_PLUGINS)}
if len(_COMBINED) != len(_BASE) + len(NEW_PLUGINS):
    raise ValueError("Duplicate BA2/BA4 plugin name")


def list_plugins(market=None):
    if market not in (None, "coin", "us_etf"):
        raise ValueError(f"Unknown market: {market!r}")
    return tuple(p for p in _COMBINED.values() if market is None or p.market == market)


def get_plugin(name):
    return _COMBINED[name]


def expand_plugin_grid(plugin_or_name, **kwargs):
    spec = get_plugin(plugin_or_name) if isinstance(plugin_or_name, str) else plugin_or_name
    return ba2.expand_plugin_grid(spec, **kwargs)


def export_catalog_dict():
    catalog = {"interface_version": INTERFACE_VERSION,
               "plugins": [p.to_catalog_entry() for p in list_plugins()]}
    for market in ("coin", "us_etf"):
        plugins = list_plugins(market)
        count = sum(p.param_grid_size() for p in plugins)
        catalog[f"{market}_family_count"] = len(plugins)
        catalog[f"total_param_combos_{market}"] = count
        catalog[f"unique_effective_combos_{market}"] = count
    return catalog


def install_for_batch():
    """Register in this process before constructing a frozen BA1/BA2 evaluator."""
    for spec in NEW_PLUGINS:
        existing = ba2._REGISTRY.get(spec.name)
        if existing is not None and existing is not spec:
            raise ValueError(f"Conflicting registration: {spec.name}")
    ba2._REGISTRY.update((spec.name, spec) for spec in NEW_PLUGINS)


def _spot_lead(f, w):
    spot_mom = change(np.log(positive(f.signal_input(f.panel.spot_closes))), w)
    return np.where(spot_mom > 0, spot_mom - f.momentum(w), np.nan)
