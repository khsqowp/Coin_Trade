"""Fixed CR2 cross-sectional signal definitions and neutral portfolio targets."""
import numpy as np
import pandas as pd

MIN_NAMES = 6


def residual(values, controls):
    """Daily rank regression using only observables on the signal date."""
    y = values.replace([np.inf, -np.inf], np.nan).rank(axis=1, pct=True).to_numpy()
    x = [a.rank(axis=1, pct=True).to_numpy() for a in controls]
    result = np.full_like(y, np.nan)
    for day, row in enumerate(y):
        design = np.column_stack([np.ones_like(row), *(a[day] for a in x)])
        good = np.isfinite(row) & np.isfinite(design).all(axis=1)
        if good.sum() >= MIN_NAMES and np.ptp(row[good]) > 0:
            fit = np.linalg.lstsq(design[good], row[good], rcond=None)[0]
            error = row[good] - design[good] @ fit
            if np.ptp(error) > 1e-10:
                result[day, good] = error
    return result


def factors(panel, spot, premium, oi, members=True):
    close = pd.DataFrame(panel.closes[:-1], columns=panel.symbols)
    quote = pd.DataFrame(panel.qvol_eff, columns=panel.symbols).where(lambda x: x > 0)
    ret = np.log(close).diff()
    btc = ret["BTCUSDT"]
    beta = ret.rolling(28).cov(btc).div(btc.rolling(28).var(), axis=0)
    idio = ret - beta.shift(1).mul(btc, axis=0)
    vol = ret.rolling(21).std()
    liquidity = np.log(quote).rolling(21).median()
    funding = pd.DataFrame(panel.funding, columns=panel.symbols).where(close.notna())
    basis = close.div(spot) - 1
    available = close.notna() & (quote.rolling(7).count() >= 6)
    available["BTCUSDT"] = False
    available = available & members
    high = pd.DataFrame(panel.highs, columns=panel.symbols)
    scores = {
        "mom07": (idio.rolling(7).sum(), (vol, liquidity)),
        "mom14": (idio.rolling(14).sum(), (vol, liquidity)),
        "mom28": (idio.rolling(28).sum(), (vol, liquidity)),
        "rev03": (-idio.rolling(3).sum(), (vol, liquidity)),
        "low_vol": (-vol, (beta, liquidity)),
        "low_beta": (-beta, (vol, liquidity)),
        "liquidity": (liquidity, (vol, beta)),
        "funding": (-funding.rolling(7).mean(), (vol, liquidity)),
        "basis": (-basis.rolling(7).median(), (vol, liquidity)),
        "premium": (-premium.rolling(7).median(), (vol, liquidity)),
        "high52w": (close / high.rolling(364).max(), (vol, liquidity)),
        "volume_surge": (np.log(quote).rolling(3).mean() - liquidity.shift(3), (vol, liquidity)),
        "idio_vol": (-idio.rolling(21).std(), (vol, liquidity)),
        "skew": (-idio.rolling(21).skew(), (vol, liquidity)),
        "max_day": (-idio.rolling(21).max(), (vol, liquidity)),
        "oi_change": (np.log(oi).diff(7).clip(-2, 2), (vol, liquidity)),
        "drawdown": (close / close.rolling(42).max(), (vol, liquidity)),
        "downside": (-ret.clip(upper=0).pow(2).rolling(21).mean(), (vol, liquidity)),
    }
    return {key: residual(value.where(available), tuple(c.where(available) for c in controls))
            for key, (value, controls) in scores.items()}, beta.to_numpy(), available.to_numpy()


def portfolio(scores, beta, eligible, mode):
    """Select tails, then enforce both neutrality constraints over selected names."""
    valid = np.isfinite(scores) & eligible
    if mode == "neutral":
        valid &= np.isfinite(beta)
    count = valid.sum(axis=-1, keepdims=True)
    order = np.argsort(np.where(valid, scores, np.inf), axis=-1, kind="stable")
    rank = np.argsort(order, axis=-1)
    k = np.maximum(count // 3, 1)
    top = valid & (rank >= count - k) & (count >= MIN_NAMES)
    if mode == "long":
        return top / k
    bottom = valid & (rank < k) & (count >= MIN_NAMES)
    selected = top | bottom
    raw = top.astype(float) - bottom
    b = np.where(selected, beta, 0)
    centered = np.where(selected, b - b.sum(axis=-1, keepdims=True) / (2 * k), 0)
    var = (centered ** 2).sum(axis=-1, keepdims=True)
    slope = (raw * centered).sum(axis=-1, keepdims=True) / np.maximum(var, 1e-12)
    weights = raw - slope * centered
    gross = np.abs(weights).sum(axis=-1, keepdims=True)
    return np.divide(weights, gross, out=np.zeros_like(weights), where=gross > 1e-10)
