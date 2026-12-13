"""Freeze prior KEEP tapes and build the prespecified hedge enumeration."""
from io import BytesIO
from itertools import product
import json

import numpy as np

from ba5_common import digest, encode
from z12_standalone_run import Deadline, read
from z23_make_job import parent_asset
from z27_run import prepare as prepare14
from z27_worker import TARGETS as TARGET14, allocate, coefficients
from z29_worker import ARMS, HEDGE, MA, SPIKE, TRIM, VOL, TARGET_CAP, root


def sources():
    folder = root().parent / "z27_20261214"
    job = folder / "job_r14"
    declaration = json.loads(parent_asset(job, "batch.json"))
    prior, = prepare14(job, declaration, Deadline(600))
    raw = read(folder / "z27_analysis.json", 16*1024**2)
    analysis = json.loads(raw)
    if analysis["g_pass"] or analysis["keep_count"] != len(analysis["keep"]):
        raise ValueError("invalid r14 KEEP roster")
    ev = prior.evaluate
    tapes = {cid: tuple(path[i] for path in ev.paths)
             for i, (cid, _) in enumerate(prior.grid.plan.roster)}
    for record in analysis["keep"]:
        ordinal = record["setting"] * len(ARMS)
        cell = prior.grid.cell(ordinal)
        cid = record["id"]
        if (prior.expected(ordinal)["cell_id"] != cid or
                cell["representatives"] != record["representatives"] or cell["rule"] != record["rule"]):
            raise ValueError("r14 KEEP identity differs")
        members = cell["members"]
        weights = coefficients(cell["rule"], [ev.groups[i] for i in members],
                               ev.iv[members], ev.regimes)
        tapes[cid] = tuple(allocate(path[members], weights) for path in ev.paths)
    unique = {}
    for cid, paths in sorted(tapes.items()):
        key = digest(b"".join(path.tobytes() for path in paths))
        unique.setdefault(key, (cid, paths))
    fixed = list(unique.values())
    output = BytesIO()
    np.savez_compressed(output, **{f"arm{i}": np.stack([item[1][i] for item in fixed])
                                  for i in range(len(ARMS))})
    if output.tell() > TARGET_CAP:
        raise ValueError("frozen tapes exceed cap")
    return output.getvalue(), [cid for cid, _ in fixed], dict(
        r6_r10=len(prior.grid.plan.roster), r14=analysis["keep_count"], unique=len(fixed),
        r14_analysis_sha256=digest(raw), source_tapes_sha256=digest(parent_asset(job, TARGET14)))


def points(regimes, count):
    # Constant overlays first, cyclic across bases. Then a reproducible
    # interleaving across base strategies over the nondegenerate regime grid.
    for hedge, base in product(HEDGE[1:], range(count)):
        yield (base, 0, 0, 0, 0, hedge)
    unique = {}
    for ma, vol, spike in product(MA, VOL, SPIKE):
        mask = regimes.mask(ma, vol, spike)
        if mask.any() and not np.array_equal(mask, regimes.always):
            unique.setdefault(np.packbits(mask).tobytes(), (ma, vol, spike))
    candidates = ((*regime, trim, hedge) for regime in unique.values()
                  for trim, hedge in product(TRIM, HEDGE)
                  if (trim or hedge) and not (hedge == 100 and trim))
    for coordinate in sorted(candidates, key=lambda p: digest(encode(p))):
        for base in range(count):
            yield (base, *coordinate)
