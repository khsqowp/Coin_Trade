"""Export fixed Z20–Z23 TRAIN representatives from read-only merged evidence."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from ba5_common import SCOPE, atomic, data, digest, encode
from rm2_null import tape_digest
from z12_standalone_run import prepare as prepare_r3
from z14_run import restore
from z17_audit import Deadline, key, source, spec
from z19_analysis import load_replay
from z20_merge import inputs
from z20_run import prepare as prepare_r6
from z21_design import ARMS
from z25_common import BASELINE, read, validate, window

CACHE = Path("/home/noroot/CODE/Coin_Trade/trading_data/cache")
ROOT = CACHE / "z25_20261214"


def db_for(path):
    return closing(sqlite3.connect(data(path).as_uri() + "?mode=ro&immutable=1", uri=True))


def payload(raw):
    item = json.loads(raw)
    if item["market"] != "coin" or item["status"] != "SCREENED":
        raise ValueError("expected scored coin TRAIN evidence")
    cell = json.loads(item["cell_json"])["cell"]
    evidence = json.loads(item["metrics_json"])
    names = ("benchmarks", "excess_vs_benchmark", "year_metrics", "regime_metrics")
    for entry in evidence["benchmarks"].values():
        window(entry["dates"])
    return cell, evidence, {k: evidence[k] for k in names}


def export_row(cid, lane, run, ref, values, score, details, evidence, discount=0):
    return dict(id=cid, source=lane, run=run, reference=ref, market="coin",
                dates=evidence["benchmarks"][ref]["dates"], tape=list(values),
                tape_sha256=tape_digest(values), prefix_exceedances=score["exceedances"],
                arms=details, dsr_discount=discount)


def early(analysis, folder):
    stats = analysis["statistics"]
    selected = [c["representative"] for c in stats["clusters"]]
    if set(selected) != stats["scores"].keys():
        raise ValueError("Z20 cluster/score inventory differs")
    discount = stats["raw_trials"] - stats["effective"]
    for run in sorted({stats["labels"][cid]["round"] for cid in selected}):
        if run not in ("r3", "r6"):
            raise ValueError("no pinned TRAIN source for Z20 round")
        if run == "r6":
            job, batch = inputs()
            staging = folder / f"staging_{analysis['manifest_sha256']}.sqlite3"
            runner, = prepare_r6(job, batch, Deadline(300))
        else:
            staging = CACHE / "z17_20261210/staging.sqlite3"
            runner = next(r for r in prepare_r3(source(run)[1], spec(run), Deadline(300))
                          if r.grid.market == "coin")
        with db_for(staging) as db:
            for cid in selected:
                if stats["labels"][cid]["round"] != run:
                    continue
                yield early_row(db, runner, run, cid, stats["scores"][cid], discount)


def early_row(db, runner, run, cid, score, discount):
    raw, = db.execute("SELECT payload FROM cells WHERE id=?", (cid,)).fetchone()
    cell, evidence, _ = payload(raw)
    filters, params = ("", ()) if run == "r6" else (" AND round=? AND market='coin'", (run,))
    rows = db.execute("SELECT arm,id FROM arms WHERE coord=?" + filters + " ORDER BY arm",
                      (encode(key(cell)), *params)).fetchall()
    if [arm for arm, _ in rows] != list(range(7)) or rows[0][1] != cid:
        raise ValueError("Z20 arms or base identity differ")
    details = []
    for arm, arm_id in rows:
        raw, = db.execute("SELECT payload FROM cells WHERE id=?", (arm_id,)).fetchone()
        arm_cell, _, report = payload(raw)
        details.append(dict(report, id=arm_id, scenario=[arm_cell[k] for k in ("sample", "cost", "delay")]))
    record, _ = load_replay(run, {"base_id": cid}, "coin", {run: db})
    _, binding, ref, _ = restore(runner, record)
    if ref != score["reference"]:
        raise ValueError("Z20 binding benchmark differs")
    return export_row(cid, "z20", run, ref, binding["daily_returns"], score, details, evidence, discount)


def later(lane, analysis, folder):
    with db_for(folder / "merged.sqlite3") as db:
        for row in analysis["fixed_representatives"]:
            if row["status"] == "KEEP":
                yield later_row(lane, row, analysis["statistics"][row["id"]], db)


def later_row(lane, row, score, db):
    cid = row["id"]
    run, ordinal, base_raw = db.execute(
        "SELECT run,ordinal,payload FROM cells WHERE id=?", (cid,)).fetchone()
    base, evidence, _ = payload(base_raw)
    if (run != row.get("run", "r8") or base["base"] != row["base"] or base["overlay"] != row["overlay"]
            or not base["representative"] or row["btc_symbol_arms_alias"]):
        raise ValueError("representative identity or unsupported alias")
    details = []
    for arm_id, raw in db.execute(
            "SELECT id,payload FROM cells WHERE run=? AND ordinal BETWEEN ? AND ? ORDER BY ordinal",
            (run, ordinal, ordinal + 6)):
        cell, _, report = payload(raw)
        arm = tuple(cell[k] for k in ("sample", "cost", "delay"))
        if (arm != ARMS[len(details)] or cell["base"] != base["base"]
                or cell["overlay"] != base["overlay"]):
            raise ValueError("control arms differ from representative")
        details.append(dict(report, id=arm_id, scenario=arm,
                            comparison=row["arm_metrics"][len(details)]))
    return export_row(cid, lane, run, "BTC", evidence["paired_btc_daily"], score, details, evidence)


def extract():
    pins, rows = {}, []
    for lane in ("z20", "z21", "z22", "z23"):
        folder = data(CACHE / f"{lane}_20261210")
        if lane == "z20":
            path, = folder.glob("z20_analysis_*.json")
        else:
            path = folder / "analysis.json"
        raw = read(path, 16 * 1024**2)
        analysis = json.loads(raw)
        if analysis["g_pass"] != 0:
            raise ValueError("unexpected source G status")
        pins[path.name if lane == "z20" else f"{lane}/{path.name}"] = digest(raw)
        rows.extend(early(analysis, folder) if lane == "z20" else later(lane, analysis, folder))
    merge = read(CACHE / "z23_20261210/merge.json", 65536)
    if json.loads(merge)["shared"]["summary"]["cells_counted_in_denominator"] != BASELINE:
        raise ValueError("baseline merge denominator differs")
    pins["z23/merge.json"] = digest(merge)
    bundle = validate(dict(scope=SCOPE, baseline=BASELINE, sources=pins, representatives=rows))
    output = data(ROOT / "job_r12/z25_inputs.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    atomic(output, encode(bundle))
    print(f"Exported {len(rows)} frozen TRAIN representatives, {output.stat().st_size} bytes", flush=True)


if __name__ == "__main__":
    extract()
