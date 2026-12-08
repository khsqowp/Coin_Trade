"""Collect complete BA1 chunks and count planned, failed and missing cells."""
import json

from ba5_authority import verify_result_manifest, verify_train_source
from ba5_common import MAX_PART, SCOPE, atomic, data, digest, encode
from ba1_batch import aggregate, chunks, read_chunk


def catalog_rows(expected, rows):
    from ba2_eval import compare_survivorship_pair

    pairs = {}
    for (_, cell), row in zip(expected, rows, strict=True):
        contract = cell["contract"]
        if row["status"] == "ok":
            metrics = row["metrics"]
            member = dict(contract, metrics=dict(net_return=metrics["net"],
                          sharpe=metrics["sharpe"], mdd=metrics["mdd"],
                          forced_delist_exits=metrics.get("forced_delist_exits", 0)))
            pairs.setdefault(contract["pair_key"], {})[cell["mode"]] = member
    flags = {key: compare_survivorship_pair(modes["survivor_only"], modes["with_delisted"])[
        "SURVIVORSHIP_FLAG"] for key, modes in pairs.items() if len(modes) == 2}
    for (_, cell), row in zip(expected, rows, strict=True):
        contract = cell["contract"]
        flag = flags.get(contract["pair_key"])
        warning = ("SURVIVOR_ONLY_EXPLORATORY_ONLY" if cell["mode"] == "survivor_only" else None)
        yield dict(cell_id=contract["cell_id"], pair_key=contract["pair_key"],
                   universe_mode=cell["mode"], status=row["status"].upper(),
                   scope_label=SCOPE, g_eligible=False, counts_in_denominator=True,
                   SURVIVORSHIP_FLAG=flag, survivorship_warning=warning,
                   pair_status="UNPAIRED" if flag is None else
                   "SURVIVORSHIP_FLAG" if flag else "PAIRED")


def write_catalog(config, output, batch):
    import pyarrow as pa
    import pyarrow.parquet as pq

    fields = ["cell_id", "pair_key", "universe_mode", "status", "scope_label",
              "survivorship_warning", "pair_status"]
    schema = pa.schema([(name, pa.string()) for name in fields] + [
        (name, pa.bool_()) for name in ("g_eligible", "counts_in_denominator", "SURVIVORSHIP_FLAG")
    ], metadata={b"interface_version": b"ba_interface/v1", b"ba1_batch": batch.encode()})
    out = data(output / "ba5_cells.parquet")
    pending = data(output / "ba5_cells.parquet.ba5_pending")
    with pending.open("wb") as handle, pq.ParquetWriter(handle, schema, compression="zstd") as writer:
        for number, expected in chunks(config):
            source = data(output / f"ba1_part_{number:08d}.parquet")
            rows = list(catalog_rows(expected, read_chunk(source, expected, batch)))
            writer.write_table(pa.Table.from_pylist(rows, schema=schema))
    pending.replace(out)
    return out.name


def write_ba6_manifest(config, output, batch, inventory, source):
    claims = verify_train_source(source, config)
    ids, parts = [], []
    for number, expected in chunks(config):
        name = f"ba1_part_{number:08d}.parquet"
        ids.extend(cell_id for cell_id, _ in expected)
        parts.append(dict(file=name, rows=len(expected), sha256=inventory[name]["sha256"]))
    manifest = dict(interface_version="ba_interface/v1", scope="TRAIN",
                    market={"crypto": "coin", "us": "us_etf"}[config["market"]],
                    train_start=claims["min_close"], train_end=config["train_end"],
                    ba1_batch=batch, ba1_grid=config, train_source=source,
                    prior_trials=config.get("prior_trials", 0), axes=config["families"],
                    expected_ids=ids, shards=parts)
    name = "ba5_ba6_manifest.json"
    atomic(output / name, encode(manifest))
    return name


def attest_ba6_manifest(output, attestation):
    """Finalize a collected result using an independently issued signature."""
    manifest = json.loads(data(output / "ba5_ba6_manifest.json").read_bytes())
    manifest["result_attestation"] = attestation
    verify_result_manifest(manifest)
    name = "ba5_ba6_manifest_attested.json"
    atomic(output / name, encode(manifest))
    return name


def collect(store, config, output, batch, shards, *, source=None):
    output = data(output)
    output.mkdir(parents=True, exist_ok=True)
    published = set(store.keys("results/"))
    saved = data(output / "ba5_result.json")
    previous = json.loads(saved.read_bytes()) if saved.exists() else {}
    if previous and previous["batch"] != batch:
        raise ValueError("local result belongs to a different batch")
    inventory = {}
    for number, expected in chunks(config):
        name = f"ba1_part_{number:08d}.parquet"
        key = "results/" + name
        target = data(output / name)
        if key in published:
            blob = store.get(key, MAX_PART)
            if target.exists():
                if digest(target.read_bytes()) != digest(blob):
                    raise ValueError(f"local checkpoint conflict: {name}")
            else:
                candidate = data(output / (name + ".ba5_verify"))
                atomic(candidate, blob)
                read_chunk(candidate, expected, batch)
                candidate.replace(target)
            inventory[name] = dict(bytes=len(blob), sha256=digest(blob))
        elif target.exists():
            blob = target.read_bytes()
            entry = dict(bytes=len(blob), sha256=digest(blob))
            if previous.get("checkpoint_manifest", {}).get(name) != entry:
                raise ValueError(f"local checkpoint missing from verified inventory: {name}")
            read_chunk(target, expected, batch)
            inventory[name] = entry

    report = aggregate(config, output, shards, batch)
    report.update(interface_version="ba_interface/v1", scope_label=SCOPE, g_eligible=False, checkpoint_manifest=inventory, cell_catalog=write_catalog(config, output, batch),
                  complete=not report["status_counts"].get("missing", 0))
    if source is not None and report["complete"]:
        report["ba6_manifest"] = write_ba6_manifest(config, output, batch, inventory, source)
        report["ba6_manifest_status"] = "PENDING_ATTESTATION"
    atomic(output / "ba5_result.json", encode(report))
    return report



if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Finalize a BA5 manifest with an offline result signature.")
    parser.add_argument("output", type=Path, help="collected run directory under trading_data")
    parser.add_argument("attestation", help="signed result attestation JSON under trading_data")
    args = parser.parse_args()
    with data(args.attestation).open("rb") as handle:
        token = json.loads(handle.read(1024**2))
    print(attest_ba6_manifest(args.output, token))


def collect_z8(store, config, output, plan, deadline, *, cleanup_until, knowledge_root=None):
    """Route Z8 recovery through the shared envelope and Parquet ledger."""
    from z8_transport import collect
    return collect(store, config, output, plan, deadline, cleanup_until=cleanup_until,
                   knowledge_root=knowledge_root)
