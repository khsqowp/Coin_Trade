"""Measure bounded TRAIN cells, build r18 offline handoff, and stage/seal after cloud smoke."""
import argparse
import ast
import builtins
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import re
from shutil import disk_usage
import tarfile
from time import monotonic, process_time

from ba5_common import MAX_PART, atomic, data, digest, encode, repo_root
from z12_standalone_run import Deadline, check_existing, part_paths, read, receipt
from z22_make_job import add
from z23_make_job import binding, parent_asset, seed_tar
from z31_audit import audit
from z31_design import (ARMS, DEADLINE_SECONDS, GROUP_SIZE, GROUPS, MAX_SETTINGS,
                        RUN, SEED_SETTINGS, SHARDS, SHUTDOWN_MINUTES, SMOKE_INDICES,
                        SNAPSHOT, SNAPSHOT_SHA, root)
from z31_run import prepare
from z31_sources import enumerate_candidates, load_or_extract
from z31_verify import verify_inputs, verify_seed

HERE = Path(__file__).resolve().parent
MIB = 1024**2
APPROX_CELLS_PER_HOUR = 85_000


def archive(parent):
    old = parent_asset(parent, "code.tar")
    out = BytesIO()
    checkpoint = None
    with (tarfile.open(fileobj=BytesIO(old), mode="r:") as inherited,
          tarfile.open(fileobj=out, mode="w") as bundle):
        seen = set()
        for entry in inherited:
            path = repo_root() / entry.name
            if (not entry.isfile() or entry.name in seen or not path.is_relative_to(repo_root())
                    or ".." in Path(entry.name).parts):
                raise ValueError("invalid inherited code archive")
            blob = inherited.extractfile(entry).read()
            if not path.resolve().is_relative_to(repo_root()):
                raise ValueError("inherited source escaped repository")
            current = path.read_bytes()
            if path == HERE / "z15_checkpoint.py":
                checkpoint = current
                if current != blob:
                    raise ValueError("unexpected checkpoint source drift")
            elif current != blob:
                raise ValueError(f"source differs from archive: {entry.name}")
            add(bundle, entry.name, blob)
            seen.add(entry.name)
        for name in ("z31_design.py", "z31_worker.py", "z31_run.py"):
            path = HERE / name
            member = str(path.relative_to(repo_root()))
            if member not in seen:
                add(bundle, member, path.read_bytes())
                seen.add(member)
    if not checkpoint or b"read(binding, 16 * 1024**2)" not in checkpoint:
        raise ValueError("missing 16 MiB checkpoint binding reader")
    return out.getvalue()


def spec(points, size):
    def _to_json_point(pt):
        gid, is_anchor, (n, tick, top, combo), layers = pt
        return [gid, is_anchor, [n, tick, top, list(combo)], [list(layer) for layer in layers]]

    return dict(
        run=RUN,
        points=[_to_json_point(p) for p in points],
        deadline_seconds=DEADLINE_SECONDS,
        shards=SHARDS,
        input_sha256=SNAPSHOT_SHA,
        input_bytes=size,
    )


def measurement(run):
    measured = []
    output = data(root() / "z31_measure")
    output.mkdir(parents=True, exist_ok=True)
    metrics = Counter()
    for group in range(run.grid.groups):
        part, side = part_paths(output, run, group)
        if part.exists():
            check_existing(output, run, group)
            blob, saved = read(part, MAX_PART), json.loads(read(side, 8192))
        else:
            cpu, wall = process_time(), monotonic()
            blob = run.evaluate_group(group)
            saved = receipt(run, group, blob, process_time() - cpu, monotonic() - wall)
            atomic(side, encode(saved))
            atomic(part, blob)
        if saved["failed_ids"]:
            failures = [(r["ordinal"], r["error"]) for r in run.decode(blob, group) if r["error"]]
            raise ValueError(f"r18 measurement has failures: {failures}")
        measured.append((group, blob, saved))
        metrics["cells"] += saved["cells"]
        metrics["cpu_seconds"] += saved["cpu_seconds"]
        metrics["wall_seconds"] += saved["wall_seconds"]
        print("sample", group, saved["cells"], round(saved["cpu_seconds"], 3), flush=True)
    return measured, dict(metrics)


