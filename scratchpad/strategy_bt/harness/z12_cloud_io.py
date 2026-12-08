"""Transport pinned job inputs and closed parts using presigned HTTPS URLs."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

ROOT = Path("/home/noroot/CODE/Coin_Trade/trading_data")
ARTIFACT = re.compile(r"z8_(coin|us)_[0-9]{8}\.(parquet|receipt\.json)|manifest\.json|z12_binding\.json")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("redirect is forbidden")


def request(url, method, payload=None):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.fragment or not parsed.query):
        raise ValueError("invalid presigned HTTPS URL")
    opener = build_opener(NoRedirect())
    return opener.open(Request(url, data=payload, method=method), timeout=20)


def sha(blob):
    return sha256(blob).hexdigest()


def fetch(path, pin, cap):
    size = pin["bytes"]
    if (type(size) is not int or not 1 <= size <= cap
            or not re.fullmatch("[a-f0-9]{64}", pin["sha256"])):
        raise ValueError("invalid download pin")
    with request(pin["url"], "GET") as response:
        blob = response.read(size + 1)
    if len(blob) != size or sha(blob) != pin["sha256"]:
        raise ValueError("download hash or size differs")
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_bytes(blob)
    pending.replace(path)


def download(config):
    mandatory = {"code.tar", "batch.json"}
    options = {"z8_k3_coin.parquet", "z8_k3_us.parquet"}
    gets = config["get"]
    names = set(gets)
    if not mandatory <= names <= mandatory | options or not names & options:
        raise ValueError("input object inventory differs")
    for name, pin in gets.items():
        fetch(Path("inputs") / name, pin, 512 * 1024**2 if name in options else 16 * 1024**2)
    for name, pin in config.get("resume", {}).items():
        if not ARTIFACT.fullmatch(name) or name == "manifest.json":
            raise ValueError("invalid resume checkpoint name")
        fetch(Path("results") / name, pin, 128 * 1024**2)


def extract(_config):
    repo = ROOT.parent
    with tarfile.open("inputs/code.tar", mode="r:") as archive:
        members = archive.getmembers()
        if any(not (member.isdir() or member.isfile())
               or not Path(member.name).parts
               or Path(member.name).parts[0] != "scratchpad"
               or ".." in Path(member.name).parts for member in members):
            raise ValueError("archive contains unexpected paths or links")
        archive.extractall(repo, members=members, filter="data")


def upload(config):
    output = Path("results")
    manifest_file = output / "manifest.json"
    binding = output / "z12_binding.json"
    puts = config["put"]

    def send(name):
        blob = (output / name).read_bytes()
        for attempt in range(3):
            try:
                with request(puts[name], "PUT", blob):
                    return
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(attempt + 1)

    # The run log is useful even if staging or evaluation failed.
    send("run.log")
    closed = sorted(path.name for path in output.glob("z8_*.parquet"))
    if manifest_file.exists():
        manifest = json.loads(manifest_file.read_bytes())
        if set(closed) != set(manifest["parts"]):
            raise ValueError("manifest does not match closed part inventory")
    names = ["z12_binding.json"] if binding.exists() else []
    for name in closed:
        if not ARTIFACT.fullmatch(name):
            raise ValueError("unexpected checkpoint name")
        names.extend((name, name.removesuffix(".parquet") + ".receipt.json"))
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(send, names))
    if manifest_file.exists():
        send("manifest.json")


def main():
    if (os.environ.get("TRADING_DATA_DIR") != str(ROOT)
            or os.environ.get("Z12_JOB_ROOT") != str(ROOT / "z12")
            or Path.cwd() != (ROOT / "z12").resolve()):
        raise ValueError("unexpected Z12 cloud root")
    with Path("job.env").open("rb") as handle:
        config = json.loads(handle.read(16 * 1024**2 + 1))
    if (set(config) - {"get", "put", "resume"} or sys.argv[1:] not in (["download"], ["extract"], ["upload"])):
        raise ValueError("invalid job.env or cloud I/O action")
    {"download": download, "extract": extract, "upload": upload}[sys.argv[1]](config)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Request exceptions may contain the complete bearer URL.
        print(f"Z12 cloud I/O failed ({type(exc).__name__})", file=sys.stderr)
        raise SystemExit(1) from None
