#!/usr/bin/env python3
"""T1 packaging: archive-missing-hours and hour-level verification from hour_stats.jsonl, manifests, tars, sha256, READY.txt."""
import datetime as dt, hashlib, json, os, pathlib, tarfile
from collections import defaultdict
import pyarrow.compute as pc
import pyarrow.parquet as pq

TD = pathlib.Path(os.environ["TRADING_DATA_DIR"])
OUT = TD / os.environ.get("T1_OUT_DIR", "tick_bars_20261216")
PKG = OUT / "pkg"
PKG_NAME = os.environ.get("T1_PKG_NAME", "tick_bars_input")
WITH_1S = os.environ.get("T1_WITH_1S", "1") == "1"
T_START = os.environ.get("T1_START", "2026-10-28")
T_END_EXCL = (dt.date.fromisoformat(os.environ.get("T1_END", "2026-12-15")) + dt.timedelta(days=1)).isoformat()
T_NOTE = os.environ.get("T1_NOTE", "2026-12-16 00 UTC hour (live, being written)")
NOW = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
KEYS = {"bars/1m": "bar_open_ms", "bars/1s": "bar_open_ms", "funding/funding_events.parquet": "ts",
        "funding/funding_minute_grid.parquet": "minute_open_ms"}

def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def key_of(rel):
    for k, v in KEYS.items():
        if rel.startswith(k):
            return v
    return None

def entry(rel):
    p = OUT / rel
    e = {"path": rel, "sha256": sha(p), "bytes": p.stat().st_size}
    if rel.endswith(".parquet"):
        pf = pq.ParquetFile(p)
        e["rows"] = pf.metadata.num_rows
        k = key_of(rel)
        cols = [c for c in ("symbol", k) if c and c in pf.schema_arrow.names]
        t = pq.read_table(p, columns=cols)
        if "symbol" in cols:
            e["symbols"] = sorted(pc.unique(t["symbol"]).to_pylist())
        if k:
            e["key"] = k
            e["key_min"] = pc.min(t[k]).as_py()
            e["key_max"] = pc.max(t[k]).as_py()
    return e

def package(name, rels):
    files = [entry(r) for r in rels]
    man = {"package": name, "created_utc": NOW, "window_utc": f"{T_START}T00:00:00Z to {T_END_EXCL}T00:00:00Z exclusive",
           "bar_definition": "bar time = exchange trade_ts ms floor; OHLC by trade order (trade_ts, trade_id); taker_buy = buyer_is_maker False; dedupe keeps first (symbol, trade_id) in archive file order",
           "files": files}
    man_path = PKG / f"MANIFEST_{name}.json"
    man_path.write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n")
    tar_path = PKG / f"{name}.tar"
    with tarfile.open(tar_path, "w") as tf:
        tf.add(man_path, arcname="MANIFEST.json")
        for r in rels:
            tf.add(OUT / r, arcname=r)
    tsha = sha(tar_path)
    (PKG / f"{name}.tar.sha256").write_text(f"{tsha}  {name}.tar\n")
    return dict(tar=str(tar_path), sha256=tsha, sha256_file=str(PKG / f"{name}.tar.sha256"),
                bytes=tar_path.stat().st_size, members=["MANIFEST.json"] + rels, manifest=files)

def main():
    PKG.mkdir(parents=True, exist_ok=True)
    gaps = json.loads((OUT / "gaps" / "gaps.json").read_text())
    hours = [json.loads(l) for l in (OUT / "fast" / "hour_stats.jsonl").read_text().splitlines()]
    missing = defaultdict(lambda: defaultdict(list))
    for r in hours:
        if r.get("missing"):
            missing[r["category"]][r["date"]].append(f"{r["hh"]:02d}")
    miss = {c: {"days_with_missing_hours": len(d), "missing_hours_total": sum(len(h) for h in d.values()), "days": d}
            for c, d in missing.items()}
    (OUT / "gaps" / "archive_missing_hours.json").write_text(json.dumps(miss, indent=1) + "\n")
    inp = package(PKG_NAME, ["bars/1m/crypto_spot.parquet", "bars/1m/crypto_perp.parquet",
                                       "funding/funding_events.parquet", "funding/funding_minute_grid.parquet",
                                       "gaps/gaps.json", "gaps/archive_missing_hours.json"])
    s1 = package("tick_bars_1s", ["bars/1s/crypto_spot.parquet", "bars/1s/crypto_perp.parquet"]) if WITH_1S else None
    (OUT / "MANIFEST.json").write_text((PKG / f"MANIFEST_{PKG_NAME}.json").read_text())
    tradestreams = {c: {s: {k: v[k] for k in v if k != "silent_gaps"} for s, v in d.items()} for c, d in gaps["trade_streams"].items()}
    fund = {s: {k: v.get(k) for k in ("rows", "first_us", "last_us", "silent_gap_count")} for s, v in gaps["funding_streams"].items()}
    fvp = OUT / "verify" / "fast_verify_spot.jsonl"
    fv = [json.loads(l) for l in fvp.read_text().splitlines() if l.startswith("{")] if fvp.exists() else []
    ready = {
        "ready_utc": NOW,
        "tar_input": {k: inp[k] for k in ("tar", "sha256", "sha256_file", "bytes", "members")},
        **({"tar_1s_separate": {k: s1[k] for k in ("tar", "sha256", "sha256_file", "bytes", "members")}} if s1 else {}),
        "period_utc": {"window_start": f"{T_START}T00:00:00Z", "window_end_exclusive": f"{T_END_EXCL}T00:00:00Z",
                       "excluded": T_NOTE},
        "symbols": {c: sorted(d) for c, d in gaps["trade_streams"].items()},
        "gap_summary": {"trade_streams": tradestreams, "funding_streams": fund, "archive_missing_hours": miss,
                        "silent_threshold_s": gaps["silent_threshold_s"]},
        "verification": {
            "archive_hour_files": len(hours), "archive_hour_files_missing": sum(1 for r in hours if r.get("missing")),
            "source_bad_lines": sum(r.get("bad", 0) for r in hours),
            "duplicates_dropped_within_hour_file": sum(r.get("dup", 0) for r in hours),
            "duplicate_conflicts": sum(r.get("dup_conflict", 0) for r in hours),
            "cross_file_duplicates_dropped": {c: {s: v["cross_file_dup_dropped"] for s, v in d.items()} for c, d in gaps["trade_streams"].items()},
            "out_of_hour_trades_bucketed_by_trade_time": sum(r.get("out_of_hour", 0) for r in hours if r.get("category") in ("crypto_spot", "crypto_perp")),
            "price_qty_raw_mismatch": sum(r.get("mismatch_price", 0) + r.get("mismatch_qty", 0) + r.get("mismatch_mark", 0) + r.get("mismatch_rate", 0) for r in hours),
            "bars_vs_reference_spot_2026-10-28_to_11-11": {"checked": len(fv), "matched": sum(1 for r in fv if r["bars_match"]),
                "unmatched": [f"{r["symbol"]} {r["date"]}" for r in fv if not r["bars_match"]],
                "note": "unmatched = 11-11 reference is a partial day (stale) or one trade at 23:59 UTC bucketed by trade time vs archive-file membership"},
        },
    }
    (OUT / "READY.txt").write_text(json.dumps(ready, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({"input_bytes": inp["bytes"], "input_sha": inp["sha256"], "s1_sha": (s1 or {}).get("sha256")}), flush=True)

if __name__ == "__main__":
    main()
