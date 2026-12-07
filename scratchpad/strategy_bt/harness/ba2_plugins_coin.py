"""BA2 Coin strategy family plugins (8 distinct families with declarative parameter axes).

Every weights_fn is strictly causal (day d uses rows <= d only), pure, deterministic,
finite, and respects panel.eligible[d] (PIT tradability + liquidity filter).
Gross exposure satisfies sum(|w|) <= 1.0 (or w >= 0 and sum(w) <= 1.0 when long_only=True).
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ba2_loaders import CoinUniversePanel


# ---------------------------------------------------------------------------
# Strictly causal math & portfolio construction helpers
# ---------------------------------------------------------------------------
def _clean_closes(panel: CoinUniversePanel) -> np.ndarray:
    cl = panel.closes[:-1].astype(float, copy=True)
    tr = panel.tradable[:-1]
    cl[~tr | ~np.isfinite(cl) | (cl <= 0.0)] = np.nan
    return cl


def _log_returns(cl: np.ndarray) -> np.ndarray:
    r = np.full_like(cl, np.nan, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r[1:] = np.log(cl[1:] / cl[:-1])
    r[~np.isfinite(r)] = np.nan
    return r


def _simple_returns(cl: np.ndarray) -> np.ndarray:
    r = np.full_like(cl, np.nan, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r[1:] = cl[1:] / cl[:-1] - 1.0
    r[~np.isfinite(r)] = np.nan
    return r


def _rolling_mean(arr: np.ndarray, win: int, min_periods: int | None = None) -> np.ndarray:
    mp = win if min_periods is None else min_periods
    return pd.DataFrame(arr).rolling(win, min_periods=mp).mean().to_numpy(dtype=float)


def _rolling_std(arr: np.ndarray, win: int, min_periods: int | None = None) -> np.ndarray:
    mp = win if min_periods is None else min_periods
    return pd.DataFrame(arr).rolling(win, min_periods=mp).std(ddof=1).to_numpy(dtype=float)


def _rolling_median(arr: np.ndarray, win: int, min_periods: int | None = None) -> np.ndarray:
    mp = win if min_periods is None else min_periods
    return pd.DataFrame(arr).rolling(win, min_periods=mp).median().to_numpy(dtype=float)


def _dollar_neutral_ls(
    scores_row: np.ndarray,
    eligible_row: np.ndarray,
    k: int,
    inv_vol_row: np.ndarray | None = None,
    gross: float = 1.0,
) -> np.ndarray:
    """Deterministic dollar-neutral long top-k / short bottom-k with sum(|w|) <= gross."""
    n = len(scores_row)
    w = np.zeros(n, dtype=float)
    mask = eligible_row & np.isfinite(scores_row)
    if inv_vol_row is not None:
        mask = mask & np.isfinite(inv_vol_row) & (inv_vol_row > 0.0)
    valid = np.flatnonzero(mask)
    if len(valid) < 2:
        return w
    eff_k = min(int(k), len(valid) // 2)
    if eff_k < 1:
        return w
    order = sorted(valid.tolist(), key=lambda i: (float(scores_row[i]), i))
    shorts = order[:eff_k]
    longs = order[-eff_k:]
    leg = 0.5 * float(gross)
    if inv_vol_row is None:
        w[longs] = leg / eff_k
        w[shorts] = -leg / eff_k
    else:
        vl = inv_vol_row[longs]
        vs = inv_vol_row[shorts]
        if vl.sum() > 0.0 and vs.sum() > 0.0:
            w[longs] = leg * vl / vl.sum()
            w[shorts] = -leg * vs / vs.sum()
    return w


def _inv_vol_20(cl: np.ndarray) -> np.ndarray:
    rv = _rolling_std(_simple_returns(cl), 20, min_periods=10)
    return np.where(np.isfinite(rv) & (rv > 1e-8), 1.0 / rv, np.nan)


def _require_valid_btc_idx(panel: CoinUniversePanel, context: str) -> int:
    """Validate BTCUSDT reference column index and block negative-indexing altcoin aliasing."""
    idx = int(panel.btc_idx)
    if idx < 0 or idx >= panel.n_symbols or panel.symbols[idx] != "BTCUSDT":
        raise ValueError(
            f"{context} requires a valid BTCUSDT reference column (got btc_idx={idx})"
        )
    return idx


def _rolling_btc_beta(log_ret: np.ndarray, btc_idx: int, win: int = 28) -> np.ndarray:
    if btc_idx < 0 or btc_idx >= log_ret.shape[1]:
        raise ValueError(f"_rolling_btc_beta requires valid btc_idx >= 0, got {btc_idx}")
    df = pd.DataFrame(log_ret)
    btc = df.iloc[:, btc_idx]
    var_btc = btc.rolling(win, min_periods=max(10, win // 2)).var(ddof=1)
    cov_btc = df.rolling(win, min_periods=max(10, win // 2)).cov(btc)
    with np.errstate(divide="ignore", invalid="ignore"):
        beta = cov_btc.div(var_btc, axis=0).to_numpy(dtype=float, copy=True)
    beta[~np.isfinite(beta)] = np.nan
    return beta


# ---------------------------------------------------------------------------
# Family 1: Funding Carry / Market-Neutral Long-Short (BA2C01)
# ---------------------------------------------------------------------------
def coin_funding_carry(panel: CoinUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Long lowest/negative trailing funding, short highest trailing funding (dollar-neutral)."""
    lb = int(params["lb"])
    k = int(params["k"])
    weighting = str(params["weighting"])
    cl = _clean_closes(panel)
    fund = np.where(panel.tradable[:-1] & np.isfinite(panel.funding), panel.funding, np.nan)
    score = -_rolling_mean(fund, lb, min_periods=max(2, lb // 2))
    inv_vol = _inv_vol_20(cl) if weighting == "inv_vol" else None
    elig = panel.eligible.copy()
    if panel.btc_idx == -1:
        if "BTCUSDT" in panel.symbols:
            raise ValueError("Inconsistent btc_idx=-1 when BTCUSDT is present in panel.symbols")
    else:
        btc_i = _require_valid_btc_idx(panel, "ba2_coin_funding_carry")
        elig[:, btc_i] = False  # rank alts for cleaner carry cross-section
    out = np.zeros((len(days), panel.n_symbols), dtype=float)
    for row_i, d in enumerate(days):
        iv = inv_vol[d] if inv_vol is not None else None
        out[row_i] = _dollar_neutral_ls(score[d], elig[d], k, iv)
    return out


# ---------------------------------------------------------------------------
# Family 2: Multi-Horizon Risk-Adjusted Cross-Sectional Momentum (BA2C02)
# ---------------------------------------------------------------------------
def coin_momentum(panel: CoinUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Skip-recent risk-adjusted cross-sectional momentum (long winners, short losers)."""
    lb = int(params["lb"])
    skip = int(params["skip"])
    k = int(params["k"])
    cl = _clean_closes(panel)
    T = cl.shape[0]
    mom = np.full_like(cl, np.nan, dtype=float)
    if lb > skip and lb < T:
        with np.errstate(divide="ignore", invalid="ignore"):
            if skip == 0:
                mom[lb:] = np.log(cl[lb:] / cl[:-lb])
            else:
                mom[lb:] = np.log(cl[lb - skip : T - skip] / cl[:-lb])
    rv = _rolling_std(_log_returns(cl), max(14, min(30, lb)), min_periods=10)
    with np.errstate(divide="ignore", invalid="ignore"):
        score = mom / rv
    inv_vol = _inv_vol_20(cl)
    out = np.zeros((len(days), panel.n_symbols), dtype=float)
    for row_i, d in enumerate(days):
        out[row_i] = _dollar_neutral_ls(score[d], panel.eligible[d], k, inv_vol[d])
    return out


# ---------------------------------------------------------------------------
# Family 3: Short-Term Reversal (BA2C03)
# ---------------------------------------------------------------------------
def coin_short_reversal(panel: CoinUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Short-horizon (1-5d) cross-sectional mean reversion (long losers, short winners)."""
    lb = int(params["lb"])
    k = int(params["k"])
    vol_norm = bool(params["vol_norm"])
    cl = _clean_closes(panel)
    ret = np.full_like(cl, np.nan, dtype=float)
    if lb < cl.shape[0]:
        with np.errstate(divide="ignore", invalid="ignore"):
            ret[lb:] = -(cl[lb:] / cl[:-lb] - 1.0)
    if vol_norm:
        rv = _rolling_std(_simple_returns(cl), 20, min_periods=10)
        with np.errstate(divide="ignore", invalid="ignore"):
            score = ret / rv
    else:
        score = ret
    inv_vol = _inv_vol_20(cl)
    out = np.zeros((len(days), panel.n_symbols), dtype=float)
    for row_i, d in enumerate(days):
        out[row_i] = _dollar_neutral_ls(score[d], panel.eligible[d], k, inv_vol[d])
    return out


# ---------------------------------------------------------------------------
# Family 4: Volatility (Low-Vol & Volatility Compression L/S) (BA2C04)
# ---------------------------------------------------------------------------
def coin_volatility(panel: CoinUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Low-volatility (BAB) or volatility-compression ratio dollar-neutral L/S."""
    vol_win = int(params["vol_win"])
    vmode = str(params["mode"])
    k = int(params["k"])
    cl = _clean_closes(panel)
    lr = _log_returns(cl)
    rv_main = _rolling_std(lr, vol_win, min_periods=max(7, vol_win // 2))
    if vmode == "low_vol_ls":
        score = -rv_main
    elif vmode == "vol_compress_ls":
        rv_long = _rolling_std(lr, max(vol_win * 2, 40), min_periods=20)
        with np.errstate(divide="ignore", invalid="ignore"):
            score = -(rv_main / rv_long)
    else:
        raise ValueError(f"Unknown volatility mode: {vmode}")
    out = np.zeros((len(days), panel.n_symbols), dtype=float)
    for row_i, d in enumerate(days):
        out[row_i] = _dollar_neutral_ls(score[d], panel.eligible[d], k, None)
    return out


# ---------------------------------------------------------------------------
# Family 5: Volume / Liquidity-Impact (BA2C05)
# ---------------------------------------------------------------------------
def coin_volume(panel: CoinUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Volume-surge directional signal or Amihud illiquidity dollar-neutral L/S."""
    short_win = int(params["short_win"])
    long_win = int(params["long_win"])
    vmode = str(params["mode"])
    k = int(params["k"])
    cl = _clean_closes(panel)
    qv = np.where(panel.tradable[:-1] & np.isfinite(panel.qvol_eff) & (panel.qvol_eff > 0.0), panel.qvol_eff, np.nan)
    lr = _log_returns(cl)
    if vmode == "surge_mom":
        log_q = np.log(qv)
        q_short = _rolling_mean(log_q, short_win, min_periods=max(2, short_win))
        q_long = _rolling_median(log_q, long_win, min_periods=max(10, long_win // 2))
        surge = q_short - q_long
        ret_s = pd.DataFrame(lr).rolling(short_win, min_periods=short_win).sum().to_numpy(dtype=float)
        score = surge * np.sign(ret_s)
    elif vmode == "amihud_liq":
        with np.errstate(divide="ignore", invalid="ignore"):
            amihud = np.abs(lr) / qv
        score = -_rolling_mean(amihud, long_win, min_periods=max(10, long_win // 2))
    else:
        raise ValueError(f"Unknown volume mode: {vmode}")
    inv_vol = _inv_vol_20(cl)
    out = np.zeros((len(days), panel.n_symbols), dtype=float)
    for row_i, d in enumerate(days):
        out[row_i] = _dollar_neutral_ls(score[d], panel.eligible[d], k, inv_vol[d])
    return out


# ---------------------------------------------------------------------------
# Family 6: Perp-Spot Basis Carry & Mean-Reversion (BA2C06)
# ---------------------------------------------------------------------------
def coin_basis(panel: CoinUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Perp-spot basis carry or basis z-score mean-reversion (dollar-neutral L/S)."""
    lb = int(params["lb"])
    direction = str(params["direction"])
    k = int(params["k"])
    cl = _clean_closes(panel)
    sp = np.where(np.isfinite(panel.spot_closes) & (panel.spot_closes > 0.0), panel.spot_closes, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        basis = cl / sp - 1.0
    basis[~np.isfinite(basis)] = np.nan
    if direction == "carry":
        score = -_rolling_median(basis, lb, min_periods=max(2, lb // 2))
    elif direction == "mean_rev":
        win = max(21, 3 * lb)
        mu = _rolling_mean(basis, win, min_periods=10)
        sd = _rolling_std(basis, win, min_periods=10)
        with np.errstate(divide="ignore", invalid="ignore"):
            score = -(basis - mu) / sd
    else:
        raise ValueError(f"Unknown basis direction: {direction}")
    inv_vol = _inv_vol_20(cl)
    out = np.zeros((len(days), panel.n_symbols), dtype=float)
    for row_i, d in enumerate(days):
        out[row_i] = _dollar_neutral_ls(score[d], panel.eligible[d], k, inv_vol[d])
    return out


# ---------------------------------------------------------------------------
# Family 7: Cross-Sectional Rank Variant (Residualized + Dispersion Gate) (BA2C07)
# ---------------------------------------------------------------------------
def coin_xs_rank(panel: CoinUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Daily cross-sectional rank-residualized Sharpe (controls: vol & log-liq), dispersion-gated."""
    lb = int(params["lb"])
    disp_q = float(params["disp_q"])
    k = int(params["k"])
    cl = _clean_closes(panel)
    sr = _simple_returns(cl)
    mu = _rolling_mean(sr, lb, min_periods=max(7, lb // 2))
    sd = _rolling_std(sr, lb, min_periods=max(7, lb // 2))
    with np.errstate(divide="ignore", invalid="ignore"):
        raw_sh = mu / sd
    rv20 = _rolling_std(sr, 20, min_periods=10)
    qv = np.where(panel.tradable[:-1] & np.isfinite(panel.qvol_eff) & (panel.qvol_eff > 0.0), panel.qvol_eff, np.nan)
    liq = _rolling_median(np.log(qv), 21, min_periods=10)

    # Strictly causal cross-sectional dispersion on mu
    T, N = cl.shape
    disp = np.full(T, np.nan, dtype=float)
    for t in range(T):
        m = mu[t, panel.eligible[t]]
        m = m[np.isfinite(m)]
        if len(m) >= 4:
            disp[t] = float(np.std(m, ddof=1))
    disp_thr = pd.Series(disp).rolling(60, min_periods=30).quantile(disp_q).to_numpy(dtype=float)

    inv_vol = _inv_vol_20(cl)
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        if disp_q > 0.0:
            if not (np.isfinite(disp[d]) and np.isfinite(disp_thr[d]) and disp[d] >= disp_thr[d]):
                continue
        elig_d = panel.eligible[d]
        y = raw_sh[d]
        c1 = rv20[d]
        c2 = liq[d]
        ok = elig_d & np.isfinite(y) & np.isfinite(c1) & np.isfinite(c2)
        idx = np.flatnonzero(ok)
        if len(idx) < max(6, 2 * k):
            continue
        # Daily cross-sectional rank regression (uses day d only)
        ry = pd.Series(y[idx]).rank(pct=True).to_numpy(dtype=float)
        r1 = pd.Series(c1[idx]).rank(pct=True).to_numpy(dtype=float)
        r2 = pd.Series(c2[idx]).rank(pct=True).to_numpy(dtype=float)
        X = np.column_stack([np.ones(len(idx)), r1, r2])
        coef, *_ = np.linalg.lstsq(X, ry, rcond=None)
        resid_vals = ry - X @ coef
        score_d = np.full(N, np.nan, dtype=float)
        score_d[idx] = resid_vals
        out[row_i] = _dollar_neutral_ls(score_d, elig_d, k, inv_vol[d])
    return out


# ---------------------------------------------------------------------------
# Family 8: Time / Calendar Seasonality (BA2C08)
# ---------------------------------------------------------------------------
def coin_time_seasonality(panel: CoinUniversePanel, days: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """UTC calendar seasonality (weekend tilt, turn-of-month, or midweek beta L/S)."""
    pattern = str(params["pattern"])
    trend_win = int(params["trend_win"])
    gross = float(params["gross"])
    cl = _clean_closes(panel)
    dates = panel.dates[:-1]
    T, N = cl.shape

    btc_i: int | None = None
    if trend_win > 0 or pattern == "midweek_ls":
        btc_i = _require_valid_btc_idx(panel, "ba2_coin_time_seasonality")
    elif panel.btc_idx < -1 or panel.btc_idx >= N:
        raise ValueError(f"Invalid btc_idx={panel.btc_idx} for ba2_coin_time_seasonality")

    btc_ok = np.ones(T, dtype=bool)
    if trend_win > 0:
        assert btc_i is not None
        btc_px = cl[:, btc_i]
        btc_ma = _rolling_mean(btc_px[:, None], trend_win, min_periods=trend_win)[:, 0]
        btc_ok = np.isfinite(btc_px) & np.isfinite(btc_ma) & (btc_px > btc_ma)

    beta = _rolling_btc_beta(_log_returns(cl), btc_i, win=28) if (pattern == "midweek_ls" and btc_i is not None) else None
    out = np.zeros((len(days), N), dtype=float)
    for row_i, d in enumerate(days):
        ts = dates[d]
        dow = int(ts.day_of_week)   # 0=Mon .. 6=Sun
        dom = int(ts.day)         # 1..31 (known strictly at date d)
        elig_d = panel.eligible[d]
        valid = np.flatnonzero(elig_d)
        if len(valid) == 0:
            continue
        if pattern == "weekend_tilt":
            if dow in (4, 5, 6) and btc_ok[d]:
                out[row_i, valid] = gross / len(valid)
        elif pattern == "turn_of_month":
            if (dom >= 28 or dom <= 3) and btc_ok[d]:
                out[row_i, valid] = gross / len(valid)
        elif pattern == "midweek_ls":
            # Tue-Thu long high-beta / short low-beta; Sat-Mon reversed (dollar-neutral), gated by btc_ok
            if not btc_ok[d]:
                continue
            assert btc_i is not None and beta is not None
            elig_alt = elig_d.copy()
            elig_alt[btc_i] = False
            b_row = beta[d]
            if dow in (1, 2, 3):
                out[row_i] = _dollar_neutral_ls(b_row, elig_alt, 4, None, gross=gross)
            elif dow in (5, 6, 0):
                out[row_i] = _dollar_neutral_ls(-b_row, elig_alt, 4, None, gross=gross)
        else:
            raise ValueError(f"Unknown seasonality pattern: {pattern}")
    return out


# ---------------------------------------------------------------------------
# Declarative plugin specs (registered via ba2_registry.py)
# ---------------------------------------------------------------------------
COIN_PLUGIN_DEFS: tuple[dict[str, Any], ...] = (
    {
        "name": "ba2_coin_funding_carry",
        "family_id": "BA2C01",
        "category": "funding_carry",
        "market": "coin",
        "supported_universe_modes": ("survivor_only", "with_delisted"),
        "axes": {
            "lb": (3, 7, 14, 21),
            "k": (3, 5, 8),
            "rebal_step": (1, 2, 5),
            "weighting": ("equal", "inv_vol"),
        },
        "default_params": {"lb": 7, "k": 5, "rebal_step": 2, "weighting": "inv_vol"},
        "warmup": 30,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": False,
        "required_fields": ("closes", "funding", "qvol_eff", "eligible"),
        "weights_fn": coin_funding_carry,
        "description": "Cross-sectional perp funding carry (dollar-neutral long low/neg funding, short high funding).",
    },
    {
        "name": "ba2_coin_momentum",
        "family_id": "BA2C02",
        "category": "momentum",
        "market": "coin",
        "supported_universe_modes": ("survivor_only", "with_delisted"),
        "axes": {
            "lb": (7, 14, 28, 60),
            "skip": (0, 1, 3),
            "k": (3, 5, 8),
            "rebal_step": (3, 7, 14),
        },
        "default_params": {"lb": 28, "skip": 1, "k": 5, "rebal_step": 7},
        "warmup": 65,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": False,
        "required_fields": ("closes", "qvol_eff", "eligible"),
        "weights_fn": coin_momentum,
        "description": "Skip-recent risk-adjusted cross-sectional momentum L/S.",
    },
    {
        "name": "ba2_coin_short_reversal",
        "family_id": "BA2C03",
        "category": "short_reversal",
        "market": "coin",
        "supported_universe_modes": ("survivor_only", "with_delisted"),
        "axes": {
            "lb": (1, 2, 3, 5),
            "k": (3, 5, 8),
            "rebal_step": (1, 2, 3),
            "vol_norm": (False, True),
        },
        "default_params": {"lb": 2, "k": 5, "rebal_step": 2, "vol_norm": True},
        "warmup": 30,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": False,
        "required_fields": ("closes", "qvol_eff", "eligible"),
        "weights_fn": coin_short_reversal,
        "description": "Short-term (1-5d) cross-sectional mean-reversion L/S.",
    },
    {
        "name": "ba2_coin_volatility",
        "family_id": "BA2C04",
        "category": "volatility",
        "market": "coin",
        "supported_universe_modes": ("survivor_only", "with_delisted"),
        "axes": {
            "vol_win": (10, 20, 40),
            "mode": ("low_vol_ls", "vol_compress_ls"),
            "k": (3, 5, 8),
            "rebal_step": (3, 7, 14),
        },
        "default_params": {"vol_win": 20, "mode": "low_vol_ls", "k": 5, "rebal_step": 7},
        "warmup": 65,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": False,
        "required_fields": ("closes", "qvol_eff", "eligible"),
        "weights_fn": coin_volatility,
        "description": "Low-volatility (BAB) and volatility-compression dollar-neutral L/S.",
    },
    {
        "name": "ba2_coin_volume",
        "family_id": "BA2C05",
        "category": "volume",
        "market": "coin",
        "supported_universe_modes": ("survivor_only", "with_delisted"),
        "axes": {
            "short_win": (3, 5),
            "long_win": (20, 40),
            "mode": ("surge_mom", "amihud_liq"),
            "k": (3, 5, 8),
            "rebal_step": (3, 7),
        },
        "default_params": {"short_win": 3, "long_win": 20, "mode": "surge_mom", "k": 5, "rebal_step": 3},
        "warmup": 45,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": False,
        "required_fields": ("closes", "qvol_eff", "eligible"),
        "weights_fn": coin_volume,
        "description": "Abnormal quote-volume surge directional L/S and Amihud liquidity L/S.",
    },
    {
        "name": "ba2_coin_basis",
        "family_id": "BA2C06",
        "category": "basis",
        "market": "coin",
        "supported_universe_modes": ("survivor_only", "with_delisted"),
        "axes": {
            "lb": (3, 7, 14),
            "direction": ("carry", "mean_rev"),
            "k": (3, 5),
            "rebal_step": (2, 5, 7),
        },
        "default_params": {"lb": 7, "direction": "carry", "k": 5, "rebal_step": 5},
        "warmup": 45,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": False,
        "required_fields": ("closes", "spot_closes", "qvol_eff", "eligible"),
        "weights_fn": coin_basis,
        "description": "Perp-Spot basis carry and basis z-score mean-reversion L/S.",
    },
    {
        "name": "ba2_coin_xs_rank",
        "family_id": "BA2C07",
        "category": "xs_rank",
        "market": "coin",
        "supported_universe_modes": ("survivor_only", "with_delisted"),
        "axes": {
            "lb": (14, 28, 42),
            "disp_q": (0.0, 0.3, 0.5),
            "k": (3, 5, 8),
            "rebal_step": (3, 7),
        },
        "default_params": {"lb": 28, "disp_q": 0.3, "k": 5, "rebal_step": 7},
        "warmup": 65,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": False,
        "required_fields": ("closes", "qvol_eff", "eligible"),
        "weights_fn": coin_xs_rank,
        "description": "Cross-sectional rank-residualized Sharpe (vol & liquidity controlled) with dispersion gate.",
    },
    {
        "name": "ba2_coin_time_seasonality",
        "family_id": "BA2C08",
        "category": "time_seasonality",
        "market": "coin",
        "supported_universe_modes": ("survivor_only", "with_delisted"),
        "axes": {
            "pattern": ("weekend_tilt", "turn_of_month", "midweek_ls"),
            "trend_win": (0, 20, 60),
            "rebal_step": (1,),
            "gross": (0.5, 1.0),
        },
        "default_params": {"pattern": "midweek_ls", "trend_win": 20, "rebal_step": 1, "gross": 1.0},
        "warmup": 65,
        "step_fn": lambda p: int(p["rebal_step"]),
        "long_only": False,
        "required_fields": ("closes", "dates", "qvol_eff", "eligible"),
        "weights_fn": coin_time_seasonality,
        "description": "UTC calendar seasonality (weekend tilt, turn-of-month, midweek beta-rotation L/S).",
    },
)
