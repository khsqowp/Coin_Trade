"""Z50: resumable, checksum-verified download of Binance public monthly archives, 2017-08..2019-12 only.

Writes raw zips under TRADING_DATA_DIR/external/binance_vision_2017_2019/raw and a manifest.json.
No request is made for any month after 2019-12 (date guard).
"""
import csv, hashlib, io, json, os, time, urllib.error, urllib.request, zipfile
from datetime import datetime, timezone
from pathlib import Path

EXPECTED_ROOT = "/home/noroot/CODE/Coin_Trade/trading_data"
ROOT = Path(os.environ["TRADING_DATA_DIR"]) / "external/binance_vision_2017_2019"
BASE = "https://data.binance.vision/data"
SLEEP = 0.2
CUTOFF_MS = int(datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
SPOT_MONTHS = [f"{y}-{m:02d}" for y in (2017, 2018, 2019) for m in range(1, 13)
               if (y, m) >= (2017, 8)]
UM_MONTHS = ["2019-09", "2019-10", "2019-11", "2019-12"]
INTERVALS = ("1d", "1h")


def symbols():
    import numpy as np
    path = Path(EXPECTED_ROOT) / "external/crypto/data1_um_early/data1_daily_arrays.npz"
    with np.load(path, allow_pickle=False) as archive:
        return [str(s) for s in archive["symbols"]]


def jobs(syms):
    assert max(SPOT_MONTHS + UM_MONTHS) <= "2019-12", "date guard"
    for sym in syms:
        for iv in INTERVALS:
            for ym in SPOT_MONTHS:
                yield f"spot/klines/{sym}/{iv}/{sym}-{iv}-{ym}.zip", f"{BASE}/spot/monthly/klines/{sym}/{iv}/{sym}-{iv}-{ym}.zip"
            for ym in UM_MONTHS:
                yield f"um/klines/{sym}/{iv}/{sym}-{iv}-{ym}.zip", f"{BASE}/futures/um/monthly/klines/{sym}/{iv}/{sym}-{iv}-{ym}.zip"
        for ym in UM_MONTHS:
            yield f"um/fundingRate/{sym}/{sym}-fundingRate-{ym}.zip", f"{BASE}/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{ym}.zip"


def fetch(url):
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "research-archive-client/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                body = r.read()
            time.sleep(SLEEP)
            return body
        except urllib.error.HTTPError as e:
            time.sleep(SLEEP)
            if e.code in (403, 404):
                return None
            last = e
        except OSError as e:
            last = e
        time.sleep(2 ** attempt)
    raise RuntimeError(f"fetch failed {url}: {last}")


def sha256(blob):
    return hashlib.sha256(blob).hexdigest()


def parse(blob):
    """Return row count, first/last open_time, unit, zero-volume rows; guard against post-2019 bars."""
    rows, zero, first, last, unit = 0, 0, None, None, None
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        names = zf.namelist()
        assert len(names) == 1, names
        with zf.open(names[0]) as fh:
            for rec in csv.reader(io.TextIOWrapper(fh, encoding="utf-8")):
                if not rec or not rec[0].isdigit():
                    continue
                ts = int(rec[0])
                unit = "ms" if len(rec[0]) == 13 else "us" if len(rec[0]) == 16 else "other"
                ms = ts // 1000 if unit == "us" else ts
                if ms >= CUTOFF_MS:
                    raise ValueError(f"bar at/after 2020-01-01 in archive: {ts}")
                rows += 1
                zero += float(rec[5]) == 0.0
                first = ms if first is None else min(first, ms)
                last = ms if last is None else max(last, ms)
    return dict(rows=rows, zero_volume_rows=zero, first_open_ms=first, last_open_ms=last, unit=unit)


def main():
    assert os.environ.get("TRADING_DATA_DIR") == EXPECTED_ROOT, "TRADING_DATA_DIR mismatch"
    (ROOT / "raw").mkdir(parents=True, exist_ok=True)
    mpath = ROOT / "manifest.json"
    manifest = json.loads(mpath.read_text()) if mpath.exists() else {"files": {}}
    syms = symbols()
    manifest["universe"] = syms
    n_req = 0
    for rel, url in jobs(syms):
        entry = manifest["files"].get(rel)
        if entry and entry["status"] in ("ok", "absent"):
            continue
        pair = rel.replace("/1h/", "/1d/").replace("-1h-", "-1d-") if "/1h/" in rel else None
        if pair and manifest["files"].get(pair, {}).get("status") == "absent":
            # Same-month 1d archive is absent, so the paired 1h archive is treated as absent too.
            manifest["files"][rel] = {"status": "absent", "url": url,
                                      "note": "not requested: paired 1d archive absent"}
            continue
        cks = fetch(url + ".CHECKSUM"); n_req += 1
        if cks is None:
            manifest["files"][rel] = {"status": "absent", "url": url}
        else:
            expected = cks.decode().split()[0]
            dst = ROOT / "raw" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists() and sha256(dst.read_bytes()) == expected:
                blob = dst.read_bytes()
            else:
                blob = fetch(url); n_req += 1
                if blob is None:
                    manifest["files"][rel] = {"status": "absent", "url": url, "note": "checksum without zip"}
                    blob = None
                elif sha256(blob) != expected:
                    manifest["files"][rel] = {"status": "checksum_mismatch", "url": url}
                    blob = None
                else:
                    tmp = dst.with_suffix(".part")
                    tmp.write_bytes(blob)
                    os.replace(tmp, dst)
            if blob is not None:
                info = parse(blob)
                manifest["files"][rel] = {"status": "ok", "url": url, "file": f"raw/{rel}",
                                          "bytes": len(blob), "sha256": expected, **info}
        mpath.write_text(json.dumps(manifest, indent=1, sort_keys=True))
    print("requests this run", n_req, "entries", len(manifest["files"]))


if __name__ == "__main__":
    main()
