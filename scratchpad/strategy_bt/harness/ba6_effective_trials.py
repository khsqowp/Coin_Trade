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
    # Holm must retain at least as many hypotheses as there are observed p-values.
    effective_holm = max(effective, len(raw))
    return dict(zip(ids, zip(bonferroni_adjust(raw, full), holm_adjust(raw, full),
                             bonferroni_adjust(raw, effective), holm_adjust(raw, effective_holm))))


def dsr(row, trials):
    metrics = row.get("metrics") or {}
    ann = 365 if row["market"] == "coin" else 252
    tape = row.get("daily_returns")
    if tape is not None and len(tape) >= 3:
        r = np.asarray(tape, dtype=float)
        if not np.isfinite(r).all() or (r < -1).any() or r.std(ddof=1) <= 1e-12:
            return 0.0
        z = (r - r.mean()) / r.std(ddof=1)
        args = (math.sqrt(ann) * r.mean() / r.std(ddof=1), len(r),
                (z**3).mean(), (z**4).mean() - 3)
    else:
        args = tuple(metrics.get(key) for key in ("sharpe", "n_obs", "skew", "ex_kurt"))
        if (any(type(x) not in (float, int) or not math.isfinite(x) for x in args)
                or type(args[1]) is not int or args[3] < -2):
            return 0.0
    return deflated_sharpe_ratio(*args, trials, ann_factor=ann)["dsr"]
