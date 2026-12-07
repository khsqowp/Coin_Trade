"""One-sided null for aligned daily net log excess returns."""
from dataclasses import dataclass
from hashlib import sha256
from numbers import Integral

import numpy as np


@dataclass(frozen=True)
class NullResult:
    p: float
    exceedances: int
    paths: int
    block_length: int
    method: str
    tape_sha256: str = ""


def tape(values):
    values = np.asarray(values, dtype=float)
    if values.ndim != 1 or values.size < 30 or not np.isfinite(values).all():
        raise ValueError("need at least 30 finite daily observations")
    return values


def tape_digest(values):
    return sha256(tape(values).astype("<f8", copy=False).tobytes()).hexdigest()


def auto_block_length(values):
    """Dependence heuristic: cube-root baseline scaled by initial absolute ACF."""
    values = tape(values)
    centered = values - values.mean()
    energy = centered @ centered
    dependence = 1.0
    if energy > 0:
        for lag in range(1, min(30, len(values) // 4) + 1):
            rho = abs(float(centered[lag:] @ centered[:-lag] / energy))
            if rho < 1.96 / np.sqrt(len(values)):
                break
            dependence += 2 * rho
    return int(np.clip(np.ceil(len(values) ** (1 / 3) * dependence ** (2 / 3)),
                       2, len(values) // 4))


def _path_sums(prefix, n, size, length, method, rng):
    remaining = np.full(size, n)
    totals = np.zeros(size)
    active = np.arange(size)
    while active.size:
        starts = rng.integers(n, size=active.size)
        lengths = rng.geometric(1 / length, active.size) if method == "stationary" else length
        lengths = np.minimum(remaining[active], lengths)
        totals[active] += prefix[starts + lengths] - prefix[starts]
        remaining[active] -= lengths
        active = active[remaining[active] > 0]
    return totals


def bootstrap_mean_null(values, *, paths, seed, method="stationary", block_length=None):
    """Center the tape at zero and resample circular blocks with replacement."""
    values = tape(values)
    n = len(values)
    if method not in {"stationary", "fixed"} or type(paths) is not int or paths < 1:
        raise ValueError("invalid bootstrap method or path count")
    if not isinstance(seed, Integral) or isinstance(seed, bool) or seed < 0:
        raise ValueError("explicit nonnegative integer seed required")
    length = auto_block_length(values) if block_length is None else block_length
    if type(length) is not int or not 1 <= length <= n // 4:
        raise ValueError("invalid block length")
    mean = values.mean()
    centered = values - mean
    prefix = np.r_[0.0, np.cumsum(np.tile(centered, 2))]
    rng = np.random.default_rng(seed)
    exceedances = 0
    for start in range(0, paths, 4096):
        sums = _path_sums(prefix, n, min(4096, paths - start), length, method, rng)
        exceedances += int(np.count_nonzero(sums >= n * mean))
    # A constant tape cannot estimate null variability.
    if np.ptp(values) == 0:
        exceedances = paths
    return NullResult((exceedances + 1) / (paths + 1), exceedances, paths, length, method,
                      tape_digest(values))


def circular_timing_p(exposure, asset_returns):
    """Exact timing reference for the uncosted scalar exposure-payoff fixture."""
    exposure, asset_returns = tape(exposure), tape(asset_returns)
    if exposure.shape != asset_returns.shape:
        raise ValueError("timing tapes must align")
    shifts = np.fft.irfft(np.fft.rfft(asset_returns) * np.conj(np.fft.rfft(exposure)),
                          n=len(exposure))
    # Identity and numerical ties are counted in the tail.
    tolerance = 32 * np.finfo(float).eps * np.abs(shifts).max()
    return float(np.mean(shifts >= shifts[0] - tolerance))
