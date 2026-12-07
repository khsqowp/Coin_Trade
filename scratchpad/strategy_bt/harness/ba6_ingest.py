"""Verify and logically merge a scoped, independently inventoried Parquet batch."""
import hashlib
import json
import math
import os
import sys
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_trading_data

VERSION = "ba_interface/v1"
CUTOFFS = {"coin": "2023-11-06", "us_etf": "2018-10-26", "kr": "2018-10-26"}
IDENTITY = ("interface_version", "market", "plugin", "params", "universe_mode",
            "cost_mult", "lag", "min_qvol_usd", "delist_haircut")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()[:16]


def file_hash(handle):
    return hashlib.file_digest(handle, "sha256").hexdigest()


def iso(value):
    value = str(value)
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected canonical YYYY-MM-DD")
    return value


def verify_identity(row):
    if row.get("registered_params_json") is not None:
        row["params"] = json.loads(row["registered_params_json"])
    # Arrow struct unifies parameter names across families with null padding.
    if not isinstance(row["params"], dict):
        raise ValueError("missing parameter map")
    row["params"] = {key: val for key, val in row["params"].items() if val is not None}
    payload = {key: row[key] for key in IDENTITY}
    for num_key in ("cost_mult", "min_qvol_usd", "delist_haircut"):
        val = payload[num_key]
        if type(val) not in (int, float) or not math.isfinite(val):
            raise ValueError(f"invalid BA numeric identity field: {num_key}")
        payload[num_key] = float(val)
    if (payload["interface_version"] != VERSION
            or payload["universe_mode"] not in ("survivor_only", "with_delisted")
            or payload["cost_mult"] not in (1, 2) or type(payload["lag"]) is not int
            or payload["lag"] not in (1, 2) or not 0 <= payload["delist_haircut"] <= 1
            or not 0 <= payload["min_qvol_usd"] < float("inf")
            or digest(payload) != row["cell_id"]):
        raise ValueError("invalid BA cell identity")
    del payload["universe_mode"]
    if digest(payload) != row["pair_key"]:
        raise ValueError("invalid BA pair identity")


