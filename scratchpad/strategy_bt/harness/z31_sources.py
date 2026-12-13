"""Extract frozen z20-z23 KEEP anchor roster and build deterministic walk-forward grids."""
from collections import defaultdict
from contextlib import closing
from itertools import product, zip_longest
import json
import sqlite3

from ba5_common import atomic, data, digest, encode
from z12_standalone_run import read
from z21_design import BASES
from z31_design import GROUPS, root
from z31_worker import validate_point

CACHE = data("cache")

MOM_DN = (0, -1, 1, -2, 2, -3, 3)
MOM_DT = (0, -8, 8, -16, 16, -24, 24)
MOM_DK = (0, -1, 1)

OV_DW = (0, -2, 2, -5, 5, -10, 10)
OV_DT4 = (0, -4, 4, -8, 8, -16, 16)
OV_DSM = (0, -1, 1, 2)


def _ro_db(path):
    return closing(sqlite3.connect(data(path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True))


def _canonical_core_cell(cell):
    n = int(cell["lookback"])
    tick320 = round(float(cell["threshold"]) * 320)
    if abs(tick320 / 320 - float(cell["threshold"])) > 1e-12:
        raise ValueError(f"threshold not representable in 1/320 ticks: {cell['threshold']}")
    top_k = int(cell.get("top_k", 3))
    combo = tuple(cell["combination"]) if "combination" in cell else tuple(sorted(cell.get("modules", ())))
    return (n, tick320, top_k, combo)


def _canonical_core_base(base_idx):
    n, tick80, top_k, fam = BASES[base_idx]
    return (n, tick80 * 4, top_k, tuple(fam))


def extract_anchors():
    """Extract all 233 pre-fixed KEEP anchors from completed z20-z23 analysis JSONs."""
    pins = {}
    by_group = defaultdict(list)

    # 1. z20 clusters: r3 (G0_r3) and r6 (G1_r6)
    z20_dir = CACHE / "z20_20261210"
    z20_path, = z20_dir.glob("z20_analysis_*.json")
    z20_raw = read(z20_path, 32 * 1024**2)
    z20 = json.loads(z20_raw)
    if z20["g_pass"] != 0:
        raise ValueError("unexpected z20 g_pass")
    pins[f"z20/{z20_path.name}"] = digest(z20_raw)
    sha20 = z20["manifest_sha256"]
    labels20 = z20["statistics"]["labels"]

    with _ro_db(z20_dir / f"staging_{sha20}.sqlite3") as db20, _ro_db(CACHE / "z17_20261210/staging.sqlite3") as db17:
        for ci, cluster in enumerate(z20["statistics"]["clusters"]):
            for cid in sorted(cluster["members"]):
                rd = labels20[cid]["round"]
                if rd == "r6":
                    row = db20.execute("SELECT payload FROM cells WHERE id=?", (cid,)).fetchone()
                    gid = 1
                elif rd == "r3":
                    row = db17.execute("SELECT payload FROM cells WHERE id=?", (cid,)).fetchone()
                    gid = 0
                else:
                    continue
                if row is None:
                    raise ValueError(f"missing z20 cluster member {cid} in {rd}")
                item = json.loads(row[0])
                cell = json.loads(item["cell_json"])["cell"]
                core = _canonical_core_cell(cell)
                point = validate_point((gid, 1, core, ()))
                by_group[gid].append(dict(
                    source_id=cid, source_run=rd, cluster=ci, group=GROUPS[gid], point=point,
                ))

    # 2. z21 (G2_r7), z22 (G3_r8), z23 (G4_r10) KEEP fixed_representatives
    lane_map = (("z21", 2, "btc"), ("z22", 3, "breadth"), ("z23", 4, None))
    for lane, gid, default_src in lane_map:
        folder = CACHE / f"{lane}_20261210"
        path = folder / "analysis.json"
        raw = read(path, 32 * 1024**2)
        doc = json.loads(raw)
        if doc["g_pass"] != 0:
            raise ValueError(f"unexpected {lane} g_pass")
        pins[f"{lane}/analysis.json"] = digest(raw)
        with _ro_db(folder / "merged.sqlite3") as db:
            keeps = [r for r in doc["fixed_representatives"] if r.get("status") == "KEEP"]
            for rec in sorted(keeps, key=lambda item: item["id"]):
                cid = rec["id"]
                row = db.execute("SELECT payload FROM cells WHERE id=?", (cid,)).fetchone()
                if row is None:
                    raise ValueError(f"missing {lane} representative {cid}")
                cell = json.loads(json.loads(row[0])["cell_json"])["cell"]
                base_idx = int(cell["base"])
                if base_idx == 5:
                    continue
                run_id = rec.get("run", "r8")
                src = cell.get("overlay_source") or default_src
                fam, w, tick, sm, st = cell["overlay"]
                tick4 = int(tick) * 2 if run_id == "r10" else int(tick) * 4
                core = _canonical_core_base(base_idx)
                layers = ((src, fam, int(w), tick4, int(sm), int(st)),)
                point = validate_point((gid, 1, core, layers))
                by_group[gid].append(dict(
                    source_id=cid, source_run=run_id, base=base_idx, group=GROUPS[gid], point=point,
                ))

    # Interleave anchors round-robin across the 5 source groups, deduplicating by (core, layers).
    ordered_groups = [
        sorted(by_group[gid], key=lambda rec: (rec["source_run"], rec["source_id"]))
        for gid in range(len(GROUPS))
    ]
    anchors, seen = [], set()
    for batch in zip_longest(*ordered_groups):
        for rec in batch:
            if rec is None:
                continue
            _, _, core, layers = rec["point"]
            key = (core, layers)
            if key in seen:
                continue
            seen.add(key)
            anchors.append(rec)

    meta = dict(
        source_pins=pins,
        anchor_count=len(anchors),
        by_group={GROUPS[gid]: sum(1 for a in anchors if a["point"][0] == gid)
                  for gid in range(len(GROUPS))},
        excluded_running_rounds=["r11", "r12", "r13", "r14", "r15", "r16"],
        anchors=[dict(a, point=list(a["point"])) for a in anchors],
    )
    return anchors, meta


def _neighbors_by_tier(anchor_point):
    """Yield (tier, candidate_point) around one pre-fixed anchor."""
    gid, _, (n, tick, top, combo), layers = anchor_point
    if not layers:
        for dn, dt, dk in product(MOM_DN, MOM_DT, MOM_DK):
            if dn == 0 and dt == 0 and dk == 0:
                continue
            nn, nt, nk = n + dn, tick + dt, top + dk
            if not (5 <= nn <= 60 and -640 <= nt <= 640 and 1 <= nk <= 10):
                continue
            tier = max(abs(dn), abs(dt) // 8, abs(dk))
            if abs(dn) <= 1 and abs(dt) <= 8 and dk == 0:
                tier = 1
            elif tier == 1:
                tier = 2
            yield tier, validate_point((gid, 0, (nn, nt, nk, combo), ()))
    else:
        src, fam, w, t4, sm, st = layers[0]
        for dw, dt4, dsm in product(OV_DW, OV_DT4, OV_DSM):
            if dw == 0 and dt4 == 0 and dsm == 0:
                continue
            nw, nt4, nsm = w + dw, t4 + dt4, sm + dsm
            if not (10 <= nw <= 60 and -88 <= nt4 <= 320 and 1 <= nsm <= 8):
                continue
            w_rank = {0: 0, 2: 1, 5: 2, 10: 3}[abs(dw)]
            t_rank = {0: 0, 4: 1, 8: 2, 16: 3}[abs(dt4)]
            s_rank = {0: 0, 1: 1, 2: 2}[abs(dsm)]
            tier = max(w_rank, t_rank, s_rank)
            yield tier, validate_point((gid, 0, (n, tick, top, combo),
                                        ((src, fam, nw, nt4, nsm, st),)))


def enumerate_candidates(anchors):
    """Deterministic tier-ordered candidate sequence: all anchors -> Moore-1 -> Tier 2 -> Tier 3."""
    points = []
    seen = set()

    # Tier 0: All 233 pre-fixed KEEP anchors first (already round-robin across 5 groups).
    for rec in anchors:
        pt = validate_point(rec["point"])
        key = (pt[2], pt[3])
        if key not in seen:
            seen.add(key)
            points.append(pt)

    # Tiers 1..3: Group-balanced round-robin local neighborhoods.
    tier_buckets = {tier: defaultdict(list) for tier in (1, 2, 3)}
    for rec in anchors:
        pt = validate_point(rec["point"])
        gid = pt[0]
        for tier, cand in _neighbors_by_tier(pt):
            tier_buckets[tier][gid].append(cand)

    for tier in (1, 2, 3):
        lists = [tier_buckets[tier][gid] for gid in range(len(GROUPS))]
        for row in zip_longest(*lists):
            for cand in row:
                if cand is None:
                    continue
                key = (cand[2], cand[3])
                if key in seen:
                    continue
                seen.add(key)
                points.append(cand)
    return points


def load_or_extract():
    root().mkdir(parents=True, exist_ok=True)
    path = root() / "z31_anchors.json"
    if path.is_file():
        meta = json.loads(read(path, 16 * 1024**2))
        anchors = [dict(a, point=validate_point(a["point"])) for a in meta["anchors"]]
        return anchors, meta
    anchors, meta = extract_anchors()
    atomic(path, encode(meta))
    return anchors, meta
