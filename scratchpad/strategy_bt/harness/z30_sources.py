"""Extract and SHA-pin the 46 r6-r10 KEEP anchors and PIT coin TRAIN liquidity."""
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import sqlite3

import numpy as np

from ba2_loaders import COIN_TRAIN_CUTOFF_MS, load_coin_universe
from ba5_common import atomic, data, digest, encode
from z8_inputs import unpack
from z12_standalone_run import read
from z21_design import BASES, SNAPSHOT
from z23_make_job import parent_asset
from z25_common import load_bundle

LIQUIDITY = "z30_liquidity.npz"
LIQUIDITY_CAP = 8 * 1024**2
Z20_ANALYSIS = "z20_analysis_bc17955c1246993005668248c46ca4f8088c94989c57f171815ab8ef85047d9e.json"


def root():
    return data("cache/z30_20261214")


def _ro_db(path):
    return closing(sqlite3.connect(data(path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True))


def _normalize_anchor(rep, cell):
    source, run, cid = rep["source"], rep["run"], rep["id"]
    if source == "z20":
        combo = tuple(cell.get("combination") or cell.get("modules") or ())
        core = [int(cell["lookback"]), round(float(cell["threshold"]) * 320), int(cell["top_k"]), list(combo)]
        overlay = None
    else:
        base_idx = int(cell["base"])
        n, tick80, top, combo = BASES[base_idx]
        core = [int(n), int(tick80) * 4, int(top), list(combo)]
        ov_src = cell.get("overlay_source") or ("breadth" if source == "z22" else "btc")
        family, window, tick, smooth, steps = cell["overlay"]
        tick_x2 = int(tick) if run == "r10" else int(tick) * 2
        overlay = [str(ov_src), str(family), int(window), int(tick_x2), int(smooth), int(steps)]
    return dict(id=cid, source=source, run=run, core=core, overlay=overlay)


def _order_anchors(rows):
    """Interleave z20/z21/z22/z23 so early anchors span all lanes, bases, and overlay families."""
    by_source = {k: [] for k in ("z20", "z21", "z22", "z23")}
    for row in rows:
        by_source[row["source"]].append(row)
    # z20: r6 cluster first, then r3 clusters
    by_source["z20"].sort(key=lambda r: (0 if r["run"] == "r6" else 1, r["id"]))
    # z21: order so first 5 cover all 5 overlay families AND all 5 bases
    z21_order = [("ma", 0), ("trend", 1), ("drawdown", 2), ("vol", 3), ("combo", 4)]
    z21_pri = {k: i for i, k in enumerate(z21_order)}
    base_lookup = {tuple(BASES[i][:3]): i for i in range(5)}
    def z21_key(r):
        n, t320, top, _ = r["core"]
        bi = base_lookup[(n, t320 // 4, top)]
        fam = r["overlay"][1]
        return (z21_pri.get((fam, bi), 100), bi, fam, r["id"])
    by_source["z21"].sort(key=z21_key)
    # z22: alternate ma and high across distinct bases
    z22_pri = {("ma", 1): 0, ("high", 0): 1, ("ma", 4): 2, ("high", 3): 3, ("high", 1): 4}
    def z22_key(r):
        n, t320, top, _ = r["core"]
        bi = base_lookup[(n, t320 // 4, top)]
        return (z22_pri.get((r["overlay"][1], bi), 100), r["id"])
    by_source["z22"].sort(key=z22_key)
    # z23: first 3 cover distinct families (trend, ma, drawdown), then sorted by id
    z23_seen = set()
    z23_head, z23_tail = [], []
    fam_rank = {"trend": 0, "ma": 1, "drawdown": 2}
    for r in sorted(by_source["z23"], key=lambda x: (fam_rank.get(x["overlay"][1], 9), x["id"])):
        fam = r["overlay"][1]
        if fam not in z23_seen:
            z23_seen.add(fam)
            z23_head.append(r)
        else:
            z23_tail.append(r)
    by_source["z23"] = z23_head + sorted(z23_tail, key=lambda x: x["id"])

    ordered = []
    buckets = [by_source[k] for k in ("z20", "z21", "z22", "z23")]
    max_len = max(len(b) for b in buckets)
    for i in range(max_len):
        for b in buckets:
            if i < len(b):
                ordered.append(b[i])
    return ordered


def extract_anchors():
    cache = root().parent
    bundle, bundle_sha = load_bundle(cache / "z25_20261214/job_r12/z25_inputs.json")
    analysis_pins = {}
    z20_raw = read(cache / "z20_20261210" / Z20_ANALYSIS, 16 * 1024**2)
    z20_doc = json.loads(z20_raw)
    analysis_pins["z20"] = digest(z20_raw)
    z20_ids = {c["representative"] for c in z20_doc["statistics"]["clusters"]}
    keep_ids = set(z20_ids)
    for lane in ("z21", "z22", "z23"):
        raw = read(cache / f"{lane}_20261210/analysis.json", 32 * 1024**2)
        doc = json.loads(raw)
        if doc["g_pass"] != 0:
            raise ValueError(f"unexpected g_pass in {lane}")
        analysis_pins[lane] = digest(raw)
        keep_ids.update(r["id"] for r in doc["fixed_representatives"] if r["status"] == "KEEP")
    bundle_ids = {r["id"] for r in bundle["representatives"]}
    if bundle_ids != keep_ids:
        raise ValueError(f"z25 bundle IDs differ from z20-z23 KEEP representatives: {len(bundle_ids)} vs {len(keep_ids)}")

    dbs = {
        "r3": cache / "z17_20261210/staging.sqlite3",
        "r6": cache / f"z20_20261210/staging_{z20_doc['manifest_sha256']}.sqlite3",
        "r7a": cache / "z21_20261210/merged.sqlite3",
        "r7b": cache / "z21_20261210/merged.sqlite3",
        "r8": cache / "z22_20261210/merged.sqlite3",
        "r10": cache / "z23_20261210/merged.sqlite3",
    }
    rows = []
    for run in sorted({r["run"] for r in bundle["representatives"]}):
        with _ro_db(dbs[run]) as db:
            for rep in bundle["representatives"]:
                if rep["run"] != run:
                    continue
                fetched = db.execute("SELECT payload FROM cells WHERE id=?", (rep["id"],)).fetchone()
                if fetched is None:
                    raise ValueError(f"missing representative {rep['id']} in {run}")
                item = json.loads(fetched[0])
                cell = json.loads(item["cell_json"])["cell"]
                rows.append(_normalize_anchor(rep, cell))
    ordered = _order_anchors(rows)
    if len(ordered) != 46 or len({r["id"] for r in ordered}) != 46:
        raise ValueError("expected 46 unique KEEP anchors")
    return ordered, dict(bundle_sha256=bundle_sha, analysis_pins=analysis_pins)


def build_liquidity(snapshot_bytes):
    panels, _, _, _ = unpack(snapshot_bytes, "coin")
    panel, _ = panels["full"]
    source = load_coin_universe("with_delisted")
    if tuple(source.symbols) != tuple(panel.symbols) or not source.dates.equals(panel.dates):
        raise ValueError("BA2 coin universe does not match frozen Z8 snapshot")
    dates_ms = panel.dates[:-1].as_unit("ms").asi8.astype(np.int64)
    if int(dates_ms.max()) > COIN_TRAIN_CUTOFF_MS:
        raise ValueError("liquidity dates exceed coin TRAIN cutoff")
    qvol_eff = np.asarray(source.qvol_eff, dtype=np.float64)
    if qvol_eff.shape != (len(dates_ms), len(panel.symbols)):
        raise ValueError("unexpected qvol_eff shape")
    tradable_days = panel.tradable[:-1]
    if np.any(tradable_days & (~np.isfinite(qvol_eff) | (qvol_eff <= 0.0))):
        raise ValueError("missing or nonpositive qvol_eff on tradable coin-day")
    # Zero out non-tradable entries explicitly so only tradable positive volumes are stored.
    qvol_clean = np.where(tradable_days, qvol_eff, np.nan)
    symbols_arr = np.asarray([s.encode("ascii") for s in panel.symbols], dtype="S24")
    buf = BytesIO()
    np.savez_compressed(buf, dates_ms=dates_ms, symbols=symbols_arr, qvol_eff=qvol_clean)
    blob = buf.getvalue()
    if len(blob) > LIQUIDITY_CAP:
        raise ValueError("z30_liquidity.npz exceeds size cap")
    meta = dict(
        file=LIQUIDITY,
        bytes=len(blob),
        sha256=digest(blob),
        rows=int(qvol_clean.shape[0]),
        symbols=int(qvol_clean.shape[1]),
        first_date=str(panel.dates[0].date()),
        last_complete_date=str(panel.dates[-2].date()),
        tradable_positive_cells=int(tradable_days.sum()),
        ba2_provenance=source.provenance,
    )
    return blob, meta


def main():
    root().mkdir(parents=True, exist_ok=True)
    parent = root().parent / "z24_20261214/job_r11"
    snapshot = parent_asset(parent, SNAPSHOT)
    anchors, pins = extract_anchors()
    liq_blob, liq_meta = build_liquidity(snapshot)
    atomic(root() / LIQUIDITY, liq_blob)
    out = dict(anchors=anchors, pins=pins, liquidity=liq_meta, snapshot_sha256=digest(snapshot))
    atomic(root() / "z30_sources.json", encode(out))
    print(json.dumps(dict(
        anchors=len(anchors),
        first_16=[(i, a["source"], a["run"], a["id"][:10], a["overlay"][:2] if a["overlay"] else None)
                  for i, a in enumerate(anchors[:16])],
        liquidity_bytes=liq_meta["bytes"],
        liquidity_sha256=liq_meta["sha256"],
    ), indent=2))


if __name__ == "__main__":
    main()
