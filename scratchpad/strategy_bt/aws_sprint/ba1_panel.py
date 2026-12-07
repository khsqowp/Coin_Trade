"""TRAIN-only panel adapter for frozen weight plugins and execution engines."""
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from hashlib import file_digest
from pathlib import Path
import math
import sys

import numpy as np
import pandas as pd

from ba1_batch import NULL_DRAWS, digest, encode, require_within_trading_data

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent / "harness"
sys.path.insert(0, str(HARNESS))

BAR_FIELDS = ("open", "close", "high", "low", "volume", "qvol",
              "funding", "settle0", "settle8", "settle16", "active", "exit")
BTC_REFERENCE_PLUGINS = {"ba2_coin_funding_carry", "ba2_coin_time_seasonality", "ba4_coin_btc_rotation"}
DELISTED_ROOT = Path("external/crypto/binance_delisted")


def checksum(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def batch_identity(config):
    files = [HERE / name for name in ("ba1_batch.py", "ba1_panel.py", "i_crypto_lane_s.py",
                                      "i_crypto_lane_p_r2.py", "lane_t_us_etf.py")]
    files += [HARNESS / name for name in ("ba2_registry.py", "ba2_loaders.py", "ba2_adapters.py", "ba2_eval.py",
                                         "ba2_plugins_coin.py",
                                         "ba2_plugins_us.py", "hx_coin.py", "hx_us.py", "plugins_coin.py",
                                         "plugins_us.py", "h5_coin_core.py")]
    if any(name.startswith("ba4_") for name in config.get("families", {})):
        files += [HARNESS / name for name in ("ba4_registry.py", "ba4_signals.py")]
    return digest([config, {path.name: checksum(path) for path in files}])


@dataclass(frozen=True)
class Panel:
    dates: pd.DatetimeIndex
    symbols: tuple
    values: dict
    delisted: tuple
    universe: str

    def select(self, symbols, start=0, stop=None):
        indices = [self.symbols.index(s) for s in symbols]
        return Panel(self.dates[start:stop], tuple(symbols),
                     {k: v[start:stop, indices] for k, v in self.values.items()},
                     tuple(s for s in symbols if s in self.delisted), self.universe)


def from_ba2_coin_panel(source):
    """Preserve the basis input when importing a prepared BA2 coin panel."""
    from ba2_adapters import ba2_coin_panel_to_ba1_panel

    panel = ba2_coin_panel_to_ba1_panel(source)
    return Panel(panel.dates, panel.symbols, panel.values, panel.delisted, panel.universe)


def parquet_train(entry, cutoff):
    import pyarrow as pa
    import pyarrow.parquet as pq

    path = require_within_trading_data(entry["path"])
    allowed = require_within_trading_data(Path("cache/ba1_inputs"))
    if allowed not in path.parents or path.suffix != ".parquet":
        raise ValueError("only prepared cache/ba1_inputs TRAIN parquet is accepted")
    limit = date.fromisoformat(cutoff)
    if limit >= date(2026, 6, 1):
        raise ValueError("sealed date cutoff forbidden")
    with path.open("rb") as handle:
        parquet = pq.ParquetFile(handle)
        if parquet.schema_arrow.field("date").type != pa.date32():
            raise ValueError("date must be an Arrow date32 session-close day")
        col = parquet.schema.names.index("date")
        for i in range(parquet.num_row_groups):
            stats = parquet.metadata.row_group(i).column(col).statistics
            if stats is None or not stats.has_min_max or stats.null_count != 0 or stats.max > limit:
                raise ValueError("TRAIN boundary unverified in parquet footer; no rows read")
        handle.seek(0)
        if file_digest(handle, "sha256").hexdigest() != entry["sha256"]:
            raise ValueError("TRAIN parquet checksum mismatch")
        columns = ["date", "symbol", *BAR_FIELDS]
        if "spot_close" in parquet.schema_arrow.names:
            columns.append("spot_close")
        frame = parquet.read(columns=columns).to_pandas()
        if frame["date"].isna().any() or (frame["date"] > limit).any():
            raise ValueError("decoded dates exceed TRAIN boundary")
        return frame


def prepare_panel(config):
    entry = config["panel"]
    delisted = tuple(sorted(entry["delisted"]))
    if (not delisted and "with_delisted" in config["universe_modes"]) or len(set(delisted)) != len(delisted):
        raise ValueError("with_delisted requires distinct delisted symbols")
    if config["market"] == "crypto":
        for source in entry["delisted"].values():
            src = Path(source)
            if (src.is_absolute() or DELISTED_ROOT not in src.parents or ".." in src.parts):
                raise ValueError("each crypto delisting must name Binance delisted provenance")
    frame = parquet_train(entry, config["train_end"])
    wide = frame.pivot(index="date", columns="symbol", values=[key for key in frame if key not in ("date", "symbol")]).sort_index()
    dates = pd.DatetimeIndex(wide.index, tz="UTC")
    symbols = tuple(wide["open"].columns)
    values = {key: wide[key].to_numpy(dtype=float) for key in wide.columns.unique(0)}
    if not set(delisted) <= set(symbols) or len(dates) < 12:
        raise ValueError("missing delisted data or too few sessions")
    validate_panel(symbols, values, delisted)
    return Panel(dates, symbols, values, delisted, entry["universe"])


def validate_panel(symbols, values, delisted):
    active, exits = values["active"], values["exit"]
    if not np.isin(active, (0, 1)).all() or not np.isin(exits, (0, 1)).all():
        raise ValueError("panel must be rectangular with binary active and exit fields")
    for j, symbol in enumerate(symbols):
        live = np.flatnonzero(active[:, j])
        terminal = np.flatnonzero(exits[:, j])
        if not len(live) or np.any(np.diff(live) != 1):
            raise ValueError(f"missing observations inside the listing window: {symbol}")
        expected = [live[-1] + 1] if symbol in delisted else []
        if terminal.tolist() != expected or (not expected and live[-1] != len(active) - 1):
            raise ValueError(f"missing explicit terminal settlement or final mark: {symbol}")
    mask = active.astype(bool)
    for key in BAR_FIELDS[:-2]:
        if not np.isfinite(values[key][mask]).all():
            raise ValueError(f"missing active {key}")
    if any(np.any(values[key][mask] <= 0) for key in ("open", "close", "high", "low")):
        raise ValueError("active prices must be positive")
    if not np.isfinite(values["settle0"][exits.astype(bool)]).all():
        raise ValueError("missing terminal 00:00 settlement amount")
    prices = values["open"][exits.astype(bool)]
    if not np.isfinite(prices).all() or np.any(prices <= 0):
        raise ValueError("explicit settlement price must be positive")


def get_targets(panel, plugin, params, min_qvol_usd=0., allowed=None):
    v = panel.values
    if hasattr(plugin, "weights_fn"):
        return registered_targets(panel, plugin, params, min_qvol_usd, allowed)
    if set(params) != set(plugin.axis_names):
        raise ValueError("plugin axes mismatch")
    a, b = (params[k] for k in plugin.axis_names)
    step = plugin.step(a, b)
    if type(step) is not int or step < 1:
        raise ValueError("plugin step must be a positive integer")
    days = np.arange(plugin.warmup, len(panel.dates) - 1, step)
    if not len(days):
        raise ValueError("insufficient plugin warmup")
    if hasattr(plugin, "fn"):
        import hx_coin as hx
        active = v["active"][:-1].astype(bool)
        if min_qvol_usd:
            from ba2_loaders import compute_pit_liquidity_mask
            active = compute_pit_liquidity_mask(v["qvol"][:-1], v["close"][:-1], active,
                                                min_qvol_usd=min_qvol_usd)
        arrays = [np.where(active, v[k][:-1], np.nan)
                  for k in BAR_FIELDS[:7]]
        signal = hx.SignalFrame(panel.universe, panel.symbols, panel.dates[:-1],
                                opens=arrays[0], closes=arrays[1], highs=arrays[2],
                                lows=arrays[3], volume=arrays[4], qvol_eff=arrays[5],
                                funding=arrays[6], btc_idx=panel.symbols.index(hx.BTC_SYMBOL)
                                if hx.BTC_SYMBOL in panel.symbols else -1)
        weights = plugin.fn(signal, days, a, b)
        if np.any(weights[~active[days]] != 0):
            raise ValueError("plugin allocates outside the signal eligibility mask")
    else:
        from hx_us import SYMBOLS
        indices = [panel.symbols.index(s) for s in SYMBOLS]
        close = pd.DataFrame(v["close"][:, indices], index=panel.dates, columns=SYMBOLS)
        opening = pd.DataFrame(v["open"][:, indices], index=panel.dates, columns=SYMBOLS)
        weights = np.zeros((len(days), len(panel.symbols)))
        weights[:, indices] = plugin.weights(close, opening, days, a, b)
    weights = np.asarray(weights, dtype=float)
    if weights.shape != (len(days), len(panel.symbols)) or not np.isfinite(weights).all():
        raise ValueError("invalid plugin weights")
    if hasattr(plugin, "fn") and np.any(weights[~v["active"][days].astype(bool)] != 0):
        raise ValueError("plugin allocates to symbols without a valid signal-day bar")
    if (np.abs(weights).sum(axis=1) > 1 + 1e-9).any():
        raise ValueError("levered plugin weights")
    return days, weights


def registered_targets(panel, plugin, params, min_qvol_usd, allowed=None):
    from ba2_loaders import CoinUniversePanel, UsEtfUniversePanel, compute_pit_liquidity_mask

    if panel.dates.isna().any():
        raise ValueError("NaT in panel dates")
    if (set(params) != set(plugin.axes) or
            any(encode(v) not in {encode(x) for x in plugin.axes[k]} for k, v in params.items())):
        raise ValueError("parameters outside the registered BA2 axes")
    mode = "with_delisted" if panel.delisted else "survivor_only"
    if mode not in plugin.supported_universe_modes:
        raise ValueError("universe mode unsupported by registered BA2 plugin")
    v = panel.values
    n = len(panel.dates)
    if plugin.market == "coin":
        active = v["active"].astype(bool)
        signal_tradable = active & v.get("signal_tradable", active)
        btc_idx = panel.symbols.index("BTCUSDT") if "BTCUSDT" in panel.symbols else -1
        if btc_idx < 0 and plugin.name in BTC_REFERENCE_PLUGINS:
            raise ValueError("registered coin plugin requires BTCUSDT as a signal reference")
        # BA1 exit is the settlement row after BA2's last trading day.
        d = tuple(int(idx[0]) - 1 if len(idx := np.flatnonzero(v["exit"][:, j])) else None
                  for j in range(len(panel.symbols)))
        opens = np.where(active | v["exit"].astype(bool), v["open"], 1.)
        close = np.where(active, v["close"], opens)
        spot = v.get("spot_close")
        if "spot_closes" in plugin.required_fields and spot is None:
            raise ValueError("registered basis plugin requires a prepared spot_close column")
        eligible = compute_pit_liquidity_mask(v["qvol"][:-1], v["close"][:-1], signal_tradable[:-1],
                                        min_qvol_usd=min_qvol_usd, delist_day=d)
        if allowed is not None:
            eligible &= np.isin(panel.symbols, allowed)
        model = CoinUniversePanel(mode, panel.symbols, panel.dates.as_unit("ms").asi8,
            panel.dates, opens, v["high"][:-1], v["low"][:-1], close, v["volume"][:-1],
            v["qvol"][:-1], np.stack([v[k] for k in ("settle0", "settle8", "settle16")], axis=1),
            v["funding"][:-1], signal_tradable, opens, close, d, tuple(x is not None for x in d),
            spot[:-1] if spot is not None else np.full_like(eligible, np.nan, dtype=float),
            eligible, btc_idx,
            min_qvol_usd, {"source": "BA1 prepared TRAIN"})
    else:
        def frame(key):
            return pd.DataFrame(v[key], index=panel.dates, columns=panel.symbols)
        op, cl = frame("open"), frame("close")
        model = UsEtfUniversePanel(mode, panel.symbols, panel.dates, op, cl, op, cl, False, {})
    step = plugin.step_fn(params)
    if type(step) is not int or step < 1:
        raise ValueError("invalid registered BA2 rebalance step")
    days = np.arange(plugin.warmup, n-1, step)
    if not len(days):
        raise ValueError("insufficient plugin warmup")
    weights = np.asarray(plugin.weights_fn(model, days, params), dtype=float)
    active = eligible[days] if plugin.market == "coin" else v["active"][days].astype(bool)
    if (weights.shape != active.shape or not np.isfinite(weights).all()
            or np.any(weights[~active] != 0) or (np.abs(weights).sum(axis=1) > 1+1e-9).any()
            or (plugin.long_only and (weights < 0).any())):
        raise ValueError("invalid registered BA2 weights")
    return days, weights


class Execution:
    def __init__(self, panel, market, fee, lag, allowed, haircut=0.):
        if (isinstance(fee, bool) or isinstance(haircut, bool)
                or not (math.isfinite(fee) and fee >= 0 and math.isfinite(haircut) and 0 <= haircut <= 1)):
            raise ValueError("invalid execution fee or delisting haircut")
        self.panel = panel
        self.market = market
        self.fee = fee
        self.lag = lag
        self.haircut = haircut
        v = panel.values
        self.active = v["active"].astype(bool)
        self.exits = v["exit"].astype(bool)
        self.allowed = np.isin(panel.symbols, allowed)
        # A mark is needed even where a previously held coin cannot trade.
        seen = np.maximum.accumulate(self.active, axis=0)
        retired = np.maximum.accumulate(self.exits, axis=0)
        self.frozen = seen & ~self.active & ~retired if market == "crypto" else np.zeros_like(seen)
        marked = self.active | self.frozen
        self.opens = np.where(marked | self.exits, v["open"], 1.0)
        self.closes = np.where(marked, v["close"], self.opens)
        self.settlements = np.stack([
            np.where(marked | self.exits, v["settle0"], 0.),
            *[np.where(marked, v[k], 0.) for k in ("settle8", "settle16")],
        ], axis=1)
        self.final = len(panel.dates) - 1

    def orders(self, days, weights):
        fills = days + self.lag
        keep = fills < self.final
        fills = fills[keep]
        targets = np.where(self.active[fills] & self.allowed, weights[keep], 0.)
        return fills, targets

    def run(self, days, weights, fast=False, details=False):
        fills, targets = self.orders(days, weights)
        if fast and not self.exits.any() and not self.frozen.any():
            from h5_coin_core import simulate_weights_fast
            failed, net, _, _ = simulate_weights_fast(
                self.opens, self.closes, self.settlements, fills, targets, self.fee, 0)
            return -1.0 if failed else net
        try:
            nav, forced = self.account(fills, targets)
        except ValueError:
            if fast:
                return -1.0
            raise
        if fast:
            return float(nav[-1] - 1.)
        return (nav, forced) if details else nav

    def account(self, fills, targets):
        from hx_coin import _rebalance_fixed_point
        from ba2_eval import _rebalance_fixed_point as rebalance_with_frozen

        def positive(value):
            if not np.isfinite(value) or value <= 0:
                raise ValueError("observed NAV failed")
            return value

        orders = dict(zip(fills, targets, strict=True))
        qty = np.zeros(len(self.allowed))
        cash = 1.
        nav = np.empty(self.final+1)
        forced_count = 0
        for day in range(self.final+1):
            opening = self.opens[day]
            cash -= float(qty @ self.settlements[day, 0])
            positive(cash + qty @ opening)
            forced = self.exits[day] & (qty != 0.)
            if forced.any():
                notionals = qty[forced] * opening[forced]
                notionals *= 1 - self.haircut * np.sign(notionals)
                cash += float(notionals.sum() - self.fee*np.abs(notionals).sum())
                qty[forced] = 0.
                forced_count += int(forced.sum())
            balance = positive(cash + qty @ opening)
            if day == self.final:
                nav[day] = positive(balance - self.fee*np.abs(qty*opening).sum())
                break
            if day in orders:
                current = qty * opening
                target = orders[day]
                frozen = self.frozen[day]
                if np.any(frozen & (qty != 0.)):
                    desired = rebalance_with_frozen(current / balance, target, ~frozen, self.fee) * balance
                    desired[frozen] = current[frozen]
                else:
                    remaining = _rebalance_fixed_point(current / balance, target, self.fee)
                    desired = positive(remaining) * balance * target
                delta = desired - current
                cash -= float(delta.sum() + self.fee*np.abs(delta).sum())
                np.divide(desired, opening, out=qty, where=~frozen)
            cash -= float(qty @ self.settlements[day, 1:].sum(axis=0))
            nav[day] = positive(cash + qty @ self.closes[day])
        return nav, forced_count

    @staticmethod
    def sharpe(nav, first_fill, ann):
        daily = nav[first_fill:] / nav[first_fill-1:-1] - 1.
        std = daily.std(ddof=1) if len(daily) > 1 else 0.
        return float(daily.mean()/std*np.sqrt(ann)) if std > 0 else 0.

    def benchmark(self, start):
        """Static equal-weight buy-and-hold, then cash at explicit settlements."""
        included = np.flatnonzero(self.active[start] & self.allowed)
        if not len(included) or start >= self.final:
            raise ValueError("benchmark has no investable start")
        sleeves = []
        for j in included:
            exits = np.flatnonzero(self.exits[start:, j])
            stop = start + int(exits[0]) if len(exits) else self.final
            units = 1 / (self.opens[start, j] * (1 + self.fee))
            funding = self.settlements[start:stop, :, j].copy()
            funding[0, 0] = 0.
            paid = funding.sum(axis=1).sum() + self.settlements[stop, 0, j]
            sleeves.append(units * (self.opens[stop, j] * (1 - self.haircut * bool(len(exits))) * (1 - self.fee) - paid))
        return float(max(0., np.mean(sleeves)) - 1)


def null_scores(engine, days, weights, observed, benchmark, seed, draws=NULL_DRAWS, ann=None,
                *, with_unique_count=False):
    """Rotate targets and the order-event schedule together on a fixed signal clock."""
    first, end = int(days[0]), engine.final - engine.lag
    take = days < end
    days, weights = days[take], weights[take]
    span = end - first
    if span < 2 or not len(days):
        raise ValueError("insufficient circular-shift window")
    rng = np.random.default_rng(seed)
    offsets = (rng.choice(span - 1, size=draws, replace=False) + 1 if span - 1 >= draws
               else rng.integers(1, span, size=draws))
    scores = {}
    for shift in sorted(set(offsets)):
        shifted = first + (days - first + shift) % span
        order = np.argsort(shifted)
        shifted, targets = shifted[order], weights[order]
        if shifted[0] != first:
            shifted = np.r_[first, shifted]
            targets = np.vstack((targets[-1], targets))
        if ann is None:
            scores[shift] = engine.run(shifted, targets, fast=True) - benchmark
        else:
            try:
                nav = engine.run(shifted, targets)
                scores[shift] = (float(nav[-1]-1.)-benchmark, engine.sharpe(nav, first+engine.lag, ann))
            except (ValueError, ArithmeticError):
                scores[shift] = (observed - benchmark, None)
    if not math.isclose(engine.run(days, weights, fast=True), observed, abs_tol=1e-10):
        raise ValueError("observed and null executors disagree")
    values = [scores[shift] for shift in offsets]
    return (values, len(scores)) if with_unique_count else values


def evidence(panel, cell, plugin, allowed):
    market = cell["market"]
    fee = {"crypto": .0006, "us": .001}[market] * cell["cost"]
    contract = cell["contract"]
    engine = Execution(panel, market, fee, 1 + cell["delay"], allowed, contract["delist_haircut"])
    return engine, *get_targets(panel, plugin, cell["params"], contract["min_qvol_usd"], allowed)


def time_excess(engine, days, weights, split):
    results = []
    panel = engine.panel
    allowed = np.asarray(panel.symbols)[engine.allowed]
    for start, stop in split:
        seg = panel.select(panel.symbols, start, stop)
        sub = Execution(seg, engine.market, engine.fee, engine.lag, allowed, engine.haircut)
        keep = (days >= start) & (days + engine.lag < stop - 1)
        if not keep.any():
            raise ValueError("time split lacks actionable signals")
        d = days[keep] - start
        nav = sub.run(d, weights[keep])
        results.append(float(nav[-1] - 1) - sub.benchmark(int(d[0]) + engine.lag))
    return results


def concentration(nav, dates):
    series = pd.Series(np.log(nav), index=dates.tz_localize(None))
    gains = series.diff().fillna(series.iloc[0])
    shares = []
    for labels in (dates.year, dates.year * 2 + (dates.month > 6)):
        positive = gains.groupby(labels).sum().clip(lower=0)
        shares.append(float(positive.max() / positive.sum()) if positive.sum() else 1.)
    return shares


def build_evaluator(config):
    market = config["market"]
    if market == "kr":
        raise ValueError("KR asymmetric-cost execution adapter is unavailable")
    if market == "us" and config.get("min_qvol_usd", 0) != 0:
        raise ValueError("US execution has no quote-volume threshold")
    panel = prepare_panel(config)
    from plugins_coin import PLUGINS

    # These ranking plugins exclude missing history and have no fixed symbol indices.
    compatible = {"C01", "C02", "C03", "C04", "C05"}
    plugins = {p.name: p for p in PLUGINS if p.prefix in compatible} if market == "crypto" else {}
    from ba2_registry import get_plugin, list_plugins
    for name in config["families"]:
        if name.startswith("ba4_"):
            plugin = get_plugin(name)
            if plugin.market != {"crypto": "coin", "us": "us_etf"}[market]:
                raise ValueError(f"plugin market mismatch: {name}")
            plugins[name] = plugin
    plugins.update({p.name: p for p in list_plugins({"crypto": "coin", "us": "us_etf"}[market])})
    if market == "crypto" and panel.universe != "um":
        raise ValueError("crypto cross-sectional families require a UM panel")
    if market == "us":
        from hx_us import SYMBOLS, load_plugins
        survivors = set(panel.symbols) - set(panel.delisted)
        if set(SYMBOLS) <= survivors:
            plugins.update({p.name: p for p in load_plugins()})
        if any(np.any(panel.values[k]) for k in ("funding", "settle0", "settle8", "settle16")):
            raise ValueError("US equity panel must use zero funding")
    missing = config["families"].keys() - plugins.keys()
    if missing:
        raise ValueError(f"unsupported strategy families: {sorted(missing)}")
    return Evaluator(config, panel, plugins).evaluate


class Evaluator:
    def __init__(self, config, panel, plugins):
        self.config, self.panel, self.plugins = config, panel, plugins

    @lru_cache(maxsize=2)
    def mode_panel(self, mode):
        return self.panel if mode == "with_delisted" else self.panel.select(
            [s for s in self.panel.symbols if s not in self.panel.delisted])

    def symbol_excess(self, panel, cell, plugin, *, with_active=False):
        from hx_us import SYMBOLS
        # Refit the cross-sectional ranks on disjoint symbol halves.
        names = sorted(panel.symbols,
                       key=lambda s: digest(["BA1-symbol-split", s]))
        halves = (names[::2], names[1::2])
        results = []
        both_active = True
        if not all(halves):
            return ([0., 0.], False) if with_active else [0., 0.]
        if cell["market"] == "us":
            refs = set(SYMBOLS) & set(panel.symbols)
        else:
            refs = ("BTCUSDT",) if getattr(plugin, "name", None) in BTC_REFERENCE_PLUGINS else ()
        for half in halves:
            symbols = sorted(set(half) | set(refs))
            sub = panel.select(symbols)
            engine, days, targets = evidence(sub, cell, plugin, half)
            _, executable = engine.orders(days, targets)
            both_active &= bool(np.any(executable))
            nav = engine.run(days, targets)
            results.append(float(nav[-1] - 1) - engine.benchmark(int(days[0]) + engine.lag))
        return (results, both_active) if with_active else results

    def evaluate(self, cell):
        panel = self.mode_panel(cell["mode"])
        plugin = self.plugins[cell["family"]]
        engine, days, targets = evidence(panel, cell, plugin, panel.symbols)
        nav, forced = engine.run(days, targets, details=True)
        start = int(days[0])
        net = float(nav[-1] - 1)
        benchmark = engine.benchmark(start + engine.lag)
        middle = (start + len(nav)) // 2
        windows = [(start, middle), (middle, len(nav))]
        early_end = self.config.get("earlier_end")
        if early_end:
            end = int(panel.dates.searchsorted(pd.Timestamp(early_end, tz="UTC"), side="right"))
            if not start < end <= middle:
                raise ValueError("earlier_end must lie inside first half")
            windows.append((start, end))
        ret = nav[1:] / nav[:-1] - 1
        ann = 365 if cell["market"] == "crypto" else 252
        reference = "BTCUSDT" if cell["market"] == "crypto" else "SPY"
        annual = {}
        excluded = {}
        if reference in panel.symbols:
            weights = np.zeros((1,len(panel.symbols)))
            weights[0, panel.symbols.index(reference)] = 1.
            ref = engine.run(days[:1], weights)
            years = panel.dates[1:].year
            ref_daily = ref[1:]/ref[:-1]
            for year in (2008, 2018, 2021, 2022):
                mask = years == year
                if mask.any():
                    annual[str(year)] = float(np.prod(1+ret[mask]) -
                        np.prod(ref_daily[mask]))
                    if year in (2008, 2021) and (~mask).any():
                        excluded[str(year)] = float(np.prod(1+ret[~mask]) - np.prod(ref_daily[~mask]))
        balanced = None
        if cell["market"] == "us" and {"SPY", "IEF"} <= set(panel.symbols):
            weights = np.zeros((1,len(panel.symbols)))
            weights[0, panel.symbols.index("SPY")] = .6
            weights[0, panel.symbols.index("IEF")] = .4
            balanced = float(engine.run(days[:1], weights)[-1]-1.)
        draws = self.config.get("null_draws", NULL_DRAWS)
        null, unique_shifts = null_scores(
            engine, days, targets, net, benchmark, int(cell["pair_id"], 16), draws, ann,
            with_unique_count=True)
        span = engine.final - engine.lag - start
        sharpe = engine.sharpe(nav, start+engine.lag, ann)
        symbols, both_active = self.symbol_excess(panel, cell, plugin, with_active=True)
        return dict(net=net, excess=net - benchmark, benchmark=benchmark,
                    benchmark_60_40=balanced, annual_relative=annual, without_event_year=excluded,
                    sharpe=sharpe,
                    mdd=float(np.max(1-nav/np.maximum.accumulate(nav))), forced_delist_exits=forced,
                    time_windows=[[panel.dates[a].date().isoformat(),
                                   panel.dates[b - 1].date().isoformat()] for a, b in windows],
                    time=time_excess(engine, days, targets, windows),
                    symbols=symbols,
                    symbol_split_valid=cell["market"] == "crypto" and both_active,
                    concentration=concentration(nav[start:], panel.dates[start:]),
                    returns=ret[start + engine.lag - 1:].tolist(),
                    null_min_p=max(1 / span, 1 / (draws + 1)),
                    null_unique_shifts=unique_shifts,
                    null_resolution_warning=unique_shifts < draws,
                    null=[value for value, _ in null],
                    null_sharpe_exceed=sum(value is None or value >= sharpe for _, value in null))
