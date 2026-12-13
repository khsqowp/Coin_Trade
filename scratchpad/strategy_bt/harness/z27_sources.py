"""Recover fixed representative tapes and exact K3 target paths."""
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from itertools import zip_longest
import json

import numpy as np

from ba5_common import atomic, data, digest, encode
from rm1b_nav import _naive_daily
from z12_standalone_run import Deadline, read
from z14_run import paired_tape
from z20_merge import inputs as r6_input
from z20_run import prepare as r6
from z21_run import prepare as r7
from z22_run import prepare as r8
from z23_run import prepare as r10
from z25_common import load_bundle
from z25_extract import db_for, payload
from z27_worker import ARMS, TARGETS, root


def roster_subset(rows):
    lanes = defaultdict(list)
    for row in sorted(rows, key=lambda item: item["id"]):
        lanes[row["source"]].append(row)
    order = [row for group in zip_longest(*(lanes[k] for k in sorted(lanes)))
             for row in group if row is not None]
    return [row for row in order[:24] if row["run"] in {"r6", "r7a", "r7b", "r8", "r9", "r10"}]


def prepare_source(rid):
    cache = root().parent
    lane, prepare = {
        "r6": ("z20", r6), "r7a": ("z21", r7), "r7b": ("z21", r7),
        "r8": ("z22", r8), "r9": ("z23", r10), "r10": ("z23", r10),
    }[rid]
    folder = cache / f"{lane}_20261210"
    job = folder / f"job_{rid}"
    if rid == "r6":
        job, declaration = r6_input()
        report, = folder.glob("z20_analysis_*.json")
        sha = json.loads(read(report, 16*1024**2))["manifest_sha256"]
        db = folder / f"staging_{sha}.sqlite3"
    else:
        declaration = json.loads(read(job / "batch.json", 16*1024**2))
        db = folder / "merged.sqlite3"
    run, = (item for item in prepare(job, declaration, Deadline(1800))
            if item.grid.market == "coin")
    return run, db


def replay(row, run, db_path, snapshot):
    with db_for(db_path) as db:
        raw, = db.execute("SELECT payload FROM cells WHERE id=?", (row["id"],)).fetchone()
    base, _, _ = payload(raw)
    ordinal = int(json.loads(raw)["source_ref"])
    if run.expected(ordinal)["cell_id"] != row["id"]:
        raise ValueError("source ID differs")
    panels, benches, _, _ = snapshot
    paths, base_tape = [], None
    for sample, cost, delay in ARMS:
        cell = dict(base, sample=sample, cost=cost, delay=delay)
        panel, _, start, stop = run.evaluate.segment(cell)
        target_panel = panels[sample if sample.startswith("symbol_") else "full"][0]
        if panel.symbols != target_panel.symbols or not panel.dates.equals(target_panel.dates):
            raise ValueError("source and r11 execution axes differ")
        for field in ("opens", "closes", "eligible", "tradable", "retire", "settlements"):
            if not np.array_equal(getattr(panel, field), getattr(target_panel, field)):
                raise ValueError(f"source and r11 {field} differ")
        if "overlay_source" in cell:
            cell["overlay"] = [cell["overlay_source"], *cell["overlay"]]
        nav, tape, _ = run.evaluate.run(cell)
        weights = np.zeros(panel.opens.shape)
        for day, values in tape.items():
            if not start <= day < stop - delay:
                raise ValueError("source tape outside execution segment")
            weights[day] = values
        paths.append(weights)
        if sample == "full" and cost == delay == 1:
            reference = row["reference"]
            actual = paired_tape(nav, benches[reference], "coin", reference)["daily_returns"]
            expected = np.asarray(row["tape"])
            if row["source"] != "z20":
                actual = np.expm1(actual)
            if not np.allclose(expected, actual, atol=5e-12, rtol=0):
                raise ValueError("source daily excess tape differs")
            pair = nav.to_frame("strategy").join(benches["BTC"].rename("btc"), how="inner")
            relative = np.log(pair.strategy / pair.btc).diff()
            dates = _naive_daily(panel.dates)
            base_tape = relative.reindex(dates).to_numpy()
    return paths, base_tape


