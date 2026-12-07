"""Read-only BA2/BA4 signal adapters for the synthetic US smoke."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

import ba4_registry
from sp1_spine import Clock, History, Strategy


@dataclass(frozen=True)
class CloseOnlyUsPanel:
    symbols: tuple[str, ...]
    adj_closes: pd.DataFrame
    eligible: np.ndarray

    @property
    def n_complete(self) -> int:
        return len(self.adj_closes)


def close_panel(history: History) -> CloseOnlyUsPanel:
    return CloseOnlyUsPanel(
        history.symbols,
        pd.DataFrame(history.closes, index=pd.DatetimeIndex(history.dates), columns=history.symbols),
        history.eligible,
    )


def eligible(history):
    return history.eligible[-1]


def enter(_history, proposal):
    return proposal


def no_exit(history, _position):
    return np.zeros(len(history.symbols), dtype=bool)


def passthrough(target):
    return target


def legacy_signal(name: str, overrides: dict, lag: int) -> tuple[Strategy, Clock]:
    spec = ba4_registry.get_plugin(name)
    if spec.market != "us_etf" or set(spec.required_fields) - {"adj_closes"}:
        raise ValueError("SP1 legacy adapter supports close-only US ETF signals")
    params = {**spec.default_params, **overrides}
    if params.keys() != spec.axes.keys() or any(params[k] not in axis for k, axis in spec.axes.items()):
        raise ValueError("invalid legacy parameters")

    def signal(history: History) -> np.ndarray:
        index = history.closes.shape[0] - 1
        return spec.weights_fn(close_panel(history), np.array([index]), params.copy())[0]

    return Strategy(eligible, signal, enter, no_exit, passthrough, passthrough), Clock(
        spec.warmup, spec.step_fn(params), lag)
