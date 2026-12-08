"""Verify Z8 Parquet parts and reconcile admitted IDs in ky_store."""
from collections import Counter
from contextlib import contextmanager
import fcntl
import json
import signal

from ba5_common import MAX_PART, SCOPE, atomic, data, digest, encode
from y2_store import KnowledgeStore
from z2_backfill_y3 import build_trial_ledger


class LedgerStore(KnowledgeStore):
    @contextmanager
    def _locked(self):
        with data(self.lock_path).open("a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def commit_rows(self, rows, budget):
        if not rows:
            return 0
        budget.check(collecting=True, seconds=10)
        # Let the part, manifest and sidecar finish one transaction before handling the timer.
        mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGALRM})
        try:
            return self.append("cells", rows)
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)


def row_for(row, batch, name):
    cell = json.loads(row["cell"])
    evidence = json.loads(row["evidence"] or "{}")
    state = {"ok": "SCREENED", "failed": "FAILED", "missing": "UNTESTED"}[row["status"]]
    return dict(key=row["cell_id"], v2=row["v2"], versions_json=row["versions"],
                cell_json=encode({"cell": cell, "modules": cell.get("modules", [])}).decode(), data_hash=row["data_hash"],
                scenario_json=encode({k: cell[k] for k in ("sample", "cost", "delay")}).decode(),
                scope="z8:" + row["market"], market=row["market"], status=state,
                failure_code="EXECUTION" if state == "FAILED" else "",
                excess=evidence.get("excess_vs_benchmark"),
                excess_json=encode({"error": row["error"]}).decode(),
                metrics_json=encode(evidence).decode(),
                regime_json=encode(evidence.get("regime_metrics", {})).decode(),
                benchmarks_json=encode(evidence.get("benchmarks", {})).decode(),
                research_status=SCOPE, validation_status=state, denominator=True,
                space_member=False, identity_kind="v2_recorded",
                source=batch + "/" + name, source_ref=str(row["ordinal"]))


def bounded_read(path):
    with data(path).open("rb") as handle:
        blob = handle.read(MAX_PART + 1)
    if len(blob) > MAX_PART:
        raise ValueError("oversize Z8 checkpoint")
    return blob


def collect_parts(run, output, *, store=None, collecting=True):
    guard = lambda: run.budget.check(collecting=collecting)
    guard()
    output = data(output)
    output.mkdir(parents=True, exist_ok=True)
    published = set(store.keys("results/")) if store is not None else set()
    rows, inventory = [], {}
    for group in range(run.grid.groups):
        guard()
        name = run.part(group)
        key = "results/" + name
        target = data(output / name)
        local = bounded_read(target) if target.exists() else None
        if key in published:
            blob = store.get(key, MAX_PART)
            if local is not None and local != blob:
                raise ValueError("local and published Z8 checkpoints conflict")
        else:
            blob = local
        if blob is None:
            part = [dict(run.expected(i), status="missing", evidence=None, error=None)
                    for i in run.grid.ordinals(group)]
        else:
            part = run.decode(blob, group)
            guard()
            if local is None:
                atomic(target, blob)
            inventory[name] = dict(bytes=len(blob), sha256=digest(blob), rows=len(part))
        rows.extend(part)
    if len({row["cell_id"] for row in rows}) != len(rows):
        raise ValueError("duplicate Z8 identities within declared run")
    return rows, inventory


def merge(runs, output, *, store=None, knowledge_root=None, extra_rows=()):
    runs = tuple(runs)
    if not runs or any(run.budget != runs[0].budget for run in runs):
        raise ValueError("merge requires one shared run budget")
    budget = runs[0].budget
    budget.check(collecting=True)
    output = data(output)
    all_rows, inventories = [], {}
    for run in runs:
        rows, inventory = collect_parts(run, output, store=store)
        inventories[run.batch] = inventory
        all_rows.extend(row_for(row, run.batch, run.part(row["ordinal"] // run.grid.group_size))
                        for row in rows)
    all_rows.extend(extra_rows)
    if len({row["key"] for row in all_rows}) != len(all_rows):
        raise ValueError("duplicate Z8 merge identity")
    knowledge = LedgerStore(knowledge_root)
    with data(knowledge.root / ".z8_merge.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        budget.check(collecting=True)
        previous = knowledge.latest("cells")
        updates = []
        for row in all_rows:
            prior = previous.get(row["key"])
            if prior is None or prior["status"] == "UNTESTED" and row["status"] != "UNTESTED":
                updates.append(row)
            elif prior["status"] != "STALE" and row["status"] != "UNTESTED":
                fields = ("status", "v2", "data_hash", "metrics_json", "excess_json")
                if any(prior[key] != row[key] for key in fields):
                    raise ValueError("conflicting result for existing Z8 identity")
        budget.check(collecting=True)
        written = knowledge.commit_rows(updates, budget)
        ledger = build_trial_ledger(knowledge)
    report = dict(scope=SCOPE, g_eligible=False, batches=inventories,
                  states=dict(Counter(row["status"] for row in all_rows)),
                  batch_denominator=len(all_rows), written=written, trial_ledger=ledger.summary())
    budget.check(collecting=True)
    atomic(data(output / "z8_manifest.json"), encode(report))
    return report
