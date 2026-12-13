"""TRAIN-only p-value diagnostics for matched benchmark returns."""
import numpy as np
from scipy.special import ndtr


def hac_p(values, lag=20):
    if len(values) <= lag:
        return 1.
    centered = values - values.mean()
    var = centered @ centered / len(values)
    for k in range(1, lag+1):
        var += 2 * (1-k/(lag+1)) * (centered[k:] @ centered[:-k]) / len(values)
    return float(ndtr(-values.mean() * np.sqrt(len(values) / var))) if var > 0 else 1.


def intersection_p(nav, benchmarks):
    pvalues = []
    for benchmark in benchmarks.values():
        pair = nav.to_frame("strategy").join(benchmark.rename("benchmark"), how="inner")
        pvalues.append(hac_p(np.diff(np.log(pair.strategy / pair.benchmark))))
    return max(pvalues)
