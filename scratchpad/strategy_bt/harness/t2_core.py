"""T2 engine v2: 1-minute perp panel, one-bar execution lag, costs, funding, liquidation approximation.

Fixed conventions (mirrored in harness/t2_prereg.md, v2):
- A signal computed from data through close of bar k is executed at open of bar k+1 (lag 1).
- Six symbol sleeves, each 1/S of equity. Target exposure w (multiple of sleeve equity, |w| <= 3).
- Fees: perp 7 bp per side on |change in exposure|; spot 12 bp at benchmark ends.
- Funding: exposure * funding rate at settlement bars (positive rate: longs pay).
- Liquidation approximation: sleeve wiped (-1/S) in bar k when |w|*adverse >= 1-MMR. No re-entry state.
- Exposure is held constant (no drift rebalancing); the gap return is earned on the previously held exposure.

v2 change (2026-12-16, before any DEV result was viewed): the v1 timing null shifted the daily strategy
series and compared its MEAN excess, which is invariant to circular shifts (always equals obs, p = 1).
Timing nulls now shift the EXPOSURE path against fixed market returns and recompute P&L.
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
HAC_LAG = 2
BOOT_BLOCK = 3
BOOT_B = 2000
TIMING_MIN_SHIFT = 2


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
    return validate_grid(panel)


def validate_grid(panel: dict, day_aligned: bool = True) -> dict:
    """Symbol order, strict 1m grid, optionally UTC-day aligned start. NaN (missing bars) is allowed here."""
    ts, o = panel["ts"], panel["open"]
    if panel["symbols"] != SYMBOLS or o.shape[1] != len(SYMBOLS):
        raise ValueError(f"symbol order/count mismatch: {panel['symbols']}")
    if len(ts) == 0 or np.any(np.diff(ts) != MS_MIN):
        raise ValueError("1m grid has gaps or is not strictly consecutive")
    if day_aligned and ts[0] % MS_DAY != 0:
        raise ValueError("window must start on a UTC day boundary")
    return panel


def validate_segment(p: dict) -> dict:
    """A segment is a run where every bar is observed. Whole days are not required."""
    validate_grid(p, day_aligned=False)
    for name in ("open", "close", "spot_close"):
        arr = p[name]
        if not (np.isfinite(arr).all() and (arr > 0).all()):
            raise ValueError(f"{name} has non-finite or non-positive values inside a segment")
    if not np.isfinite(p["funding"]).all():
        raise ValueError("funding non-finite inside a segment")
    return p


def segment_list(p: dict):
    """Maximal runs [a, b) of minutes where all six symbols have valid open, close and spot close.
    Missing minutes are never interpolated; returns are not computed across them."""
    ok = (np.isfinite(p["open"]) & np.isfinite(p["close"]) & np.isfinite(p["spot_close"])
          & (p["open"] > 0) & (p["close"] > 0) & (p["spot_close"] > 0)).all(1)
    out, start = [], None
    for i, v in enumerate(ok):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(ok)))
    return out


def slice_panel(p: dict, a: int, b: int) -> dict:
    out = {k: p[k][a:b] for k in ("ts", "open", "close", "spot_close", "funding")}
    out["symbols"] = p["symbols"]
    return out


def day_offsets(a: int, b: int):
    """Local offsets (within [a,b)) of every complete UTC day inside the segment. Day starts are multiples of 1440."""
    first = -(-a // MIN_PER_DAY) * MIN_PER_DAY
    return [o - a for o in range(first, b - MIN_PER_DAY + 1, MIN_PER_DAY)]


def daily_days(r_bar: np.ndarray, offsets) -> np.ndarray:
    return np.array([np.prod(1.0 + r_bar[o:o + MIN_PER_DAY]) - 1.0 for o in offsets], dtype=float)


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


def hac_t(x: np.ndarray, lag: int = HAC_LAG):
    """Mean, Newey-West (Bartlett) standard error and t of a daily series."""
    n = len(x)
    m = float(x.mean())
    e = x - m
    v = float((e * e).sum() / n)
    for j in range(1, lag + 1):
        v += 2.0 * (1.0 - j / (lag + 1)) * float((e[j:] * e[:-j]).sum() / n)
    se = math.sqrt(max(v, 0.0) / n)
    t = m / se if se > 0 else 0.0
    return m, se, t


def stats(sd: np.ndarray, bd: np.ndarray) -> dict:
    x = sd - bd
    n = len(x)
    mean, se, t = hac_t(x)
    up, down = bd > 0, bd < 0
    cap_up = float(sd[up].mean() / bd[up].mean()) if up.any() and bd[up].mean() != 0 else float("nan")
    cap_dn = float(sd[down].mean() / bd[down].mean()) if down.any() and bd[down].mean() != 0 else float("nan")
    p = math.erfc(abs(t) / math.sqrt(2))
    return dict(n_days=n, excess_mean=mean, excess_se=se, t=t, p_norm=p,
                strat_total=float(np.prod(1 + sd) - 1), bench_total=float(np.prod(1 + bd) - 1),
                capture_up=cap_up, capture_down=cap_dn, max_dd=max_drawdown(sd), bench_max_dd=max_drawdown(bd))


def check_sensitive(null: np.ndarray, obs: float, tol: float = 1e-12) -> None:
    """Refuse a timing null whose statistic does not move under the shift (e.g. circularly shifted daily returns)."""
    spread = float(np.max(np.abs(np.asarray(null) - obs)))
    if spread <= tol:
        raise ValueError("timing statistic is invariant to the shift; it cannot test timing")


def timing_null(w: np.ndarray, p: dict, bench_day: np.ndarray, min_shift: int = TIMING_MIN_SHIFT):
    """Shift the EXPOSURE path by whole days against fixed market returns; recompute strategy P&L each time.

    Returns (observed mean excess, null mean excesses over shifts k in [min_shift, n-min_shift]).
    """
    n = len(bench_day)
    obs = float((daily(bar_returns(w, p), p["ts"]) - bench_day).mean())
    null = []
    for k in range(min_shift, n - min_shift + 1):
        ws = np.roll(w, k * MIN_PER_DAY, axis=0)
        null.append(float((daily(bar_returns(ws, p), p["ts"]) - bench_day).mean()))
    null = np.array(null)
    check_sensitive(null, obs)
    return obs, null


def timing_p(w: np.ndarray, p: dict, bench_day: np.ndarray, min_shift: int = TIMING_MIN_SHIFT) -> float:
    """One-sided timing p-value over whole-day exposure shifts (finalists only)."""
    obs, null = timing_null(w, p, bench_day, min_shift)
    return float((np.sum(null >= obs) + 1) / (len(null) + 1))


def timing_days(days, bench, min_shift: int = TIMING_MIN_SHIFT) -> float:
    """Whole-day exposure-shift timing p (finalists). days: list of (panel_day, w_day) in time order.

    Shift k moves each day's exposure path to the day k positions earlier (circular over the day list),
    market prices and the benchmark stay fixed. Convention for observed and null alike: the first bar of a
    day carries zero prior exposure. The statistic is the mean excess return, which MOVES under this shift.
    """
    n = len(days)

    def stat(k: int) -> float:
        out = np.empty(n)
        for i, (pd_, _) in enumerate(days):
            w_src = days[(i - k) % n][1]
            r, _ = bar_returns_full(w_src, pd_)
            out[i] = np.prod(1.0 + r) - 1.0
        return float((out - bench).mean())

    obs = stat(0)
    null = np.array([stat(k) for k in range(min_shift, n - min_shift + 1)])
    check_sensitive(null, obs)
    return float((np.sum(null >= obs) + 1) / (len(null) + 1))


def block_bootstrap_p(sd: np.ndarray, bd: np.ndarray, block: int = BOOT_BLOCK, B: int = BOOT_B, seed: int = 0):
    """Two-sided p for zero mean excess via a centred circular day-block bootstrap (finalists only)."""
    x = sd - bd
    n = len(x)
    obs = float(x.mean())
    xc = x - obs
    rng = np.random.default_rng(seed)
    nb = -(-n // block)
    starts = rng.integers(0, n, size=(B, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(B, -1)[:, :n] % n
    boot = xc[idx].mean(1)
    return float((np.sum(np.abs(boot) >= abs(obs)) + 1) / (B + 1))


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