def clusters(tapes):
    corr = np.corrcoef(tapes)
    labels = list(range(len(tapes)))
    for i in range(len(tapes)):
        for j in range(i):
            if corr[i, j] >= .80:
                previous = labels[i]
                labels = [labels[j] if group == previous else group for group in labels]
    return labels


def export(snapshot):
    bundle, pin = load_bundle(root().parent / "z25_20261214/job_r12/z25_inputs.json")
    selected = roster_subset(bundle["representatives"])
    prepare = lru_cache(maxsize=1)(prepare_source)
    recovered = {}
    for row in sorted(selected, key=lambda item: (item["run"], item["id"])):
        run, db = prepare(row["run"])
        recovered[row["id"]] = replay(row, run, db, snapshot)
        print("replayed", row["source"], row["run"], row["id"][:12], flush=True)
    unique = {}
    for cid, (paths, alpha) in sorted(recovered.items()):
        key = digest(b"".join(matrix.tobytes() for matrix in paths))
        unique.setdefault(key, (cid, paths, alpha))
    fixed = list(unique.values())
    alpha = np.stack([item[2] for item in fixed])
    common = np.isfinite(alpha).all(axis=0)
    if common.sum() < 250:
        raise ValueError("insufficient common BTC TRAIN calendar")
    labels = clusters(alpha[:, common])
    roster = [[item[0], group] for item, group in zip(fixed, labels, strict=True)]
    stream = BytesIO()
    arrays = {f"arm{i}": np.stack([item[1][i] for item in fixed]) for i in range(len(ARMS))}
    np.savez_compressed(stream, alpha=alpha, **arrays)
    meta = dict(roster=roster, bundle_sha256=pin, input_candidates=len(bundle["representatives"]),
                replayed=len(selected), source_pins=bundle["sources"],
                common_days=int(common.sum()), target_sha256=digest(stream.getvalue()))
    atomic(root() / TARGETS, stream.getvalue())
    atomic(root() / "z27_roster.json", encode(meta))
    return meta


def restrict_existing():
    """Drop out-of-round source tapes from the initial replay without rerunning market cells."""
    meta = json.loads(read(root() / "z27_roster.json", 65536))
    bundle, pin = load_bundle(root().parent / "z25_20261214/job_r12/z25_inputs.json")
    if pin != meta["bundle_sha256"]:
        raise ValueError("representative source bundle changed")
    wanted = {row["id"] for row in roster_subset(bundle["representatives"])}
    indices = [i for i, (cid, _) in enumerate(meta["roster"]) if cid in wanted]
    if {meta["roster"][i][0] for i in indices} != wanted:
        raise ValueError("initial replay is missing eligible decision tapes")
    if len(indices) == len(meta["roster"]):
        return
    raw = read(root() / TARGETS, 64*1024**2)
    if digest(raw) != meta["target_sha256"]:
        raise ValueError("initial target SHA differs")
    with np.load(BytesIO(raw), allow_pickle=False) as archive:
        arrays = {name: archive[name][indices] for name in archive.files}
    alpha = arrays["alpha"]
    common = np.isfinite(alpha).all(axis=0)
    membership = clusters(alpha[:, common])
    retained = [[meta["roster"][i][0], group] for i, group in zip(indices, membership, strict=True)]
    out = BytesIO()
    np.savez_compressed(out, **arrays)
    meta.update(roster=retained, excluded_outside_rounds=len(meta["roster"])-len(indices),
                common_days=int(common.sum()), target_sha256=digest(out.getvalue()))
    atomic(root() / TARGETS, out.getvalue())
    atomic(root() / "z27_roster.json", encode(meta))