def _bound_in_target(node, names):
    if isinstance(node, ast.Name):
        names.add(node.id)
    elif isinstance(node, (ast.Tuple, ast.List, ast.Starred)):
        items = [node.value] if isinstance(node, ast.Starred) else node.elts
        for item in items:
            _bound_in_target(item, names)


def _collect_targets(stmts):
    found = set()
    for stmt in stmts:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.add(stmt.name)
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for alias in stmt.names:
                found.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                _bound_in_target(target, found)
        elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
            _bound_in_target(stmt.target, found)
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            _bound_in_target(stmt.target, found)
            found.update(_collect_targets(stmt.body))
            found.update(_collect_targets(stmt.orelse))
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                if item.optional_vars is not None:
                    _bound_in_target(item.optional_vars, found)
            found.update(_collect_targets(stmt.body))
        elif isinstance(stmt, ast.Try):
            found.update(_collect_targets(stmt.body))
            for handler in stmt.handlers:
                if handler.name:
                    found.add(handler.name)
                found.update(_collect_targets(handler.body))
            found.update(_collect_targets(stmt.orelse))
            found.update(_collect_targets(stmt.finalbody))
        elif isinstance(stmt, (ast.If, ast.While)):
            found.update(_collect_targets(stmt.body))
            found.update(_collect_targets(stmt.orelse))
    return found


def _arg_names(args):
    names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    if args.vararg:
        names.add(args.vararg.arg)
    if args.kwarg:
        names.add(args.kwarg.arg)
    return names


def _check_scope(body, outer, *, is_class=False):
    local = _collect_targets(body)
    visible = outer | local
    child_outer = outer if is_class else visible
    undefined = []
    for stmt in body:
        undefined.extend(_check_node(stmt, visible, child_outer))
    return undefined


def _check_node(node, visible, child_outer):
    undefined = []
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
        if node.id not in visible:
            undefined.append((node.lineno, node.id))
        return undefined
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        for expr in (*node.decorator_list, *node.args.defaults,
                     *(d for d in node.args.kw_defaults if d is not None)):
            undefined.extend(_check_node(expr, visible, child_outer))
        fn_outer = child_outer | _arg_names(node.args)
        undefined.extend(_check_scope(node.body, fn_outer))
        return undefined
    if isinstance(node, ast.ClassDef):
        for expr in (*node.decorator_list, *node.bases, *(kw.value for kw in node.keywords)):
            undefined.extend(_check_node(expr, visible, child_outer))
        undefined.extend(_check_scope(node.body, child_outer, is_class=True))
        return undefined
    if isinstance(node, ast.Lambda):
        for expr in (*node.args.defaults, *(d for d in node.args.kw_defaults if d is not None)):
            undefined.extend(_check_node(expr, visible, child_outer))
        lam_vis = child_outer | _arg_names(node.args)
        undefined.extend(_check_node(node.body, lam_vis, lam_vis))
        return undefined
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
        comp_vis = set(visible)
        for gen in node.generators:
            undefined.extend(_check_node(gen.iter, comp_vis, comp_vis))
            _bound_in_target(gen.target, comp_vis)
            for cond in gen.ifs:
                undefined.extend(_check_node(cond, comp_vis, comp_vis))
        if isinstance(node, ast.DictComp):
            undefined.extend(_check_node(node.key, comp_vis, comp_vis))
            undefined.extend(_check_node(node.value, comp_vis, comp_vis))
        else:
            undefined.extend(_check_node(node.elt, comp_vis, comp_vis))
        return undefined
    if isinstance(node, ast.NamedExpr):
        undefined.extend(_check_node(node.value, visible, child_outer))
        visible.add(node.target.id)
        return undefined
    for child in ast.iter_child_nodes(node):
        undefined.extend(_check_node(child, visible, child_outer))
    return undefined


def ast_undefined_check(folder=HERE):
    allowed = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__spec__"}
    checked = {}
    for path in sorted(folder.glob("z31_*.py")):
        tree = ast.parse(path.read_text(), str(path))
        undef = _check_scope(tree.body, allowed)
        if undef:
            raise ValueError(f"undefined names in {path.name}: {undef}")
        checked[path.name] = 0
    if not checked:
        raise ValueError("no z31_*.py files found for AST check")
    return checked


