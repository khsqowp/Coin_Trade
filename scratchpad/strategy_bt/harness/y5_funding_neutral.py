"""Y5 funding-2d dollar/BTC-beta-neutral long-short as a Signal + Sizing RM0 pair.

Signal: CR2 "funding" residual score (negative 7-day mean funding, rank-residualized on vol and
liquidity), computed causally from a cursor view that exposes only rows <= the decision row.
Sizing: y5_sizing.beta_neutral. The output is a signed PositionTarget with gross <= 1 that K1's
AccountingKernel executes. Parity: the same targets run through the frozen h10 path (CR3 reference).
"""
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from CR2_factors import MIN_NAMES  # noqa: E402
from k1_kernel import AccountingKernel  # noqa: E402
from k1_view import Panel  # noqa: E402
from research_paths import create_exclusive_data_file, require_trading_data_dir  # noqa: E402
from rm0_contract import ParamAxis, Slot  # noqa: E402
from rm4_position import PositionTarget  # noqa: E402
from y5_sizing import beta_neutral, to_target  # noqa: E402

FEES = (0.0006, 0.0006)
WARMUP = 29          # closes: 28 returns for beta, 21 for vol and liquidity, 7 for funding
STEP = 2             # decision every second day, as in CR3 "funding" cell
K_DIV = 3
OUTPUT = "Y5_funding_parity_20261208.json"


@dataclass(frozen=True)
class ArrayCursorView:
    """Rows up to and including the decision cursor. Shape (bars, symbols) per field."""

    arrays: MappingProxyType
    cursor: int

    def history(self, field, bars):
        if type(bars) is not int or bars < 1:
            raise ValueError("history length must be a positive bar count")
        if field not in self.arrays:
            raise ValueError(f"undeclared field {field}")
        if self.cursor + 1 < bars:
            raise ValueError("insufficient completed history")
        return self.arrays[field][self.cursor + 1 - bars:self.cursor + 1]


def _residual_row(value, controls):
    """Cross-sectional rank regression on one row. Same algebra as CR2_factors.residual."""
    y = pd.Series(value).replace([np.inf, -np.inf], np.nan).rank(pct=True).to_numpy()
    design = np.column_stack([np.ones_like(y), *(pd.Series(c).rank(pct=True).to_numpy()
                                                 for c in controls)])
    out = np.full(len(y), np.nan)
    good = np.isfinite(y) & np.isfinite(design).all(axis=1)
    if good.sum() >= MIN_NAMES and np.ptp(y[good]) > 0:
        fit = np.linalg.lstsq(design[good], y[good], rcond=None)[0]
        error = y[good] - design[good] @ fit
        if np.ptp(error) > 1e-10:
            out[good] = error
    return out


class FundingResidualSignal:
    """RM0 Signal module. Returns a dict of score, eligibility and beta on the decision row."""

    name = "y5_funding_residual"
    version = "1"
    slot = Slot.SIGNAL
    requires_fields = ("close", "qvol", "funding")
    warmup = WARMUP
    param_axes = MappingProxyType({"btc_col": ParamAxis(0, 1000, 1, int)})

    def evaluate(self, view, params, inputs):
        close = pd.DataFrame(view.history("close", self.warmup))
        quote = pd.DataFrame(view.history("qvol", self.warmup)).where(lambda x: x > 0)
        funding = pd.DataFrame(view.history("funding", self.warmup))
        btc_col = params["btc_col"]
        ret = np.log(close).diff()
        btc = ret.iloc[:, btc_col]
        vol = ret.rolling(21).std().iloc[-1].to_numpy()
        liquidity = np.log(quote).rolling(21).median().iloc[-1].to_numpy()
        signal = (-funding.where(close.notna()).rolling(7).mean()).iloc[-1].to_numpy()
        available = np.array((close.notna() & (quote.rolling(7).count() >= 6)).iloc[-1], dtype=bool)
        available[btc_col] = False
        beta = (ret.rolling(28).cov(btc).div(btc.rolling(28).var(), axis=0)).iloc[-1].to_numpy()
        controls = (np.where(available, vol, np.nan), np.where(available, liquidity, np.nan))
        score = _residual_row(np.where(available, signal, np.nan), controls)
        return {"score": score, "eligible": available & np.isfinite(score), "beta": beta}


def funding_neutral_target(view, btc_col, symbols, adapter, signal=None, mask=None):
    """Signal then beta-neutral sizing, returning a validated PositionTarget."""
    signal = signal or FundingResidualSignal()
    if view.cursor + 1 < signal.warmup:
        return PositionTarget({})  # no beta yet: the reference is also cash here
    out = signal.evaluate(view, {"btc_col": btc_col}, {})
    eligible = out["eligible"] if mask is None else out["eligible"] & np.asarray(mask, bool)
    weights = beta_neutral(out["score"], out["beta"], eligible, K_DIV)
    return to_target(weights, symbols, adapter)


