"""TRAIN admission and the signal-facing subset of a normalized panel."""
from dataclasses import dataclass
import re
from types import MappingProxyType

import numpy as np
import pandas as pd

import ba2_loaders as boundaries


def immutable(values):
    """An immutable buffer with no reference to the original array."""
    array = np.ascontiguousarray(values)
    return np.frombuffer(array.tobytes(), dtype=array.dtype).reshape(array.shape)


class DataGate:
    """Admit dates before normalizing trusted adapters' in-memory payloads."""

    @staticmethod
    def calendar(market, dates):
        validators = {
            "coin_um": boundaries.assert_train_dates_coin,
            "us_equity": boundaries.assert_train_dates_us,
            "kr_equity": boundaries.assert_train_dates_us,
        }
        validator = validators.get(market)
        if validator is None:
            raise ValueError("unknown market")
        index = pd.DatetimeIndex(dates)
        validator(index)
        if len(index) < 3 or not index.is_monotonic_increasing or not index.is_unique:
            raise ValueError("expected a strictly increasing calendar of at least three bars")
        return index

    @staticmethod
    def coin_npz(npz_path, meta_path, *, expected_sha, expected_meta_sha):
        """Return BA2's verified byte capture, with its fixed coin TRAIN limits."""
        if any(not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None
               for value in (expected_sha, expected_meta_sha)):
            raise ValueError("coin archive and manifest digests are required")
        return boundaries.verify_and_capture_npz(
            npz_path=npz_path, meta_path=meta_path, expected_sha=expected_sha,
            expected_meta_sha=expected_meta_sha, index_members=("index_ms.npy",))


@dataclass(frozen=True, slots=True)
class CausalView:
    """Detached, completed rows strictly before execution-clock position t."""

    symbols: tuple
    dates: tuple
    _fields: MappingProxyType

    def history(self, field: str, bars: int | None = None) -> tuple:
        values = self._fields[field]
        if bars is not None:
            if type(bars) is not int or not 1 <= bars <= len(values):
                raise ValueError("insufficient completed history")
            values = values[-bars:]
        return tuple(values.tolist()) if values.ndim == 1 else tuple(values)


@dataclass(frozen=True, slots=True)
class Panel:
    market: str
    dates: pd.DatetimeIndex
    symbols: tuple
    opens: np.ndarray
    closes: np.ndarray
    settlements: np.ndarray
    tradable: np.ndarray
    eligible: np.ndarray
    retire: np.ndarray
    haircut: float = 0.

    def __post_init__(self):
        dates = DataGate.calendar(self.market, self.dates)
        symbols = tuple(self.symbols)
        shape = (len(dates), len(symbols))
        if (not symbols or any(not isinstance(s, str) or not s.strip() for s in symbols)
                or len(set(symbols)) != len(symbols)):
            raise ValueError("invalid symbol axis")
        object.__setattr__(self, "dates", dates.copy(deep=True))
        object.__setattr__(self, "symbols", symbols)
        for key in ("opens", "closes", "settlements", "tradable", "eligible", "retire"):
            array = np.asarray(getattr(self, key))
            is_mask = key in ("tradable", "eligible", "retire")
            expected = (shape[0], 3, shape[1]) if key == "settlements" else shape
            if array.shape != expected or (is_mask and array.dtype != bool):
                raise ValueError(f"invalid axes or mask: {key}")
            if not is_mask:
                array = np.asarray(array, dtype=float)
                if not np.isfinite(array).all() or (key != "settlements" and (array <= 0).any()):
                    raise ValueError(f"invalid values: {key}")
            object.__setattr__(self, key, immutable(array))
        retired = np.cumsum(self.retire, axis=0)
        if (np.any(retired > 1) or np.any((retired > 0) & (self.tradable | self.eligible))
                or (self.market != "coin_um" and self.settlements.any())
                or isinstance(self.haircut, (bool, np.bool_)) or not 0 <= self.haircut <= 1):
            raise ValueError("invalid funding or retirement policy")

    def view(self, t, fields, *, warmup=0, symbol=None):
        if type(t) is not int or not 0 <= t < len(self.dates):
            raise ValueError("invalid next-open index")
        if type(warmup) is not int or not 0 <= warmup <= t:
            raise ValueError("insufficient completed history")
        allowed = {"close": self.closes, "eligible": self.eligible}
        columns = slice(None) if symbol is None else self.symbols.index(symbol)
        symbols = self.symbols if symbol is None else (symbol,)
        return CausalView(symbols, tuple(self.dates[:t]), MappingProxyType(
            {name: immutable(allowed[name][:t, columns]) for name in fields}))

    def decision_tape(self, decisions, evaluate, fields, *, warmup=0, symbol=None):
        """Invoke a trusted module with completed inputs and retain its RM4 targets."""
        return {
            day: evaluate(self.view(day + 1, fields, warmup=warmup, symbol=symbol))
            for day in decisions
        }

    @classmethod
    def from_ba3(cls, source):
        market = {"coin": "coin_um", "us_etf": "us_equity", "kr": "kr_equity"}[source.market]
        return cls(market, source.dates, source.symbols, source.opens, source.closes,
                   source.settlements, source.tradable, source.eligible, source.retire, source.haircut)

    @classmethod
    def from_ba1(cls, execution):
        source = execution.panel
        market = {"crypto": "coin_um", "coin": "coin_um", "us_etf": "us_equity", "us": "us_equity"}[execution.market]
        DataGate.calendar(market, source.dates)
        active = execution.active & ~execution.exits
        observed = active | execution.exits
        # BA1's placeholder 1.0 is never used to mark a held position through a gap.
        previous_close = pd.DataFrame(np.where(observed, execution.closes, np.nan)).ffill().fillna(1.).to_numpy()
        prior = np.vstack((np.ones(len(source.symbols)), previous_close[:-1]))
        opens = np.where(observed, execution.opens, prior)
        eligible = active & execution.allowed
        return cls(market, source.dates, source.symbols, opens, previous_close,
                   execution.settlements, eligible, eligible, execution.exits, execution.haircut)

    @classmethod
    def from_sp1(cls, source):
        market = {"coin": "coin_um", "us": "us_equity", "kr": "kr_equity"}[source.market]
        DataGate.calendar(market, source.dates)
        settlements = np.zeros((len(source.dates), 3, len(source.symbols)))
        settlements[:, 0] = source.opens * source.funding
        return cls(market, source.dates, source.symbols, source.opens, source.closes,
                   settlements, source.tradable, source.eligible, np.zeros_like(source.tradable))