def check_cloud_env_contract(job):
    userdata = read(job / "userdata.sh", 16384).decode()
    runner = (HERE / "z31_run.py").read_text()
    ud_vars = sorted(set(re.findall(r"export\s+(Z31_[A-Z0-9_]+)=1", userdata)))
    run_vars = sorted(set(re.findall(r'os\.environ\.get\("(Z31_[A-Z0-9_]+)"\)', runner)))
    if ud_vars != ["Z31_CLOUD_RUNTIME"] or run_vars != ["Z31_CLOUD_RUNTIME"]:
        raise ValueError(f"cloud env contract mismatch: userdata={ud_vars} runner={run_vars}")
    return dict(userdata_env=ud_vars[0], runner_env=run_vars[0], matched=True)


def stage_smoke(batch, files):
    smoke = data(f"z12/{RUN}")
    if smoke.exists():
        raise ValueError(f"fresh cloud smoke directory trading_data/z12/{RUN} is required")
    for folder in ("inputs", "tmp", "cache", "checkout"):
        data(smoke / folder).mkdir(parents=True)
    smoke_points = [batch["points"][i] for i in SMOKE_INDICES]
    smoke_batch = {**batch, "points": smoke_points}
    atomic(smoke / "inputs/batch.json", encode(smoke_batch))
    atomic(smoke / "inputs" / SNAPSHOT, files[SNAPSHOT])
    with tarfile.open(fileobj=BytesIO(files["code.tar"]), mode="r:") as bundle:
        bundle.extractall(smoke / "checkout", filter="data")
    return smoke, smoke_points


def package(job, batch, run, files, timing, stats, audit_report):
    prefix = f"z12/{RUN}"
    binding_size = len(encode(binding(run, batch)))
    if binding_size > 16 * MIB or len(files["batch.json"]) > 16 * MIB or len(files["seed.tar"]) > 24 * MIB:
        raise ValueError("checkpoint, declaration, or seed exceeds audited read cap")
    sums = "\n".join(f"{digest(blob)}  {name}" for name, blob in files.items())
    template_raw = (HERE / "z31_userdata.sh.tpl").read_bytes()
    if len(template_raw) > 65536:
        raise ValueError("userdata template exceeds audited cap")
    userdata = (
        template_raw.decode()
        .replace("@RUN@", RUN)
        .replace("@SUMS@", sums)
        .replace("@WORKERS@", str(timing["cloud_workers"]))
        .encode()
    )
    if len(userdata) >= 16384:
        raise ValueError("userdata exceeds EC2 payload limit")
    inputs = data(job / "inputs")
    inputs.mkdir(parents=True, exist_ok=True)
    inventory = {}
    for name, blob in files.items():
        for target in (inputs / name, job / name):
            atomic(target, blob)
            if digest(read(target, len(blob))) != digest(blob):
                raise ValueError(f"{name} package copy differs")
        inventory[name] = dict(
            key=f"{prefix}/input/{name}",
            file=str(inputs / name),
            sha256=digest(blob),
            bytes=len(blob),
        )
    atomic(job / "userdata.sh", userdata)
    index = dict(
        run_id=RUN,
        prefix=prefix,
        input=inventory,
        shards=SHARDS,
        deadline_seconds=DEADLINE_SECONDS,
        shutdown_minutes=SHUTDOWN_MINUTES,
        marker_key=f"{prefix}/results/status.json",
        cells=run.grid.total,
        settings=len(run.grid.plan.points),
        groups=run.grid.groups,
        userdata=dict(file=str(job / "userdata.sh"), sha256=digest(userdata), bytes=len(userdata)),
        timing=timing,
        selection=stats,
        overlap_audit=audit_report,
        binding_bytes=binding_size,
        g_pass=0,
    )
    raw = encode(index)
    atomic(job / "inventory.json", raw)
    for path, blob in ((job / "userdata.sh", userdata), (job / "inventory.json", raw)):
        if read(path, len(blob)) != blob:
            raise ValueError(f"{path.name} final audit failed")
    verify_inputs(job, index)
    verified = verify_seed(job)
    verified["read_caps_bytes"] = dict(
        batch=16 * MIB, binding=16 * MIB, seed=24 * MIB,
        receipt=8192, part=MAX_PART, userdata=16384, manifest=256 * MIB,
    )
    atomic(job / "z31_seed_audit.json", encode(verified))
    print("seed audit", verified, flush=True)
    if verified["largest_receipt_bytes"] > 8192 or verified["largest_part_bytes"] > MAX_PART:
        raise ValueError("seed part or receipt read cap exceeded")
    smoke, smoke_points = stage_smoke(batch, files)
    print(
        "staged smoke at", smoke,
        "settings:", len(smoke_points),
        "cells:", len(smoke_points) * len(ARMS),
        flush=True,
    )


