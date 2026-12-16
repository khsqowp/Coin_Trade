"""T2 engine: 1-minute perp panel, one-bar execution lag, costs, funding, liquidation approximation.

Fixed conventions (mirrored in harness/t2_prereg.md):
- A signal computed from data through close of bar k is executed at open of bar k+1 (lag 1).
- Six symbol sleeves, each 1/S of equity. Target exposure w (multiple of sleeve equity, |w| <= 3).
- Fees: perp 7 bp per side (5 bp taker + 2 bp slippage) on |change in exposure|; spot 12 bp (10 + 2).
- Funding: exposure * funding rate at settlement bars (positive rate: longs pay).
- Liquidation approximation: sleeve wiped (-1/S) in bar k when |w|*adverse >= 1-MMR,
  adverse = worst intrabar move (gap or open-to-close) against the position. No re-entry state.
- Exposure is held constant (no drift rebalancing); the gap return is earned on the previously held exposure.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PREREG = HERE / "t2_prereg.md"
FREEZE = HERE / "t2_freeze.json"

MS_MIN = 60_000
MS_DAY = 86_400_000
MIN_PER_DAY = 1440
PERP_FEE = 0.0007
SPOT_FEE = 0.0012
MMR = 0.005
ANNUAL_MIN = 525_600
SYMBOLS = ("BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT")
DEV_START_MS = int(np.datetime64("2026-10-28T00:00:00", "ms").astype(np.int64))
CONFIRM_START_MS = int(np.datetime64("2026-12-01T00:00:00", "ms").astype(np.int64))
REQUIRED = ("ts", "symbols", "open", "close", "spot_close", "funding")


def frozen() -> bool:
    """True only when a freeze record names the current prereg hash (commit happened before any CONFIRM read)."""
    if not FREEZE.exists():
        return False
    rec = json.loads(FREEZE.read_text())
    return rec.get("prereg_sha256") == hashlib.sha256(PREREG.read_bytes()).hexdigest()


def require_dev(end_ms: int) -> int:
    """Return the exclusive end to slice to. CONFIRM data is refused until freeze matches the prereg."""
    if end_ms > CONFIRM_START_MS and not frozen():
        raise PermissionError("CONFIRM window (>= 2026-12-01 UTC) locked until prereg freeze commit")
    return min(end_ms, CONFIRM_START_MS) if not frozen() else end_ms


def load_panel(path, end_ms: int = CONFIRM_START_MS) -> dict:
    """Load the T1 1m panel. CONFIRM rows are dropped before any computation unless frozen."""
    end = require_dev(end_ms)
    with np.load(path, allow_pickle=False) as z:
        miss = [k for k in REQUIRED if k not in z.files]
        if miss:
            raise KeyError(f"panel missing {miss}")
        ts = z["ts"].astype(np.int64)
        keep = (ts >= DEV_START_MS) & (ts < end)
        panel = {k: z[k][keep] for k in ("open", "close", "spot_close", "funding") if k in z.files}
        panel["ts"] = ts[keep]
        panel["symbols"] = tuple(str(s) for s in z["symbols"])
        if "taker_buy_ratio" in z.files:
            panel["taker_buy_ratio"] = z["taker_buy_ratio"][keep]
    return validate(panel)


def validate(panel: dict) -> dict:
    ts, o, c, sc = panel["ts"], panel["open"], panel["close"], panel["spot_close"]
    if panel["symbols"] != SYMBOLS or o.shape[1] != len(SYMBOLS):
        raise ValueError(f"symbol order/count mismatch: {panel['symbols']}")
    if len(ts) == 0 or np.any(np.diff(ts) != MS_MIN):
        raise ValueError("1m grid has gaps or is not strictly consecutive (no interpolation allowed)")
    if ts[0] % MS_DAY != 0 or (len(ts) % MIN_PER_DAY) != 0:
        raise ValueError("window must be whole UTC days")
    for name, arr in (("open", o), ("close", c), ("spot_close", sc)):
        if not (np.isfinite(arr).all() and (arr > 0).all()):
            raise ValueError(f"{name} has non-finite or non-positive values")
    if not np.isfinite(panel["funding"]).all():
        raise ValueError("funding non-finite")
    return panel


def shift(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(x.shape, np.nan)
    out[n:] = x[:-n]
    return out


def bar_returns(w: np.ndarray, p: dict, lag: int = 1, fee_mult: float = 1.0) -> np.ndarray:
    return bar_returns_full(w, p, lag, fee_mult)[0]


def bar_returns_full(w: np.ndarray, p: dict, lag: int = 1, fee_mult: float = 1.0):
    """(per-bar portfolio return, liquidation count). w: (T,S) exposure decided on bar close."""
    if lag not in (0, 1):
        raise ValueError("lag")
    o, c, f = p["open"], p["close"], p["funding"]
    S = o.shape[1]
    if lag == 1:
        ex = np.vstack([np.zeros((1, S)), w[:-1]])
    else:  # mutation-only path: same-bar execution (look-ahead)
        ex = w.copy()
    P = ex / S
    H = np.vstack([np.zeros((1, S)), P[:-1]])
    prev_c = np.vstack([c[:1], c[:-1]])
    gap = o / prev_c - 1.0
    gap[0] = 0.0
    intra = c / o - 1.0
    sgn = np.sign(ex)
    adverse = np.where(sgn > 0, np.minimum(gap, intra), np.maximum(gap, intra))
    liq = (np.abs(ex) > 0) & (adverse * sgn < 0) & (np.abs(ex) * np.abs(adverse) >= 1.0 - MMR)
    sleeve = H * gap + P * intra - np.abs(P - H) * PERP_FEE * fee_mult - P * f
    sleeve = np.where(liq, -1.0 / S, sleeve)
    return sleeve.sum(1), int(liq.sum())


def daily(r_bar: np.ndarray, ts: np.ndarray) -> np.ndarray:
    """Compound 1m returns into complete UTC days (whole-day windows enforced by validate)."""
    n = len(r_bar) // MIN_PER_DAY
    return np.prod(1.0 + r_bar.reshape(n, MIN_PER_DAY), axis=1) - 1.0


def benchmark_bar(p: dict) -> np.ndarray:
    """Equal-weight spot buy and hold across the six symbols (no rebalance), spot fee at both ends."""
    sc = p["spot_close"]
    value = (sc / sc[0]).mean(1)
    value = value * (1 - SPOT_FEE)
    value[-1] = value[-1] * (1 - SPOT_FEE)
    prev = np.r_[value[0] / (1 - SPOT_FEE), value[:-1]]
    return value / prev - 1.0


def max_drawdown(daily_r: np.ndarray) -> float:
    eq = np.cumprod(1.0 + daily_r)
    peak = np.maximum.accumulate(np.r_[1.0, eq])[1:]
    return float(np.max(1.0 - eq / peak))


def stats(sd: np.ndarray, bd: np.ndarray) -> dict:
    x = sd - bd
    n = len(x)
    mean = float(x.mean())
    se = float(x.std(ddof=1) / math.sqrt(n)) if n > 1 else float("nan")
    t = mean / se if se and se > 0 else 0.0
    up, down = bd > 0, bd < 0
    cap_up = float(sd[up].mean() / bd[up].mean()) if up.any() and bd[up].mean() != 0 else float("nan")
    cap_dn = float(sd[down].mean() / bd[down].mean()) if down.any() and bd[down].mean() != 0 else float("nan")
    p = math.erfc(abs(t) / math.sqrt(2))
    return dict(n_days=n, excess_mean=mean, excess_se=se, t=t, p_norm=p,
                strat_total=float(np.prod(1 + sd) - 1), bench_total=float(np.prod(1 + bd) - 1),
                capture_up=cap_up, capture_down=cap_dn, max_dd=max_drawdown(sd), bench_max_dd=max_drawdown(bd))


def shift_null(sd: np.ndarray, bd: np.ndarray, min_shift: int = 2) -> float:
    """Circular day-shift null on the strategy leg (timing-skill test). Returns one-sided p."""
    n = len(sd)
    obs = float((sd - bd).mean())
    shifts = range(min_shift, n - min_shift + 1)
    null = np.array([float((np.roll(sd, k) - bd).mean()) for k in shifts])
    return float((np.sum(null >= obs) + 1) / (len(null) + 1))


def holm(p: np.ndarray) -> np.ndarray:
    order = np.argsort(p)
    m = len(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * p[i])
        adj[i] = min(1.0, running)
    return adj


# ---- feature helpers (all use information through the bar's close only) ----

def roll_mean(x: np.ndarray, n: int) -> np.ndarray:
    return pd.DataFrame(x).rolling(n).mean().to_numpy()


def roll_std(x: np.ndarray, n: int) -> np.ndarray:
    return pd.DataFrame(x).rolling(n).std(ddof=0).to_numpy()


def features(p: dict) -> dict:
    c = p["close"]
    lc = np.log(c)
    r1 = np.vstack([np.zeros((1, c.shape[1])), np.diff(lc, axis=0)])
    return dict(c=c, lc=lc, r1=r1, fund=p["funding"])
