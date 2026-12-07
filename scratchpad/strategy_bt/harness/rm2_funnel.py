"""RM2 statistical decisions for precomputed evidence. No market data I/O."""
from dataclasses import dataclass
from fractions import Fraction
import math

from ba6_effective_trials import ReturnSample, adjustments, dsr
from rm2_null import NullResult, tape, tape_digest


def resolution(n, n_eff, alpha=0.05):
    """Minimum B such that 1/(B+1) <= alpha/m, including Holm's first step."""
    if type(n) is not int or type(n_eff) is not int or not 1 <= n_eff <= n:
        raise ValueError("invalid denominators")
    if not math.isfinite(alpha) or not 0 < alpha < 1:
        raise ValueError("invalid alpha")
    exact_alpha = Fraction(str(alpha))
    return {key: math.ceil(m / exact_alpha) - 1
            for key, m in (("full_paths", n), ("effective_paths", n_eff))}


def screen(effects, plateau, *, limit, minimum, plateau_min=0.70):
    """Rank only discovery inputs, with deterministic tie-breaking."""
    if (effects.keys() != plateau.keys() or type(limit) is not int or limit < 1
            or not math.isfinite(minimum) or minimum <= 0 or not 0 < plateau_min <= 1):
        raise ValueError("invalid screening contract")
    eligible = [cid for cid, effect in effects.items()
                if math.isfinite(effect) and effect >= minimum
                and plateau_min <= plateau[cid] <= 1]
    return tuple(sorted(eligible, key=lambda cid: (-effects[cid], cid))[:limit])


@dataclass(frozen=True)
class TrialFamily:
    """Frozen roster and raw budget. Failed or absent results stay in the family."""
    roster: tuple[str, ...]
    total: int
    reuse_discovery: bool
    alpha: float = 0.05

    def __post_init__(self):
        if (type(self.roster) is not tuple or not self.roster
                or any(not isinstance(cid, str) or not cid for cid in self.roster)
                or len(set(self.roster)) != len(self.roster)
                or type(self.reuse_discovery) is not bool
                or type(self.total) is not int or self.total < len(self.roster)):
            raise ValueError("invalid frozen family")
        resolution(self.total, 1, self.alpha)


def _valid_null(result, minimum_paths, method, digest, length):
    return (isinstance(result, NullResult) and type(result.paths) is int
            and result.method == method and result.tape_sha256 == digest
            and type(result.block_length) is int and 1 <= result.block_length <= length // 4
            and type(result.exceedances) is int and result.paths >= minimum_paths
            and 0 <= result.exceedances <= result.paths
            and result.p == (result.exceedances + 1) / (result.paths + 1))


def confirm(family, nulls, calibration_rows, score_rows):
    """Require both bootstrap nulls; use raw Holm for claims and BA6 DSR as a gate.

    Rows used for estimating N_eff must be frozen discovery evidence. Missing
    population rows are counted as singleton trials by BA6.
    """
    roster = set(family.roster)
    if (nulls.keys() - roster or score_rows.keys() - roster
            or len(calibration_rows) > family.total
            or (not family.reuse_discovery and calibration_rows.keys() - roster)):
        raise ValueError("evidence outside declared family")
    raw = family.total if family.reuse_discovery else len(roster)
    sample = ReturnSample()
    for cid, row in calibration_rows.items():
        sample.add(cid, row)
    effective = sample.estimate(raw)["effective_trials"]
    minimum = resolution(raw, effective, family.alpha)["full_paths"]
    sufficient = dict.fromkeys(family.roster, False)
    for cid in family.roster:
        pair = nulls.get(cid, ())
        values = score_rows.get(cid, {}).get("daily_returns")
        if len(pair) != 2 or values is None:
            continue
        try:
            values = tape(values)
        except (TypeError, ValueError):
            continue
        digest = tape_digest(values)
        sufficient[cid] = all(_valid_null(result, minimum, method, digest, len(values))
                              for result, method in zip(pair, ("stationary", "fixed")))
    pvalues = {cid: max(result.p for result in nulls[cid]) if sufficient[cid] else 1.0
               for cid in family.roster}
    adjusted = adjustments(pvalues, raw, effective)
    scores = {}
    for cid, (bonf, holm, eff_bonf, eff_holm) in adjusted.items():
        score = dsr(score_rows[cid], effective) if sufficient[cid] else 0.0
        scores[cid] = dict(p=pvalues[cid], resolved=sufficient[cid], bonferroni=bonf,
                           holm=holm, effective_bonferroni=eff_bonf,
                           effective_holm=eff_holm, dsr=score,
                           passed=holm <= family.alpha and score >= 1 - family.alpha)
    return dict(cells_counted_in_denominator=raw, effective_trials=effective,
                effective_adjustment_floor=max(effective, len(roster)),
                screening_cells=family.total, frozen_candidates=len(roster),
                minimum_paths=minimum, scores=scores)


def replicated_confirmation(family, calibration_rows, primary, replication):
    """Require both prespecified slices. Each slice is (nulls, score_rows)."""
    first = confirm(family, primary[0], calibration_rows, primary[1])
    second = confirm(family, replication[0], calibration_rows, replication[1])
    passed = {cid: first["scores"][cid]["passed"] and second["scores"][cid]["passed"]
              for cid in family.roster}
    return dict(primary=first, replication=second, passed=passed,
                cells_counted_in_denominator=first["cells_counted_in_denominator"])


def holdout_family(confirmed_ids, *, alpha=0.05):
    """Freeze every finalist before a separately authorized, once-only test."""
    ids = tuple(sorted(confirmed_ids))
    return TrialFamily(ids, len(ids), False, alpha)
