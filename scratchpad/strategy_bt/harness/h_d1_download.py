"""Collect the H10 delisting cohort from Binance Public Data using curl."""
import csv
import hashlib
import os
import re
import subprocess
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_trading_data

UM = dict(
    LUNA="2205", FTT="2211", SRM="2211", RAY="2211", ANC="2205",
    HNT="2303", BTS="2208", SC="2206", YFII="2204", AKRO="2205",
    DODO="2205", BZRX="2112", BTCST="2103", DOTECO="2102", LEND="2010",
    BTT="2201", **{"1000BTTC": "2204"}, KEEP="2202", COCOS="2305",
)
SPOT_REUSE = {"LUNAUSDT": "2022-05", "FTTUSDT": "2022-11"}
# H10 provides examples, not the complete list. These confirmed members remain
# eligible if the archive contains post-termination placeholders.
SPOT_H10 = dict(
    UST="2205", SRM="2211", ANC="2212", MIR="2212", TRIBE="2211",
    HNT="2210", REP="2212", TORN="2212", YFII="2308", BTCST="2211",
    AUTO="2304", NEBL="2304", BEAM="2301", AION="2302", MITH="2212",
    GTO="2211", BTG="2210", NBS="2210", BCHSV="1904", HC="2011",
)
SPOT_PREFIX = "data/spot/monthly/klines/"
BUCKET = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
BASE = "https://data.binance.vision"
LAST_MONTH = "2023-10"
FIELDS = ("key", "size_bytes", "sha256", "crc_verified")
ZIP_MONTH = re.compile(r"-(20[0-9]{2}-(?:0[1-9]|1[0-2]))\.zip$")


def curl(url, output=None):
    time.sleep(0.2)
    return subprocess.run(
        ["curl", "-q", "--silent", "--show-error", "--fail", "--retry", "3",
         "--retry-max-time", "75", "--connect-timeout", "10", "--max-time", "60",
         "--limit-rate", "1M", "--proto", "=https", "--noproxy", "*",
         *([] if output is None else ["--output", str(output)]), url],
        capture_output=True, check=True,
    ).stdout


def listing(prefix, delimiter=None):
    params = {"list-type": 2, "prefix": prefix}
    if delimiter:
        params["delimiter"] = delimiter
    while True:
        root = ElementTree.fromstring(curl(f"{BUCKET}?{urlencode(params)}"))
        for item in root.findall("{*}Contents"):
            yield item.findtext("{*}Key"), int(item.findtext("{*}Size"))
        for item in root.findall("{*}CommonPrefixes"):
            yield item.findtext("{*}Prefix"), None
        token = root.findtext("{*}NextContinuationToken")
        if not token:
            return
        params["continuation-token"] = token


def month(key):
    match = ZIP_MONTH.search(key)
    return match.group(1) if match else ""


def full_month(short):
    return f"20{short[:2]}-{short[2:]}"


def spot_files(symbol):
    prefix = f"{SPOT_PREFIX}{symbol}/1m/"
    files = [(k, size) for k, size in listing(prefix) if month(k)]
    known = SPOT_REUSE.get(symbol) or (
        full_month(SPOT_H10[symbol[:-4]]) if symbol[:-4] in SPOT_H10 else None
    )
    # Use only object names/size metadata to identify absence in November.
    if not known and any(month(k) == "2023-11" for k, _ in files):
        return []
    return [(k, size) for k, size in files if month(k) <= min(known or LAST_MONTH, LAST_MONTH)]


def um_files(item):
    asset, end = item
    symbol = asset + "USDT"
    collected = []
    for kind, interval in (("klines", "1m/"), ("fundingRate", ""), ("markPriceKlines", "1m/")):
        prefix = f"data/futures/um/monthly/{kind}/{symbol}/{interval}"
        for key, size in listing(prefix):
            if month(key) and month(key) <= full_month(end):
                collected.append((key, size))
    return collected


def verify(path, size):
    if path.stat().st_size != size:
        raise ValueError(f"Size mismatch: {path.name}")
    with zipfile.ZipFile(path) as archive:
        if archive.namelist() != [path.name.removesuffix(".zip.part").removesuffix(".zip") + ".csv"]:
            raise ValueError(f"Unexpected ZIP contents: {path.name}")
        if archive.testzip() is not None:
            raise ValueError(f"CRC mismatch: {path.name}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(root, entry):
    key, size = entry
    if not month(key) or month(key) > LAST_MONTH:
        raise ValueError("Archive month outside D1 bounds")
    if not re.fullmatch(r"data/[A-Za-z0-9_./-]+\.zip", key):
        raise ValueError("Invalid object key")
    dest = require_within_trading_data(root / key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        return key, size, verify(dest, size), True
    partial = require_within_trading_data(dest.with_suffix(".zip.part"))
    curl(f"{BASE}/{key}", partial)
    digest = verify(partial, size)
    partial.rename(dest)
    return key, size, digest, True


def main():
    td = require_trading_data_dir(os.getenv("TRADING_DATA_DIR"))
    root = require_within_trading_data(td / "external/crypto/binance_delisted")
    root.mkdir(parents=True, exist_ok=True)
    manifest = require_within_trading_data(root / "MANIFEST.csv")
    plan = require_within_trading_data(root / "d1_plan.csv")
    with ThreadPoolExecutor(max_workers=8) as pool:
        if not plan.exists():
            um = sum(pool.map(um_files, UM.items()), [])
            print(f"UM planned: {len(um)} archives", flush=True)
            symbols = [k.rstrip("/").split("/")[-1] for k, _ in listing(SPOT_PREFIX, "/")]
            symbols = [s for s in symbols if re.fullmatch(r"[A-Z0-9]+USDT", s)
                       and not s[:-4].endswith(("UP", "DOWN", "BULL", "BEAR"))]
            spot = sum(pool.map(spot_files, symbols), [])
            entries = sorted(um + spot)
            with plan.open("x", newline="") as stream:
                csv.writer(stream).writerows(entries)
        with plan.open(newline="") as stream:
            entries = [(key, int(size)) for key, size in csv.reader(stream)]
        print(f"Planned: {len(entries)} archives", flush=True)
        temp_manifest = require_within_trading_data(root / "d1_manifest.csv.part")
        with temp_manifest.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(FIELDS)
            for count, row in enumerate(pool.map(lambda item: download(root, item), entries), 1):
                writer.writerow(row)
                if count % 100 == 0:
                    stream.flush()
                    print(f"Verified: {count}/{len(entries)}", flush=True)
        temp_manifest.replace(manifest)


if __name__ == "__main__":
    main()
