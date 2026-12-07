"""Opt-in, core-metrics-only CLI output and frozen legacy CLI fingerprints."""
import fcntl
from hashlib import sha256
from itertools import product
import json
import os
import shutil
from types import FunctionType


def legacy_source(path):
    raw = path.read_bytes()
    if path.name not in {"ba1_batch.py", "ba3_run.py"}:
        return raw
    # Only CLI additions are omitted. Changes to evaluators still invalidate the identity.
    lines = []
    suppressed = False
    for line in raw.splitlines(keepends=True):
        if line.strip() == b"# z3-cli-start":
            suppressed = True
        elif line.strip() == b"# z3-cli-end":
            suppressed = False
        elif not suppressed:
            old = line.partition(b"  # z3-cli-original: ")[2]
            lines.append(old if old else line)
    return b"".join(lines)


def with_binding(function, **bindings):
    """Bind a frozen function collaborator without mutating its module."""
    return FunctionType(function.__code__, function.__globals__ | bindings,
                        function.__name__, function.__defaults__, function.__closure__)


def ba1_identity(original):
    def checksum(path):
        if path.name == "ba1_batch.py":
            return sha256(legacy_source(path)).hexdigest()
        return original.__globals__["checksum"](path)

    return with_binding(original, checksum=checksum)


def check_disk(output):
    if shutil.disk_usage(output).free < 40 * 1024**3:
        raise RuntimeError("less than 40 GiB free")


def publish(output, rows, trials):
    import numpy as np

    from ba3_run import clean
    from research_paths import require_within_trading_data

    output.mkdir(parents=True, exist_ok=True)
    check_disk(output)
    target = require_within_trading_data(output / "z3_kernel.json")
    pending = require_within_trading_data(target.with_suffix(".json.pending"))
    lock = require_within_trading_data(output / "z3_kernel.lock")
    encode = json.JSONEncoder(sort_keys=True, separators=(",", ":"), allow_nan=False).encode
    count = 0
    with lock.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        if target.exists():
            raise FileExistsError(target)
        fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write('{"rows":[')
            for row in rows:
                if count % 128 == 0:
                    check_disk(output)
                if count:
                    handle.write(",")
                handle.write(encode(clean({k: v.tolist() if isinstance(v, np.ndarray) else v
                                           for k, v in row.items()})))
                count += 1
            metadata = dict(engine="kernel", scope_label="TRAIN_ONLY_NOT_G", g_eligible=False,
                            g_passes=0, **trials.ledger.summary())
            handle.write("]," + encode(metadata)[1:] + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        pending.replace(target)
        directory = os.open(output, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    print(target, count)


def run_ba1(parser, args, config, output, index, count):
    import ba1_batch
    import ba1_panel
    from z3_route import Trials, ba1_cell, ba1_hash

    if args.command != "run" or (index, count) != (0, 1) or args.retry_failed:
        parser.error("--engine kernel supports unsharded BA1 run")
    trials = Trials()
    panel = ba1_panel.prepare_panel(config)
    snapshot = ba1_hash(panel)
    rows = (ba1_cell(cell, panel, snapshot, trials) for _, cell in ba1_batch.iter_cells(config))
    publish(output, rows, trials)


def run_ba3(parser, args, output, panel, config, axes, scores, size):
    import numpy as np

    from ba3_run import SCENARIOS, batches
    from z3_route import Trials, threshold_block

    if args.shard or args.merge is not None or config.get("registered_families"):
        parser.error("--engine kernel supports unsharded BA3 threshold grids")
    trials = Trials()
    panels = [(panel, scores)]
    if not panel.survivors.all():
        columns = np.flatnonzero(panel.survivors)
        panels.append((panel.slice(0, len(panel.dates), columns),
                       {name: score[:, columns] for name, score in scores.items()}))

    def rows():
        for view, signals in panels:
            for family, score in signals.items():
                for block in batches(product(*axes), size):
                    for mult, lag in SCENARIOS:
                        yield from threshold_block(view, score, family, block, mult, lag, trials)

    publish(output, rows(), trials)