class Batch:
    """Validate trusted TRAIN provenance before reading checkpoint bodies."""

    def __init__(self, manifest, *, _generated=None, synthetic=False):
        require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        self.path = require_within_trading_data(Path(manifest))
        self.manifest = json.loads(self.path.read_text()) if _generated is None else dict(_generated)
        spec = self.manifest
        if synthetic is not False and (synthetic is not True or _generated is None or spec.get("synthetic") is not True):
            raise ValueError("synthetic mode requires in-process generated input")
        self.market = spec["market"]
        self.start, self.end = iso(spec["train_start"]), iso(spec["train_end"])
        if (spec["interface_version"] != VERSION or spec["scope"] != "TRAIN"
                or self.market not in CUTOFFS or not self.start < self.end <= CUTOFFS[self.market]):
            raise ValueError("manifest outside approved TRAIN scope")
        self.ba1_grid = spec.get("ba1_grid")
        if self.ba1_grid is not None:
            from ba5_authority import verify_train_source

            source = verify_train_source(spec.get("train_source"), self.ba1_grid)
            if iso(source["min_close"]) != self.start or not self.start < iso(source["max_close"]) <= self.end:
                raise ValueError("BA5 TRAIN source differs from manifest range")
            self.source_end = iso(source["max_close"])
            if not synthetic:
                from ba5_authority import verify_result_manifest

                verify_result_manifest(spec)
        elif _generated is None:
            from ba5_authority import signed
            from ba5_common import digest as sha256, encode as canonical

            claims = signed(spec.get("train_source"), "ba6-train-results/v1")
            unsigned = {key: value for key, value in spec.items() if key != "train_source"}
            if claims.get("manifest_sha256") != sha256(canonical(unsigned)) or claims.get("point_in_time") is not True:
                raise ValueError("BA6 result provenance does not bind manifest")
        elif spec.get("synthetic") is not True:
            raise ValueError("in-process generated batch must be synthetic")
        self.require_dates = True
        self.key = spec.get("id_column", "cell_id")
        self.prior = spec.get("prior_trials", 0)
        if self.key not in ("cell_id", "row_id") or type(self.prior) is not int or self.prior < 0:
            raise ValueError("invalid identity column or prior count")
        self.parts = sorted([(require_within_trading_data(self.path.parent / part["file"]),
                              part["sha256"], part["rows"]) for part in spec["shards"]])
        if not self.parts or len({p[0] for p in self.parts}) != len(self.parts):
            raise ValueError("empty or duplicate shard paths")
        expected = spec["expected_ids"]
        self.expected = set(expected)
        width = 16 if self.key == "cell_id" else 32
        if (not self.expected or len(self.expected) != len(expected)
                or any(len(cid) != width or set(cid) - set("0123456789abcdef") for cid in expected)):
            raise ValueError("invalid or duplicate planned identities")
        self.count = len(self.expected)
        del spec["expected_ids"]
        if self.ba1_grid is not None:
            self._configure_ba1()

    def _configure_ba1(self):
        sys.path.insert(0, str(HERE.parent / "aws_sprint"))
        import ba1_batch
        from ba1_panel import batch_identity

        self.ba1 = ba1_batch
        self.ba1_spec = ba1_batch.grid_spec(self.ba1_grid)
        market = {"crypto": "coin", "us": "us_etf", "kr": "kr"}[self.ba1_grid["market"]]
        if (self.key != "cell_id" or market != self.market or self.ba1_grid["train_end"] != self.end
                or self.ba1_grid.get("prior_trials", 0) != self.prior
                or self.ba1_grid["families"] != self.manifest["axes"]
                or ba1_batch.grid_size(self.ba1_grid) != self.count
                or self.manifest.get("ba1_batch") != batch_identity(self.ba1_grid)):
            raise ValueError("BA1 grid and manifest disagree")

    def _ba1_batches(self, path, shard):
        prefix = "ba1_part_"
        part_no = path.stem.removeprefix(prefix)
        if not path.stem.startswith(prefix) or len(part_no) != 8 or not part_no.isdecimal():
            raise ValueError("invalid BA1 part name")
        if ((shard.schema_arrow.metadata or {}).get(b"ba1_batch")
                != self.manifest["ba1_batch"].encode()):
            raise ValueError("BA1 checkpoint batch mismatch")
        group_size = self.ba1_grid.get("checkpoint_groups", 8192)
        if type(group_size) is not int or not 1 <= group_size <= 8192:
            raise ValueError("invalid BA1 checkpoint group size")
        start = int(part_no) * group_size
        plan = self.ba1.iter_cells(self.ba1_grid, start, start + group_size, self.ba1_spec)
        records = (record for packet in shard.iter_batches(columns=["id", "status", "evidence"])
                   for record in packet.to_pylist())
        buffer = []
        for (cid, cell), record in zip(plan, records, strict=True):
            if cid != record["id"] or record["status"] not in ("ok", "failed"):
                raise ValueError("BA1 checkpoint identity or status mismatch")
            evidence = json.loads(record["evidence"])
            if (record["status"] == "ok") != isinstance(evidence, dict):
                raise ValueError("BA1 checkpoint status disagrees with evidence")
            metrics = evidence or {}
            result = self._normalize_ba1(cell, record["status"], metrics)
            buffer.append(result)
            if len(buffer) == 8192:
                yield from pa.Table.from_pylist(buffer).to_batches()
                buffer.clear()
        if buffer:
            yield from pa.Table.from_pylist(buffer).to_batches()

    def _normalize_ba1(self, cell, status, metrics):
        flags = metrics.get("concentration") or []
        extra = metrics.get("ba6")
        if extra is not None and extra.get("version") != "ba5-ba6/v1":
            raise ValueError("unknown BA5 checkpoint evidence version")
        if self.manifest.get("train_source") and status == "ok":
            if extra is None or iso(extra["start"]) != self.start or iso(extra["end"]) != self.source_end:
                raise ValueError("BA5 checkpoint lacks signed TRAIN date envelope")
        extra = extra or {}
        n = self.ba1_grid.get("null_draws", 1000)
        net, sharpe = (metrics.get(key) for key in ("null_net_exceed", "null_sharpe_exceed"))
        contract = dict(cell["contract"], params=None)
        return dict(contract, family_id=cell["family"], status=status.upper(),
                    registered_params_json=encode(cell["contract"]["params"]),
                    counts_in_denominator=True, start=extra.get("start", self.start),
                    end=extra.get("end", getattr(self, "source_end", self.end)),
                    metrics=dict(net_return=metrics.get("net"), sharpe=metrics.get("sharpe"),
                                 mdd=metrics.get("mdd"), max_year_log_share=max(flags, default=None),
                                 forced_delist_exits=metrics.get("forced_delist_exits")),
                    benchmarks=extra.get("benchmarks") or dict(static_ew_net=metrics.get("benchmark"),
                                              static_60_40_net=metrics.get("benchmark_60_40")),
                    oos_checks=extra.get("oos_checks"), earlier_period=extra.get("earlier_period"),
                    return_calendar_id=extra.get("return_calendar_id"),
                    daily_returns=extra.get("daily_returns"),
                    null_stats=dict(n_shifts=n, n_unique_sampled_shifts=metrics.get("null_unique_shifts"),
                                    null_resolution_warning=metrics.get("null_resolution_warning"),
                                    null_skipped=False if extra and type(net) is int and type(sharpe) is int else None,
                                    min_achievable_p=metrics.get("null_min_p"), net_exceed=net, sharpe_exceed=sharpe,
                                    emp_p_net=(net + 1) / (n + 1) if type(net) is int else None,
                                    emp_p_sharpe=(sharpe + 1) / (n + 1) if type(sharpe) is int else None))

    def _batches(self):
        for path, checksum, rows in self.parts:
            with path.open("rb") as handle:
                if file_hash(handle) != checksum:
                    raise ValueError(f"checksum mismatch: {path.name}")
                shard = pq.ParquetFile(handle)
                if type(rows) is not int or rows < 1 or shard.metadata.num_rows != rows:
                    raise ValueError(f"row count mismatch: {path.name}")
                if self.ba1_grid is not None:
                    yield from self._ba1_batches(path, shard)
                    continue
                required = set(IDENTITY) | {self.key, "cell_id", "pair_key", "status",
                                            "counts_in_denominator", "family_id"}
                names = shard.schema_arrow.names
                if len(names) != len(set(names)) or not required <= set(names):
                    raise ValueError(f"missing BA columns: {path.name}")
                if self.require_dates and not {"start", "end"} <= set(names):
                    raise ValueError("trusted BA6 rows require explicit TRAIN dates")
                yield from shard.iter_batches(batch_size=8192, use_threads=False)

    def rows(self):
        """Validate all planned identities, including failed rows, at each full scan."""
        seen = set()
        for packet in self._batches():
            def column(name):
                return packet.column(name).to_pylist()

            ids = column(self.key)
            for cid in ids:
                if cid in seen or cid not in self.expected:
                    raise ValueError(f"duplicate or unexpected result identity: {cid}")
                seen.add(cid)
            if not all(flag is True for flag in column("counts_in_denominator")):
                raise ValueError("all rows must count in the denominator")
            if set(column("market")) != {self.market} or set(column("interface_version")) != {VERSION}:
                raise ValueError("market or interface mismatch")
            has_dates = {"start", "end"} & set(packet.schema.names)
            if has_dates:
                if has_dates != {"start", "end"}:
                    raise ValueError("row date envelope requires both bounds")
                for start, end in set(zip(column("start"), column("end"))):
                    if not self.start <= iso(start) < iso(end) <= self.end:
                        raise ValueError("row outside declared TRAIN range")
            ok = []
            for index, status in enumerate(column("status")):
                if status == "OK":
                    ok.append(index)
                elif not isinstance(status, str) or not status.startswith("FAIL"):
                    raise ValueError(f"unknown result status: {status}")
            good = packet.take(pa.array(ok, type=pa.int32())).to_pylist() if ok else []
            good = iter(good)
            indices = set(ok)
            for index, family in enumerate(column("family_id")):
                if not isinstance(family, str) or not family:
                    raise ValueError("missing family identifier")
                if index not in indices:
                    yield {"family_id": family, "status": "FAILED"}
                    continue
                row = next(good)
                verify_identity(row)
                row["start"] = iso(row["start"]) if has_dates else self.start
                row["end"] = iso(row["end"]) if has_dates else self.end
                yield row
        if len(seen) != self.count:
            raise ValueError(f"missing {self.count - len(seen)} planned cells")
