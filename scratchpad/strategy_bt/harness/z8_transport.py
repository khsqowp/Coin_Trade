"""BA5 dispatch for an explicitly pinned Z8 grid on a prepared TRAIN host."""
from contextlib import contextmanager
import json
import multiprocessing as mp
import re
import signal

from ba5_common import MAX_INPUT, atomic, data, digest, encode, panel_snapshot, train_cutoff
from rm3_registry import Space
from z8_budget import BudgetStop, RunBudget
from z8_collect_merge import bounded_read, collect_parts, merge
from z8_k3_worker import Grid, load_run, local_inputs
from z8_inputs import pack, unpack
from z8_promote import MAX_CANDIDATES, promote

_RUN = None


@contextmanager
def stop_at(budget, *, collecting=False):
    """Interrupt long computation on the main thread as well as at checkpoints."""
    budget.check(collecting=collecting)

    def expired(_signum, _frame):
        raise BudgetStop("Z8 deadline reached")

    end = budget.end if collecting else budget.work_end
    previous = signal.signal(signal.SIGALRM, expired)
    try:
        seconds = end - budget.clock()
        if seconds <= 0:
            raise BudgetStop("Z8 deadline reached")
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def grids(spec):
    if (set(spec) - {"grids", "promotion", "secondary"}
            or not 1 <= len(spec["grids"]) <= 2):
        raise ValueError("Z8 needs one or two declared TRAIN grids")
    markets = set()
    for entry in spec["grids"]:
        if set(entry) != {"market", "count", "group_size", "axes", "batch"}:
            raise ValueError("invalid Z8 grid declaration")
        if not isinstance(entry["batch"], str) or not re.fullmatch("[0-9a-f]{64}", entry["batch"]):
            raise ValueError("invalid Z8 batch fingerprint")
        axes = dict(Space.restore(entry["axes"]).axes)
        if not 1 <= entry["group_size"] <= 128 or not 1 <= entry["count"] <= 50000:
            raise ValueError("invalid Z8 grid axes or bounds")
        grid = Grid(entry["market"], entry["count"], entry["group_size"], axes=axes)
        if grid.market in markets:
            raise ValueError("duplicate Z8 market")
        markets.add(grid.market)
        yield grid, entry["batch"]
    policy = spec["promotion"]
    if (set(policy) != {"limit", "mapping"} or type(policy["limit"]) is not int
            or not 0 <= policy["limit"] <= MAX_CANDIDATES
            or not isinstance(policy["mapping"], dict)
            or len(policy["mapping"]) > 2 * MAX_CANDIDATES
            or any(not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key)
                   or not isinstance(value, str) or not re.fullmatch("[0-9a-f]{16}", value)
                   for key, value in policy["mapping"].items())):
        raise ValueError("invalid Z8 promotion policy")


