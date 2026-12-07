"""Bounded Binance Vision UM acquisition for September 2019 through October 2020."""
import argparse
import concurrent.futures
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener
import zipfile

import pandas as pd

sys.path.insert(0, str(Path(__file__).absolute().parent.parent / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_trading_data

MONTHS = tuple(str(m) for m in pd.period_range("2019-09", "2020-10", freq="M"))
START = pd.Timestamp("2019-09-01", tz="UTC")
STOP = pd.Timestamp("2020-11-01", tz="UTC")
BASE = "https://data.binance.vision/data/futures/um/"
LIMIT = 20_000_000_000
OBJECT_LIMIT = 8_000_000
SYMBOL = re.compile(r"[A-Z0-9]{2,30}USDT")
# Probe additional early contracts independently of the current exchange universe.
EXTRA = """ALGO BAL BAND BAT BEL BLZ COMP COTI DASH DEFI EGLD ENJ EOS FTM HNT IOST IOTA
    KAVA KNC LEND MANA MKR NEO NMR OMG ONT QTUM REN SAND SNX SRM SUSHI SXP THETA
    TOMO VET WAVES XLM XMR XTZ YFI YFII ZEC ZIL ZRX BZRX""".split()
KLINE = "open_time open high low close volume close_time quote_volume trades taker_base taker_quote ignore".split()
FUND = "calc_time funding_interval_hours last_funding_rate".split()


def paths():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if Path.cwd() != root.parent:
        raise RuntimeError("run from Coin_Trade")
    base = require_within_trading_data(root / "external/crypto")
    out = require_within_trading_data(base / "data1_um_early")
    return base, out


def archive_key(kind, symbol, month):
    if kind not in ("klines", "fundingRate") or not SYMBOL.fullmatch(symbol) or month not in MONTHS:
        raise ValueError("invalid DATA1 archive key")
    interval = "1d" if kind == "klines" else kind
    directory = f"{symbol}/1d" if kind == "klines" else symbol
    return f"{kind}/{directory}/{symbol}-{interval}-{month}.zip"


def candidates(base):
    symbols = {s + "USDT" for s in EXTRA}
    for route in ("binance/um_klines_1m", "binance_delisted/data/futures/um/monthly/klines"):
        directory = require_within_trading_data(base / route)
        for sub in directory.iterdir():
            if not SYMBOL.fullmatch(sub.name):
                continue
            sub = require_within_trading_data(sub)
            if route.startswith("binance_delisted"):
                sub = require_within_trading_data(sub / "1m")
                name = f"{sub.parent.name}-1m-{{}}.zip"
                symbol = sub.parent.name
            else:
                name, symbol = "{}.parquet", sub.name
            if any(require_within_trading_data(sub / name.format(m)).is_file() for m in MONTHS):
                symbols.add(symbol)
    return sorted(symbols)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Download:
    def __init__(self):
        self.lock = threading.Lock()
        self.next = 0.0
        self.bytes = 0

    def get(self, url, limit):
        for attempt in range(4):
            with self.lock:
                time.sleep(max(0, self.next - time.monotonic()))
                self.next = time.monotonic() + 0.25
            try:
                opener = build_opener(ProxyHandler({}), NoRedirect())
                with opener.open(url, timeout=20) as response:
                    with self.lock:
                        if self.bytes + limit + 1 > LIMIT:
                            raise RuntimeError("download cap reached")
                        self.bytes += limit + 1
                    payload = response.read(limit + 1)
                    with self.lock:
                        self.bytes -= limit + 1 - len(payload)
                    if len(payload) > limit:
                        raise ValueError("archive exceeds object limit")
                    return payload
            except HTTPError as exc:
                code = exc.code
                retry = exc.headers.get("Retry-After", "")
                exc.close()
                if code == 404:
                    return None
                if code != 429 and code < 500:
                    raise
                if attempt == 3:
                    raise
                delay = int(retry) if retry.isdecimal() else 2 ** (attempt + 1)
                with self.lock:
                    self.next = max(self.next, time.monotonic() + delay)
            except URLError:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        raise RuntimeError("request retries exhausted")


def write(path, body):
    path = require_within_trading_data(path)
    if path.is_file() and path.read_bytes() == body:
        return
    temp = require_within_trading_data(path.with_name(path.name + ".part"))
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(body)
    os.replace(temp, path)


def fetch_key(download, out, key, *, daily=False):
    target = require_within_trading_data(out / ("raw_daily" if daily else "raw") / key)
    url = BASE + ("daily/" if daily else "monthly/") + key
    checksum = require_within_trading_data(target.with_suffix(".zip.CHECKSUM"))
    raw_checksum = checksum.read_bytes() if checksum.is_file() else download.get(url + ".CHECKSUM", 512)
    if raw_checksum is None:
        return False
    fields = raw_checksum.decode("ascii").split()
    if len(fields) != 2 or not re.fullmatch("[a-f0-9]{64}", fields[0]) or fields[1] != target.name:
        raise ValueError(f"invalid checksum sidecar for {key}")
    body = target.read_bytes() if target.is_file() else download.get(url, OBJECT_LIMIT)
    if body is None or hashlib.sha256(body).hexdigest() != fields[0]:
        raise ValueError(f"checksum mismatch for {key}")
    target.parent.mkdir(parents=True, exist_ok=True)
    write(target, body)
    write(checksum, raw_checksum)
    return True


def fetch(download, out, kind, symbol, month):
    return fetch_key(download, out, archive_key(kind, symbol, month))


def daily_key(symbol, day):
    date = pd.Timestamp(day, tz="UTC")
    if not START <= date < pd.Timestamp("2020-01-01", tz="UTC") or date.strftime("%Y-%m-%d") != day:
        raise ValueError("invalid DATA1 2019 daily date")
    return archive_key("klines", symbol, day[:7]).replace(day[:7] + ".zip", day + ".zip")


def minute_key(symbol, month):
    return archive_key("klines", symbol, month).replace("/1d/", "/1m/").replace("-1d-", "-1m-")


def parse(body, kind, symbol, month, interval="1d", day=None):
    key = archive_key(kind, symbol, month)
    if day is not None:
        if kind != "klines" or day[:7] != month or interval != "1d":
            raise ValueError("invalid DATA1 daily source")
        key = daily_key(symbol, day)
    expected = Path(key).with_suffix(".csv").name.replace("-1d-", f"-{interval}-")
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        info, = archive.infolist()
        if info.filename != expected or info.file_size > 20_000_000:
            raise ValueError("unexpected archive member")
        names = KLINE if kind == "klines" else FUND
        with archive.open(info) as file:
            rows = list(csv.reader(io.TextIOWrapper(file, encoding="utf-8-sig")))
    if rows and rows[0] and rows[0][0] == names[0]:
        rows.pop(0)
    if any(len(row) != len(names) for row in rows):
        raise ValueError("unexpected CSV column count")
    frame = pd.DataFrame(rows, columns=names)
    frame = frame.apply(pd.to_numeric, errors="raise")
    ts = frame[names[0]]
    start = pd.Timestamp(day or month, tz="UTC")
    stop = start + (pd.Timedelta(days=1) if day else pd.offsets.MonthBegin())
    low, high = start.value // 1_000_000, stop.value // 1_000_000
    if frame.empty or ts.isna().any() or not ((ts % 1 == 0) & (ts >= low) & (ts < high)).all():
        raise ValueError("row timestamp outside archive month")
    if not ts.is_monotonic_increasing or ts.duplicated().any():
        raise ValueError("disordered or duplicate archive timestamps")
    return frame.reset_index(drop=True)


def acquire():
    base, out = paths()
    if shutil.disk_usage(base).free < 40_000_000_000:
        raise RuntimeError("less than 40 GB free")
    out.mkdir(exist_ok=True)
    symbols = candidates(base)
    download = Download()

    def get_symbol(symbol):
        result = {}
        for month in MONTHS:
            if fetch(download, out, "klines", symbol, month):
                result[month] = fetch(download, out, "fundingRate", symbol, month)
        return symbol, result

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        result = dict(pool.map(get_symbol, symbols))
    write(out / "data1_acquisition.json", (json.dumps({
        "candidates": result, "successful_response_body_bytes_this_run": download.bytes,
        "cutoff_exclusive": STOP.isoformat(),
    }, indent=2) + "\n").encode())
    print(f"{len(symbols)} symbols probed, {sum(bool(v) for v in result.values())} with bars, {download.bytes} bytes")


def daily_jobs():
    # Early contract candidates. September predates the other listed markets;
    # only BTC is probed before November.
    return [(symbol, d.date().isoformat())
            for d in pd.date_range(START, pd.Timestamp("2019-12-31", tz="UTC"))
            for symbol in (("BTCUSDT",) if d.month < 11 else
                           ("BTCUSDT", "ETHUSDT", "BCHUSDT"))]


def acquire_2019_daily():
    base, out = paths()
    if shutil.disk_usage(base).free < 40_000_000_000:
        raise RuntimeError("less than 40 GB free")
    out.mkdir(exist_ok=True)
    jobs = daily_jobs()
    download = Download()

    def get(job):
        symbol, day = job
        return fetch_key(download, out, daily_key(symbol, day), daily=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        found = [job for job, exists in zip(jobs, pool.map(get, jobs)) if exists]
    write(out / "data1_2019_daily.json", (json.dumps({
        "found": found, "jobs": len(jobs),
        "successful_response_body_bytes_this_run": download.bytes,
    }, indent=2) + "\n").encode())
    print(f"2019 daily: {len(found)}/{len(jobs)} files, {download.bytes} bytes")


def acquire_settlement_minutes():
    base, out = paths()
    if shutil.disk_usage(base).free < 40_000_000_000:
        raise RuntimeError("less than 40 GB free")
    quality = json.loads(require_within_trading_data(out / "data1_quality.json").read_text())
    jobs = []
    for symbol, month_map in quality["acquisition"]["candidates"].items():
        for month, available in month_map.items():
            if not available:
                continue
            # Keep local minute data where available. A previous month may be needed for UTC midnight.
            for m in (month, str(pd.Period(month) - 1)):
                if m not in MONTHS:
                    continue
                local = base / "binance/um_klines_1m" / symbol / f"{m}.parquet"
                old = base / "binance_delisted/data/futures/um/monthly" / minute_key(symbol, m)
                if not any(require_within_trading_data(p).is_file() for p in (local, old)):
                    jobs.append((symbol, m))
    jobs = sorted(set(jobs))
    download = Download()

    def get(job):
        return fetch_key(download, out, minute_key(*job))

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        missing = [job for job, exists in zip(jobs, pool.map(get, jobs)) if not exists]
    write(out / "data1_minutes.json", (json.dumps({
        "jobs": len(jobs), "missing": missing, "successful_response_body_bytes_this_run": download.bytes,
    }, indent=2) + "\n").encode())
    print(f"Settlement minute coverage: {len(jobs) - len(missing)}/{len(jobs)} archives, {download.bytes} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--daily-2019", action="store_true")
    mode.add_argument("--settlement-minutes", action="store_true")
    args = parser.parse_args()
    if args.daily_2019:
        acquire_2019_daily()
    elif args.settlement_minutes:
        acquire_settlement_minutes()
    else:
        acquire()