def build():
    job = data(root() / f"job_{RUN}")
    if (job / "JOB_READY.txt").exists():
        raise ValueError("r18 package already sealed")
    root().mkdir(parents=True, exist_ok=True)
    if disk_usage(root()).free < 40 * 1024**3:
        raise ValueError("requires 40 GiB disk headroom")
    parent = root().parent / "z24_20261214/job_r11"
    snapshot = parent_asset(parent, SNAPSHOT)
    job.mkdir(parents=True, exist_ok=True)
    atomic(job / SNAPSHOT, snapshot)

    anchors, anchor_meta = load_or_extract()
    all_points = enumerate_candidates(anchors)
    print("anchors:", len(anchors), "candidate settings:", len(all_points), flush=True)

    small = spec(all_points[:SEED_SETTINGS], len(snapshot))
    before, = prepare(job, small, Deadline(1800))
    measured, timing = measurement(before)
    cpu = timing["cpu_seconds"] / timing["cells"]
    worker_rate = 0.85 * 3600.0 / cpu
    cloud_workers = min(16, max(1, int(APPROX_CELLS_PER_HOUR / worker_rate)))
    rate = min(APPROX_CELLS_PER_HOUR, cloud_workers * worker_rate)
    count = min(len(all_points), MAX_SETTINGS, int(5.5 * rate) // len(ARMS))
    hours = count * len(ARMS) / rate
    if not (5.0 <= hours <= 6.0):
        raise ValueError(f"runtime target does not fit: {count * len(ARMS)} cells / {hours:.4f}h")
    timing.update(
        cpu_seconds_per_cell=cpu,
        worker_rate=worker_rate,
        planned_rate=rate,
        hours=hours,
        workers=1,
        cloud_workers=cloud_workers,
        cpu_only_hours_at_16=count * len(ARMS) / (16 * worker_rate),
    )
    selected = all_points[:count]
    batch = spec(selected, len(snapshot))
    run, = prepare(job, batch, Deadline(3600))
    audit_report = audit(run)
    stats = dict(
        anchor_count=anchor_meta["anchor_count"],
        anchors_by_group=anchor_meta["by_group"],
        source_pins=anchor_meta["source_pins"],
        excluded_running_rounds=anchor_meta["excluded_running_rounds"],
        candidate_settings_total=len(all_points),
        selected_settings=count,
        selected_anchors=sum(1 for p in selected if p[1] == 1),
        selected_by_group={GROUPS[gid]: sum(1 for p in selected if p[0] == gid) for gid in range(len(GROUPS))},
        prereg_sha256=digest((HERE / "z31_prereg.md").read_bytes()),
    )
    ledger_pin = read(root().parent.parent / "ky_store/MANIFEST.sha256", 256).decode().strip()
    if ledger_pin != audit_report["ledger_sha256"]:
        raise ValueError("shared TrialLedger changed after overlap audit")
    files = {
        "code.tar": archive(parent),
        "batch.json": encode(batch),
        SNAPSHOT: snapshot,
        "seed.tar": seed_tar(before, run, batch, measured),
    }
    package(job, batch, run, files, timing, stats, audit_report)


def seal():
    job = data(root() / f"job_{RUN}")
    if (job / "JOB_READY.txt").exists():
        raise ValueError("r18 package already sealed")
    index = json.loads(read(job / "inventory.json", 32 * MIB))
    verify_inputs(job, index)
    seed_audit = json.loads(read(job / "z31_seed_audit.json", MIB))
    expected_seed_parts = -(-(SEED_SETTINGS * len(ARMS)) // GROUP_SIZE)
    if seed_audit["checkpoints"] != expected_seed_parts:
        raise ValueError(f"unexpected seed checkpoint count: {seed_audit}")
    smoke_dir = data(f"z12/{RUN}")
    smoke_manifest = json.loads(read(smoke_dir / "results/manifest.json", 16 * MIB))
    expected_smoke_cells = len(SMOKE_INDICES) * len(ARMS)
    expected_smoke_parts = -(-expected_smoke_cells // GROUP_SIZE)
    if (smoke_manifest["state"] != "complete"
            or smoke_manifest["evaluated_cells"] != expected_smoke_cells
            or smoke_manifest["failed_cells"] != 0
            or len(smoke_manifest["parts"]) != expected_smoke_parts):
        raise ValueError(f"unexpected cloud smoke manifest: {smoke_manifest}")
    smoke_progress = json.loads(read(smoke_dir / "upload/progress.json", 65536))
    if smoke_progress.get("completed_cells") != smoke_manifest["evaluated_cells"]:
        raise ValueError(f"checkpoint uploader progress differs: {smoke_progress}")
    batch = json.loads(read(job / "batch.json", 16 * MIB))
    full_run, = prepare(job, batch, Deadline(600))
    expected_ids = [
        full_run.expected(i * len(ARMS) + arm)["cell_id"]
        for i in SMOKE_INDICES for arm in range(len(ARMS))
    ]
    if smoke_manifest["declared_cell_ids"] != expected_ids:
        raise ValueError("smoke evaluated cell IDs do not match full r18 batch IDs")
    if set(expected_ids).intersection(full_run.expected(o)["cell_id"]
                                      for o in range(SEED_SETTINGS * len(ARMS))):
        raise ValueError("smoke IDs overlap seeded prefix")
    env_check = check_cloud_env_contract(job)
    ast_check = ast_undefined_check(HERE)
    smoke_audit = dict(
        smoke_indices=list(SMOKE_INDICES),
        smoke_parts=len(smoke_manifest["parts"]),
        smoke_cells=smoke_manifest["evaluated_cells"],
        smoke_failed=smoke_manifest["failed_cells"],
        smoke_wall_seconds=smoke_manifest["wall_seconds"],
        smoke_manifest_sha256=digest(read(smoke_dir / "results/manifest.json", 16 * MIB)),
        checkpoint_upload_cells=smoke_progress.get("completed_cells"),
        id_parity="exact",
        seed_overlap=0,
        env_contract=env_check,
        ast_undefined=ast_check,
        g_pass=0,
    )
    smoke_raw = encode(smoke_audit)
    atomic(job / "z31_smoke_audit.json", smoke_raw)
    sums = "\n".join(f"{pin['sha256']}  {name}" for name, pin in index["input"].items())
    timing = index["timing"]
    inv_raw = read(job / "inventory.json", 32 * MIB)
    ud_raw = read(job / "userdata.sh", 16384)
    seed_raw = read(job / "z31_seed_audit.json", MIB)
    ready = (
        f"{RUN} {index['cells']} cells {index['settings']} settings {timing['hours']:.4f} hours; "
        f"{SHARDS} shards; {timing['cells']} seeded cells\n"
        f"SMOKE_OK: z31_run.py cloud_runtime={env_check['userdata_env']} "
        f"parts={smoke_audit['smoke_parts']} cells={smoke_audit['smoke_cells']} "
        f"failed={smoke_audit['smoke_failed']} id_parity=exact "
        f"ast_files={len(ast_check)} ast_undefined=0\n"
        f"{sums}\n"
        f"{digest(ud_raw)}  userdata.sh\n"
        f"{digest(inv_raw)}  inventory.json\n"
        f"{digest(seed_raw)}  z31_seed_audit.json\n"
        f"{digest(smoke_raw)}  z31_smoke_audit.json\n"
    )
    atomic(job / "JOB_READY.txt", ready.encode())
    print(ready, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seal", action="store_true", help="verify smoke & write JOB_READY.txt")
    args = parser.parse_args()
    if args.seal:
        seal()
    else:
        build()


if __name__ == "__main__":
    main()