def _fill(values):
    frame = pd.DataFrame(values).ffill()
    return np.where(np.isfinite(frame.to_numpy()) & (frame.to_numpy() > 0), frame.to_numpy(), 1.0)


def to_k1_panel(dp):
    """Map a normalized CR2 DynamicPanel to a K1 Panel with the same executable facts.

    Delisting follows the K3 pilot mapping: the position is retired at the open after the last
    active close, at that close's price, with no haircut. Pre-listing marks are placeholders
    that cannot be held, so they never enter NAV.
    """
    p = dp.panel
    t1 = len(p.dates)
    tradable = np.asarray(dp.tradable, dtype=bool).copy()
    eligible = tradable.copy()
    valid = tradable & np.isfinite(p.opens) & (p.opens > 0)
    opens = _fill(np.where(valid, p.opens, dp.mark_opens))
    closes = _fill(np.where(valid, p.closes, dp.mark_closes))
    retire = np.zeros_like(tradable)
    settlements = np.array(p.settlements, dtype=float)
    for col, day in enumerate(dp.delist_day):
        if day is not None and day + 1 < t1:
            retire[day + 1, col] = True
            tradable[day + 1:, col] = eligible[day + 1:, col] = False
            opens[day + 1, col] = closes[day, col]
            settlements[day + 1:, :, col] = 0.0
    return Panel("coin_um", p.dates, p.symbols, opens, closes, settlements, tradable, eligible,
                 retire)


def run_kernel(panel, days, targets):
    """Execute one tape of signed targets with K1 at next-open and 6bp per side."""
    tape = {int(d): t for d, t in zip(days, targets)}
    return AccountingKernel(panel, FEES, delay_bars=1).run([tape]).nav[0]


def main():
    from CR2_panel import load_panel
    from CR2_factors import portfolio
    from CR3_run import grid, normalized, signal_inputs
    from h10_delisted_panel import simulate_weights_dynamic

    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if Path.cwd() != HERE.parents[2]:
        raise RuntimeError("run from repository root")
    dp, spot, _, provenance = load_panel()
    dp = normalized(dp)
    (scores, beta, available), _ = signal_inputs(dp, spot)
    p = dp.panel
    n = len(scores["funding"])
    days = grid(n, STEP)
    ref_targets = portfolio(scores["funding"][days], beta[days], available[days], "neutral")
    arrays = MappingProxyType({"close": p.closes[:-1], "qvol": p.qvol_eff, "funding": p.funding})
    btc_col = list(p.symbols).index("BTCUSDT")
    adapter = _Adapter("coin_um")
    mine = [funding_neutral_target(ArrayCursorView(arrays, int(d)), btc_col, p.symbols, adapter)
            for d in days]
    mine_w = np.array([[t.weights.get(s, 0.0) for s in p.symbols] for t in mine])
    signal_diff = float(np.max(np.abs(np.nan_to_num(mine_w) - np.nan_to_num(ref_targets))))
    frozen, *_ = simulate_weights_dynamic(dp, days, ref_targets, FEES[0], 1)
    k1_nav = run_kernel(to_k1_panel(dp), days, mine)
    ref = np.asarray(frozen.nav, dtype=float)
    m = min(len(ref), len(k1_nav))
    both = np.isfinite(k1_nav[:m]) & np.isfinite(ref[:m])
    diff = np.abs(k1_nav[:m][both] - ref[:m][both])
    result = {
        "status": "TRAIN_ONLY_NOT_G", "provenance": provenance, "decisions": len(days),
        "signal_target_max_abs_diff_vs_cr2": signal_diff,
        "nav_max_abs_diff_vs_h10": float(diff.max()) if diff.size else None,
        "nav_days_compared": int(both.sum()), "nav_days_nonfinite_k1": int((~np.isfinite(k1_nav[:m])).sum()),
        "final_nav_k1": float(k1_nav[m - 1]), "final_nav_h10": float(ref[m - 1]),
        "gross_max": float(max(t.gross for t in mine)), "cells_counted_in_denominator": 0,
    }
    raw = (json.dumps(result, indent=2, allow_nan=False) + "\n").encode()
    with os.fdopen(create_exclusive_data_file(root / OUTPUT), "wb") as stream:
        stream.write(raw)
    print(json.dumps(result, indent=2))


class _Adapter:
    """MarketAdapter for coin UM research: shorts allowed, settlements applied by K1."""

    def __init__(self, market):
        self.market = market

    def terms(self, _symbol):
        from rm4_position import MarketTerms
        return MarketTerms(True, None, "um_settlements", None)


if __name__ == "__main__":
    main()
