"""Bounded and deterministic complete-link clustering of aligned return tapes."""
from collections import defaultdict
from hashlib import sha256
import heapq
import math

import numpy as np

from ba2_eval import bonferroni_adjust, deflated_sharpe_ratio, holm_adjust


class ReturnSample:
    """Keep the lowest stable hash priorities regardless of shard/row order."""

    def __init__(self, capacity=256):
        if type(capacity) is not int or not 1 <= capacity <= 1024:
            raise ValueError("return sample capacity out of range")
        self.capacity = capacity
        self.heap = []
        self.usable = 0

    def add(self, identity, row):
        tape, calendar = row.get("daily_returns"), row.get("return_calendar_id")
        if (not isinstance(calendar, str) or not calendar or tape is None or len(tape) < 30):
            return
        priority = int.from_bytes(sha256(identity.encode()).digest(), "big")
        values = np.asarray(tape, dtype=float)
        if not np.isfinite(values).all() or (values < -1).any():
            return
        centered = values - values.mean()
        scale = np.linalg.norm(centered)
        if scale <= 1e-12:
            return
        self.usable += 1
        item = (-priority, identity, (row["market"], row["start"], row["end"],
                                      calendar, len(values)), centered / scale)
        if len(self.heap) < self.capacity:
            heapq.heappush(self.heap, item)
        elif item[:2] > self.heap[0][:2]:
            heapq.heapreplace(self.heap, item)

    def estimate(self, total, threshold=0.70):
        groups = defaultdict(list)
        for _, identity, calendar, values in sorted(self.heap, key=lambda item: item[1]):
            groups[calendar].append((identity, values))
        if not len(self.heap) <= self.usable <= total or not 0 < threshold <= 1:
            raise ValueError("invalid correlation trial population")
        clusters = []
        for tapes in groups.values():
            matrix = np.stack([values for _, values in tapes])
            similarity = matrix @ matrix.T
            members = []
            for index in range(len(tapes)):
                for cluster in members:
                    if np.all(similarity[index, cluster] >= threshold - 1e-12):
                        cluster.append(index)
                        break
                else:
                    members.append([index])
            clusters.extend([tapes[i][0] for i in cluster] for cluster in members)
        return {"effective_trials": total - len(self.heap) + len(clusters),
                "usable_aligned_tapes": self.usable, "sampled_tapes": len(self.heap),
                "correlation_threshold": threshold, "sample_clusters": sorted(clusters)}


def adjustments(p_by_id, full, effective):
    ids = sorted(p_by_id)
    raw = [p_by_id[cid] for cid in ids]
    if (type(full) is not int or type(effective) is not int
            or full < max(1, len(raw)) or effective < 1 or effective > full):
        raise ValueError("invalid trial denominators")
    # Both effective Bonferroni and Holm share the same denominator floor (>= len(raw))
    # so effective_holm <= effective_bonferroni <= full_bonferroni always holds.
    effective_holm = max(effective, len(raw))
    return dict(zip(ids, zip(bonferroni_adjust(raw, full), holm_adjust(raw, full),
                             bonferroni_adjust(raw, effective_holm),
                             holm_adjust(raw, effective_holm))))


def _is_finite_real(value):
    return type(value) in (int, float) and math.isfinite(value)


def dsr(row, trials):
    if type(trials) is not int or trials < 1:
        return 0.0
    metrics = row.get("metrics") or {}
    ann = 365 if row["market"] == "coin" else 252
    tape = row.get("daily_returns")
    if tape is not None:
        if len(tape) < 3:
            return 0.0
        r = np.asarray(tape, dtype=float)
        if not np.isfinite(r).all() or (r < -1).any():
            return 0.0
        sd = float(r.std(ddof=1))
        if sd <= 1e-12:
            return 0.0
        mu = float(r.mean())
        z = (r - mu) / sd
        tape_sharpe = math.sqrt(ann) * mu / sd
        tape_n = len(r)
        tape_skew = float((z**3).mean())
        tape_kurt = float((z**4).mean() - 3.0)
        m_sharpe = metrics.get("sharpe")
        if m_sharpe is not None and (not _is_finite_real(m_sharpe)
                                     or not math.isclose(tape_sharpe, float(m_sharpe), rel_tol=0.02, abs_tol=0.02)):
            return 0.0
        m_n = metrics.get("n_obs")
        if m_n is not None and (type(m_n) is not int or m_n != tape_n):
            return 0.0
        m_skew = metrics.get("skew")
        if m_skew is not None and (not _is_finite_real(m_skew)
                                   or not math.isclose(tape_skew, float(m_skew), rel_tol=0.05, abs_tol=0.10)):
            return 0.0
        m_kurt = metrics.get("ex_kurt")
        if m_kurt is not None and (not _is_finite_real(m_kurt)
                                   or not math.isclose(tape_kurt, float(m_kurt), rel_tol=0.05, abs_tol=0.25)):
            return 0.0
        args = (tape_sharpe, tape_n, tape_skew, tape_kurt)
    else:
        args = tuple(metrics.get(key) for key in ("sharpe", "n_obs", "skew", "ex_kurt"))
        if any(not _is_finite_real(x) for x in args) or type(args[1]) is not int or args[1] < 3:
            return 0.0
    sharpe_ann, n_obs, skew, ex_kurt = args
    # Pearson's inequality (with finite-sample ddof=1 allowance) and positive DSR variance factor.
    if ex_kurt < -2.0 or ex_kurt + 2.0 < skew * skew - 2.0 / n_obs - 1e-9:
        return 0.0
    sr_bar = float(sharpe_ann) / math.sqrt(ann)
    denom_inner = 1.0 - float(skew) * sr_bar + ((float(ex_kurt) + 2.0) / 4.0) * (sr_bar ** 2)
    if not math.isfinite(denom_inner) or denom_inner <= 1e-6:
        return 0.0
    return deflated_sharpe_ratio(*args, trials, ann_factor=ann)["dsr"]