def promotion_configs(config, spec, *, verify_panel=False, payloads=None, store=None, plan=None):
    """Optional second BA1 panel is independently TRAIN-attested."""
    result = {config["market"]: config}
    secondary = spec.get("secondary")
    if secondary is None:
        return result
    if set(secondary) != {"config", "sha256", "train_source"}:
        raise ValueError("invalid secondary BA1 input declaration")
    config_key = "input/z8_secondary_config.json"
    panel_key = "input/z8_secondary_panel.parquet"
    if store is None:
        with data(secondary["config"]).open("rb") as handle:
            blob = handle.read(1024**2 + 1)
    else:
        blob = read_input(store, plan, config_key)
    if len(blob) > 1024**2 or digest(blob) != secondary["sha256"]:
        raise ValueError("secondary BA1 config differs from the plan")
    other = json.loads(blob)
    if other["panel"]["path"] == config["panel"]["path"]:
        raise ValueError("BA1 market panels must have different destinations")
    if other["market"] not in ("crypto", "us") or other["market"] in result:
        raise ValueError("secondary BA1 market must differ from primary")
    from ba5_authority import verify_train_source
    cutoff = train_cutoff(other)
    from ba1_batch import grid_size
    if grid_size(other) > 8 * MAX_CANDIDATES:
        raise ValueError("secondary BA1 mapping grid exceeds 400 declared cells")
    verify_train_source(secondary["train_source"], other)
    if verify_panel:
        from ba5_launch import _validate_execution_contract
        _validate_execution_contract(other, cutoff)
        if store is not None:
            from io import BytesIO
            from ba5_common import footer, verify_panel_dates
            panel = read_input(store, plan, panel_key)
            if digest(panel) != other["panel"]["sha256"]:
                raise ValueError("secondary BA1 panel differs from its config")
            footer(BytesIO(panel), cutoff, require_all=True)
            metadata = verify_panel_dates(panel, cutoff, require_all=True)
        else:
            panel, metadata = panel_snapshot(other, require_all=True)
        verify_train_source(secondary["train_source"], other, metadata)
        if store is not None:
            target = data(other["panel"]["path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic(target, panel)
        if payloads is not None:
            payloads.update({config_key: blob, panel_key: panel})
    result[other["market"]] = other
    return result


def market_mapping(mapping, rows):
    ids = {row["cell_id"] for row in rows}
    return {key: value for key, value in mapping.items() if key in ids}


def input_key(market):
    return f"input/z8_k3_{market}.parquet"


def read_input(store, plan, key, *, cache=None):
    pin = plan["inputs"][key]
    if not 0 < pin["bytes"] <= MAX_INPUT:
        raise ValueError("invalid Z8 input size")
    target = data(cache / key.rsplit("/", 1)[-1]) if cache is not None else None
    cached = target is not None and target.exists()
    if cached:
        with target.open("rb") as handle:
            blob = handle.read(pin["bytes"] + 1)
    else:
        blob = store.get(key, pin["bytes"])
    if len(blob) != pin["bytes"] or digest(blob) != pin["sha256"]:
        raise ValueError("Z8 input differs from approved plan")
    if target is not None and not cached:
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic(target, blob)
    return blob


def capture_inputs(spec, budget):
    payloads = {}
    for grid, pin in grids(spec):
        budget.check()
        inputs = local_inputs(grid.market)
        blob = pack(grid.market, *inputs)
        run = load_run(grid, budget, inputs=unpack(blob, grid.market))
        if run.batch != pin:
            raise ValueError("K3 declaration fingerprint differs from captured TRAIN inputs")
        payloads[input_key(grid.market)] = blob
    return payloads


def pinned_runs(plan, budget, *, store=None, collecting=False, cache=None):
    declarations = list(grids(plan["z8"]))
    for grid, pin in declarations:
        budget.check(collecting=collecting)
        if store is not None and "inputs" in plan:
            blob = read_input(store, plan, input_key(grid.market), cache=cache)
            run = load_run(grid, budget, collecting=collecting, inputs=unpack(blob, grid.market))
        else:
            run = load_run(grid, budget, collecting=collecting)
        if run.batch != pin:
            raise ValueError("K3 grid or local TRAIN data differs from pinned batch")
        yield run


def _shard(task):
    output, index, count = task
    with stop_at(_RUN.budget):
        return _RUN.shard(output, index, count)


def work(store, config, output, plan, deadline, *, cleanup_until=None):
    global _RUN
    budget = RunBudget.from_plan(plan, deadline, cleanup_until=cleanup_until)
    output = data(output)
    policy = plan["z8"]["promotion"]
    with stop_at(budget):
        configs = promotion_configs(config, plan["z8"], verify_panel=True, store=store, plan=plan)
        runs = list(pinned_runs(plan, budget, store=store))
        for run in runs:
            _RUN = run
            count = plan["shards"]
            if type(count) is not int or not 1 <= count <= 32:
                raise ValueError("invalid Z8 shard count")
            # Restore on the parent and send only local immutable checkpoints to children.
            collect_parts(run, output, store=store, collecting=False)
            processes = []
            try:
                for index in range(count):
                    budget.check()
                    process = mp.get_context("fork").Process(target=_shard, args=((output, index, count),))
                    process.start()
                    processes.append(process)
                publish_until_complete(run, store, output, processes)
            finally:
                for process in processes:
                    if process.is_alive():
                        process.kill()
                for process in processes:
                    process.join()
        for run in runs:
            rows, _ = collect_parts(run, output, collecting=False)
            market = {"coin": "crypto", "us": "us"}[run.grid.market]
            if market in configs:
                from z8_promote import publish_followups
                promote(run, rows, configs[market], market_mapping(policy["mapping"], rows), output,
                        limit=policy["limit"], store=store,
                        publish=lambda path: publish_followups(run, store, path))
        budget.check()
        store.put("results/done.json", b'{"complete":true}', exclusive=True)


def publish_until_complete(run, store, output, processes):
    import time
    published = set(store.keys("results/"))
    pending = set(range(run.grid.groups))
    finished = False
    while True:
        run.budget.check()
        for group in sorted(pending):
            name = run.part(group)
            key = "results/" + name
            path = data(output / name)
            if key not in published:
                if not path.exists():
                    continue
                blob = bounded_read(path)
                run.decode(blob, group)
                run.budget.check()
                store.put(key, blob, exclusive=True)
            pending.remove(group)
        statuses = [process.exitcode for process in processes]
        if any(code not in (None, 0) for code in statuses):
            raise RuntimeError("Z8 shard process failed")
        if all(code == 0 for code in statuses):
            if not pending:
                return
            if finished:
                raise RuntimeError("Z8 workers exited with missing checkpoint groups")
            finished = True
        time.sleep(.2)


def collect(store, config, output, plan, deadline, *, cleanup_until=None, knowledge_root=None):
    budget = RunBudget.from_plan(plan, deadline, cleanup_until=cleanup_until)
    output = data(output)
    followups, unsupported = [], []
    policy = plan["z8"]["promotion"]
    with stop_at(budget, collecting=True):
        configs = promotion_configs(config, plan["z8"])
        runs = list(pinned_runs(plan, budget, store=store, collecting=True, cache=output))
        parts = [collect_parts(run, output, store=store) for run in runs]
        complete = all(len(inventory) == run.grid.groups
                       for run, (_, inventory) in zip(runs, parts, strict=True))
        for run, (rows, _) in zip(runs, parts, strict=True):
            market = {"coin": "crypto", "us": "us"}[run.grid.market]
            if complete and market in configs:
                extra, skipped = promote(run, rows, configs[market], market_mapping(policy["mapping"], rows),
                                         output, limit=policy["limit"], execute=False, store=store)
                followups.extend(extra)
                unsupported.extend(skipped)
        report = merge(runs, output, store=store, extra_rows=followups, knowledge_root=knowledge_root)
        report["unmapped_candidates"] = unsupported
        report["followup_parts"] = {}
        for row in followups:
            if row["status"] != "UNTESTED":
                budget.check(collecting=True)
                name = row["source"].split("/")[-1]
                blob = bounded_read(data(output / name))
                report["followup_parts"][name] = dict(bytes=len(blob), sha256=digest(blob), rows=1)
        atomic(data(output / "z8_manifest.json"), encode(report))
        return report
