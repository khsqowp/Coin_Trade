"""Two-factor scan: pairs that are individually null but jointly effective.

Each factor is an on/off switch against a base tree. The scan evaluates the base, each
single factor and each pair, every cell returning an aligned daily_excess tape.
Single contrasts use raw alpha as a screen. The pair claim uses a bootstrap p-value on
the interaction contrast (AB - A - B + base), Holm-adjusted over all pairs with the
full admitted denominator as N_total, and requires resolution from the RM2 funnel.
"""
from hashlib import sha256
from itertools import combinations

import numpy as np

from ba6_effective_trials import adjustments
from rm2_funnel import resolution
from rm2_null import bootstrap_mean_null, tape
from s1_search import Recorder


def _seed(label: str) -> int:
    return int.from_bytes(sha256(label.encode()).digest()[:8], "big") % (2**32)


def _tape(result):
    values = result.get("daily_excess")
    if values is None:
        raise ValueError("interaction cells need a daily_excess tape")
    return tape(values)


def _pvalue(contrast, paths, label):
    return bootstrap_mean_null(contrast, paths=paths, seed=_seed(label)).p


def pair_scan(factors, recorder: Recorder, *, alpha=0.05, paths=1999, label="s1"):
    names = tuple(sorted(set(factors)))
    if len(names) < 2 or len(names) != len(factors):
        raise ValueError("need at least two distinct factors")
    if not (0 < alpha < 1) or type(paths) is not int or paths < 1:
        raise ValueError("invalid alpha or path count")
    tapes = {(): _tape(recorder({"factors": []}))}
    for name in names:
        tapes[(name,)] = _tape(recorder({"factors": [name]}))
    pairs = list(combinations(names, 2))
    for pair in pairs:
        tapes[pair] = _tape(recorder({"factors": list(pair)}))
    lengths = {len(values) for values in tapes.values()}
    if len(lengths) != 1:
        raise ValueError("interaction tapes must align")
    base = tapes[()]
    single_p = {name: _pvalue(tapes[(name,)] - base, paths, f"{label}|single|{name}")
                for name in names}
    interaction_p = {}
    for a, b in pairs:
        contrast = tapes[(a, b)] - tapes[(a,)] - tapes[(b,)] + base
        interaction_p[(a, b)] = _pvalue(contrast, paths, f"{label}|pair|{a}|{b}")
    denominator = recorder.ledger.summary()["cells_counted_in_denominator"]
    full = max(denominator, len(pairs))
    needed = resolution(full, len(pairs), alpha)["full_paths"]
    holm = adjustments(interaction_p, full, full)
    rows = []
    for pair in pairs:
        individually_null = all(single_p[name] > alpha for name in pair)
        adjusted = holm[pair][1]
        if needed > paths:
            verdict = "UNRESOLVED"
        elif adjusted <= alpha:
            verdict = "XOR_LIKE" if individually_null else "INTERACTION"
        else:
            verdict = "NULL"
        rows.append({"pair": list(pair), "p_interaction": interaction_p[pair],
                     "holm_interaction": adjusted, "individually_null": individually_null,
                     "p_single": [single_p[pair[0]], single_p[pair[1]]], "verdict": verdict})
    return {"full_denominator": full, "pair_count": len(pairs), "paths": paths,
            "paths_needed": needed, "pairs": rows}
