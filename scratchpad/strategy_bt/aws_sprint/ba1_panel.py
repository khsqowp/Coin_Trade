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

from ba1_batch import NULL_DRAWS, digest, require_within_trading_data

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent / "harness"
sys.path.insert(0, str(HARNESS))

BAR_FIELDS = ("open", "close", "high", "low", "volume", "qvol",
              "funding", "settle0", "settle8", "settle16", "active", "exit")
DELISTED_ROOT = Path("external/crypto/binance_delisted")


def checksum(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def batch_identity(config):
    files = [HERE / name for name in ("ba1_batch.py", "ba1_panel.py", "i_crypto_lane_s.py",
                                      "i_crypto_lane_p_r2.py", "lane_t_us_etf.py")]
    files += [HARNESS / name for name in ("hx_coin.py", "hx_us.py", "plugins_coin.py",
                                         "plugins_us.py", "h5_coin_core.py")]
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


def parquet_train(entry, cutoff):
    import pyarrow as pa
    import pyarrow.parquet as pq

    path = require_within_trading_data(entry["path"])
    allowed = require_within_trading_data(Path("cache/ba1_inputs"))
    if allowed not in path.parents or path.suffix != ".parquet":
        raise ValueError("only prepared cache/ba1_inputs TRAIN parquet is accepted")
    limit = date.fromisoformat(cutoff)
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
        return parquet.read(columns=["date", "symbol", *BAR_FIELDS]).to_pandas()


def prepare_panel(config):
    entry = config["panel"]
    delisted = tuple(sorted(entry["delisted"]))
    if not delisted or len(set(delisted)) != len(delisted):
        raise ValueError("with_delisted requires distinct delisted symbols")
    if config["market"] == "crypto":
        for source in entry["delisted"].values():
            src = Path(source)
            if (src.is_absolute() or DELISTED_ROOT not in src.parents or ".." in src.parts):
                raise ValueError("each crypto delisting must name Binance delisted provenance")
    frame = parquet_train(entry, config["train_end"])
    wide = frame.pivot(index="date", columns="symbol", values=list(BAR_FIELDS)).sort_index()
    dates = pd.DatetimeIndex(wide.index, tz="UTC")
    symbols = tuple(wide["open"].columns)
    values = {key: wide[key].to_numpy(dtype=float) for key in BAR_FIELDS}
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


def get_targets(panel, plugin, params):
    v = panel.values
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
        arrays = [np.where(v["active"][:-1], v[k][:-1], np.nan)
                  for k in BAR_FIELDS[:7]]
        signal = hx.SignalFrame(panel.universe, panel.symbols, panel.dates[:-1], *arrays,
                                panel.symbols.index(hx.BTC_SYMBOL) if hx.BTC_SYMBOL in panel.symbols else -1)
        weights = plugin.fn(signal, days, a, b)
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


class Execution:
    def __init__(self, panel, market, fee, lag, allowed):
        self.panel = panel
        self.market = market
        self.fee = fee
        self.lag = lag
        v = panel.values
        self.active = v["active"].astype(bool)
        self.exits = v["exit"].astype(bool)
        self.allowed = np.isin(panel.symbols, allowed)
        self.opens = np.where(self.active | self.exits, v["open"], 1.0)
        self.closes = np.where(self.active, v["close"], self.opens)
        self.settlements = np.stack([
            np.where(self.active | self.exits, v["settle0"], 0.),
            *[np.where(self.active, v[k], 0.) for k in ("settle8", "settle16")],
        ], axis=1)
        self.final = len(panel.dates) - 1

    def orders(self, days, weights):
        fills = dict(zip(days + self.lag, weights, strict=True))
        events = sorted(set(fills) | set(np.flatnonzero(self.exits.any(axis=1))))
        current = np.zeros(len(self.allowed))
        valid, targets = [], []
        for day in events:
            if day >= self.final:
                break
            current = fills.get(day, current)
            target = np.where(self.active[day] & self.allowed, current, 0.)
            valid.append(day)
            targets.append(target)
        return np.asarray(valid, dtype=int), np.asarray(targets).reshape(-1, len(self.allowed))

    def run(self, days, weights, fast=False):
        fills, targets = self.orders(days, weights)
        if fast:
            from h5_coin_core import simulate_weights_fast
            failed, net, _, _ = simulate_weights_fast(
                self.opens, self.closes, self.settlements, fills, targets, self.fee, 0)
            return -1.0 if failed else net
        if (self.market == "us" and self.active.all() and len(fills)
                and np.allclose(targets.sum(axis=1), 1.)):
            from hx_us import L
            return L.simulate(self.opens, self.closes, fills, targets, self.fee, 0)[0]
        import hx_coin as hx
        v = self.panel.values
        model = hx.CryptoPanel(self.panel.universe, self.panel.symbols, self.panel.dates.asi8 // 10**6,
                               self.panel.dates, self.opens, v["high"][:-1], v["low"][:-1],
                               self.closes, v["volume"][:-1], v["qvol"][:-1], self.settlements,
                               v["funding"][:-1], 0., None)
        path, _, _ = hx.simulate_weights(model, fills, targets, self.fee, 0)
        if path.failed or len(path.nav) != len(self.opens):
            raise ValueError("observed NAV failed")
        return np.asarray(path.nav)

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
            sleeves.append(units * (self.opens[stop, j] * (1 - self.fee) - paid))
        return float(np.mean(sleeves) - 1)


def null_scores(engine, days, weights, observed, benchmark, seed, draws=NULL_DRAWS):
    """Rotate targets and the order-event schedule together on a fixed signal clock."""
    first, end = int(days[0]), engine.final - engine.lag
    take = days < end
    days, weights = days[take], weights[take]
    span = end - first
    if span < 2 or not len(days):
        raise ValueError("insufficient circular-shift window")
    offsets = np.random.default_rng(seed).integers(1, span, size=draws)
    scores = {}
    for shift in sorted(set(offsets)):
        shifted = first + (days - first + shift) % span
        order = np.argsort(shifted)
        scores[shift] = engine.run(shifted[order], weights[order], fast=True) - benchmark
    if not math.isclose(engine.run(days, weights, fast=True), observed, abs_tol=1e-10):
        raise ValueError("observed and null executors disagree")
    return [scores[shift] for shift in offsets]


def evidence(panel, cell, plugin, allowed):
    market = cell["market"]
    fee = {"crypto": .0006, "us": .001}[market] * cell["cost"]
    engine = Execution(panel, market, fee, 1 + cell["delay"], allowed)
    return engine, *get_targets(panel, plugin, cell["params"])


def time_excess(engine, days, weights, split):
    results = []
    panel = engine.panel
    allowed = np.asarray(panel.symbols)[engine.allowed]
    for start, stop in split:
        seg = panel.select(panel.symbols, start, stop)
        sub = Execution(seg, engine.market, engine.fee, engine.lag, allowed)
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
    panel = prepare_panel(config)
    from plugins_coin import PLUGINS

    # These ranking plugins exclude missing history and have no fixed symbol indices.
    compatible = {"C01", "C02", "C03", "C04", "C05"}
    plugins = {p.name: p for p in PLUGINS if p.prefix in compatible}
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

    def symbol_excess(self, panel, cell, plugin):
        from hx_us import SYMBOLS
        # Refit the cross-sectional ranks on disjoint symbol halves.
        names = sorted(panel.symbols,
                       key=lambda s: digest(["BA1-symbol-split", s]))
        halves = (names[::2], names[1::2])
        results = []
        for half in halves:
            refs = () if hasattr(plugin, "fn") else SYMBOLS
            symbols = sorted(set(half) | set(refs))
            sub = panel.select(symbols)
            engine, days, targets = evidence(sub, cell, plugin, half)
            nav = engine.run(days, targets)
            results.append(float(nav[-1] - 1) - engine.benchmark(int(days[0]) + engine.lag))
        return results

    def evaluate(self, cell):
        panel = self.mode_panel(cell["mode"])
        plugin = self.plugins[cell["family"]]
        engine, days, targets = evidence(panel, cell, plugin, panel.symbols)
        nav = engine.run(days, targets)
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
        return dict(net=net, excess=net - benchmark, benchmark=benchmark,
                    time_windows=[[panel.dates[a].date().isoformat(),
                                   panel.dates[b - 1].date().isoformat()] for a, b in windows],
                    time=time_excess(engine, days, targets, windows),
                    symbols=self.symbol_excess(panel, cell, plugin),
                    symbol_split_valid=hasattr(plugin, "fn"),
                    concentration=concentration(nav[start:], panel.dates[start:]),
                    returns=(nav[start+1:] / nav[start:-1] - 1).tolist(),
                    null=null_scores(engine, days, targets, net, benchmark,
                                     int(cell["pair_id"], 16),
                                     self.config.get("null_draws", NULL_DRAWS)))
