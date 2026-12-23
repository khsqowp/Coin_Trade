#!/usr/bin/env python3
"""V1: Binance public announcement collector (CMS article list). Stdlib only.

Usage (server):
  export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONIOENCODING=utf-8
  .venv/bin/python -X utf8 scratchpad/strategy_bt/harness/V1_announcements.py [catalogId ...]

Writes under $TRADING_DATA_DIR/external/crypto/binance_announcements/:
  raw/cat{ID}_p{PAGE}.json   exact response bodies
  events.csv                 clean event table (publish time UTC, before 2026-12-01 only)
  run_summary.json           per-catalog status, counts, quality checks
  MANIFEST.csv               sha256 of every output file

No prices are fetched or read. Refused responses (non-200, non-JSON, code != 000000)
are logged and the crawl of that catalog stops; no header or proxy workaround is attempted.
"""
import csv
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

LIST_URL = ("https://www.binance.com/bapi/apex/v1/public/cms/article/list/query"
            "?type=1&catalogId={cid}&pageNo={page}&pageSize=50")
UA = "research-client/1.0"  # generic client name, no personal/project data
SLEEP_S = 1.5               # polite pacing between requests
CUTOFF_MS = int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
DEFAULT_CATALOGS = [48, 161]  # 48 = New Cryptocurrency Listing, 161 = Delisting

TD = Path(os.environ["TRADING_DATA_DIR"])
OUT = TD / "external" / "crypto" / "binance_announcements"
RAW = OUT / "raw"

# Uppercase ticker-like tokens; title words that are not symbols are dropped.
STOP = {"BINANCE", "WILL", "DELIST", "DELISTS", "DELISTING", "FUTURES", "MARGIN", "SPOT",
        "PERPETUAL", "CONTRACT", "USD", "TRADFI", "ON", "AND", "OF", "THE", "TO", "FOR",
        "NEW", "CROSS", "ISOLATED", "REMOVE", "ADD", "LIST", "LAUNCH", "MONITORING", "TAG",
        "NOTICE", "REGARDING", "OPTIONS", "SEED", "APPLIED", "HODLER", "AIRDROPS", "WITH",
        "FROM", "BY", "AT", "IN", "OPEN", "UPDATE", "PAIRS", "TRADING", "ALL", "API"}
TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9]{1,19}(?![A-Za-z0-9])")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def fetch(cid, page):
    req = urllib.request.Request(LIST_URL.format(cid=cid, page=page),
                                 headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def get_with_backoff(cid, page, log):
    """429 is rate limiting: wait and retry (pacing), never change headers or IP."""
    delays = [30, 60, 120, 240]
    for i in range(len(delays) + 1):
        status, body = fetch(cid, page)
        if status != 429:
            return status, body
        log.append(f"cat{cid} p{page}: HTTP 429 rate-limit, attempt {i + 1}, backing off")
        if i < len(delays):
            time.sleep(delays[i])
    return status, body


def crawl(cid, log):
    """Return (articles, catalog_name, total). Stops on a final refusal without workaround."""
    articles, name, total, page = [], None, None, 1
    while True:
        status, body = get_with_backoff(cid, page, log)
        try:
            d = json.loads(body)
        except ValueError:
            log.append(f"cat{cid} p{page}: HTTP {status} non-JSON -> stopped (refusal, not evaded)")
            break
        if status != 200 or d.get("code") != "000000" or not d.get("data"):
            log.append(f"cat{cid} p{page}: HTTP {status} code={d.get('code')} -> stopped (refusal)")
            break
        (RAW / f"cat{cid}_p{page:04d}.json").write_bytes(body)
        cat = d["data"]["catalogs"][0]
        name, total = cat.get("catalogName"), cat.get("total")
        arts = cat.get("articles") or []
        if not arts:
            break
        articles += arts
        if total and len(articles) >= total:
            break
        page += 1
        time.sleep(SLEEP_S)
    return articles, name, total


def classify(cid, title):
    if re.search(r"Monitoring Tag", title, re.I):
        return "monitoring_tag", "monitoring"
    if re.search(r"\bDelist", title, re.I):
        if re.search(r"Futures|Perpetual|USD[^A-Za-z ]?-?M|COIN-M|Contract", title, re.I):
            return "delisting", "futures"
        if re.search(r"\bMargin\b", title, re.I):
            return "delisting", "margin"
        return "delisting", "spot"
    if cid == 48 and re.search(r"\b(Will List|Lists|Will Launch|Launch|New Listing|Will Open|Introducing)\b",
                               title, re.I):
        return "new_listing", "listing"
    return None, None


def symbols_of(title):
    seen = []
    for tok in TOKEN.findall(title):
        if tok not in STOP and tok not in seen:
            seen.append(tok)
    return seen


def ms_to_utc(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv):
    catalogs = [int(x) for x in argv] or DEFAULT_CATALOGS
    RAW.mkdir(parents=True, exist_ok=True)
    log, summary, by_id = [], {"catalogs": {}}, {}
    for cid in catalogs:
        arts, name, total = crawl(cid, log)
        dup_same = dup_diff = 0
        for a in arts:
            prev = by_id.get(a["id"])
            if prev is None:
                by_id[a["id"]] = dict(a, _cat=cid)
            elif prev["releaseDate"] == a["releaseDate"]:
                dup_same += 1
            else:
                dup_diff += 1
        summary["catalogs"][cid] = {"catalogName": name, "apiTotal": total, "fetched": len(arts),
                                    "dup_same_ts": dup_same, "dup_diff_ts": dup_diff}

    rows, unclassified, dropped = [], Counter(), 0
    for a in by_id.values():
        etype, sub = classify(a["_cat"], a["title"])
        if etype is None:
            unclassified[a["_cat"]] += 1
            continue
        if a["releaseDate"] >= CUTOFF_MS:
            dropped += 1
            continue
        syms = symbols_of(a["title"])
        m = DATE.search(a["title"])
        rows.append({"event_type": etype, "subtype": sub, "publish_utc": ms_to_utc(a["releaseDate"]),
                     "publish_ms": a["releaseDate"], "symbols": ";".join(syms),
                     "n_symbols": len(syms), "article_id": a["id"], "article_code": a["code"],
                     "catalog_id": a["_cat"], "title": a["title"],
                     "title_date": m.group(0) if m else ""})
    rows.sort(key=lambda r: (r["publish_ms"], r["article_id"]))

    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "events.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    per = Counter((r["event_type"], r["subtype"], r["publish_utc"][:4]) for r in rows)
    summary["events_per_type_year"] = {f"{k[0]}/{k[1]}/{k[2]}": v for k, v in sorted(per.items())}
    summary["events_total"] = len(rows)
    summary["dropped_ge_2026_12_01"] = dropped
    summary["unclassified_by_catalog"] = dict(unclassified)
    summary["refusals"] = log
    summary["multi_symbol_rows"] = sum(1 for r in rows if r["n_symbols"] > 1)
    summary["zero_symbol_rows"] = sum(1 for r in rows if r["n_symbols"] == 0)
    (OUT / "run_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    files = sorted(p for p in OUT.rglob("*") if p.is_file() and p.name != "MANIFEST.csv")
    with (OUT / "MANIFEST.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "sha256", "bytes", "fetched_utc"])
        for p in files:
            w.writerow([str(p.relative_to(OUT)), hashlib.sha256(p.read_bytes()).hexdigest(),
                        p.stat().st_size, now])
    print(json.dumps({"events": len(rows), "files": len(files), "dropped": dropped,
                      "refusals": log, "catalogs": summary["catalogs"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
