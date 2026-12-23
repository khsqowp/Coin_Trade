#!/usr/bin/env python3
"""V7 flow data collector. Free no-key public endpoints only. Stores raw JSON,
a normalized CSV, fetch metadata and a sha256 manifest. No prices are fetched or joined.
Rows dated 2026-12-01 or later are dropped."""
import csv, hashlib, json, os, time, urllib.error, urllib.request
import datetime as dt
from pathlib import Path

UA = "research-probe/1.0"
CUTOFF = "2026-12-01"
OUT = Path(os.environ["TRADING_DATA_DIR"]) / "external/crypto/flows"
RAW = OUT / "raw"
FETCH_UTC = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
CM_URL = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
CM_METRICS = ["FlowInExNtv", "FlowOutExNtv", "AdrActCnt"]
DL_URL = "https://stablecoins.llama.fi/stablecoincharts/all"
LOG = []


def get(url, label):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                body = r.read()
                LOG.append({"label": label, "http": r.status, "bytes": len(body), "fetch_utc": FETCH_UTC})
                return json.loads(body)
        except urllib.error.HTTPError as e:
            LOG.append({"label": label, "http": e.code, "bytes": 0, "fetch_utc": FETCH_UTC})
            if e.code == 429 and attempt < 2:
                time.sleep(30 * (attempt + 1))  # polite backoff only
                continue
            raise SystemExit(f"STOP {label}: HTTP {e.code} (refusal or limit, not evaded)")
    raise SystemExit(f"STOP {label}: retries exhausted")


def cm_fetch():
    rows, token, page = [], None, 0
    while True:
        q = (f"assets=btc&metrics={','.join(CM_METRICS)}&frequency=1d&start_time=2010-01-01"
             f"&end_time=2026-11-30&page_size=10000")
        if token:
            q += f"&next_page_token={token}"
        doc = get(f"{CM_URL}?{q}", f"cm_page{page}")
        (RAW / f"cm_btc_flows_page{page:03d}.json").write_text(json.dumps(doc), encoding="utf-8")
        rows.extend(doc.get("data", []))
        token = doc.get("next_page_token")
        page += 1
        if not token:
            return rows
        time.sleep(1.0)


def dl_fetch():
    doc = get(DL_URL, "defillama_stablecoins")
    (RAW / "defillama_stablecoins_all.json").write_text(json.dumps(doc), encoding="utf-8")
    return doc


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    # Coin Metrics: one row per day, status columns kept so flash values can be identified.
    cm_raw = cm_fetch()
    status_keys = sorted({k for r in cm_raw for k in r if k.endswith("-status") or k.endswith("-status-time")})
    cm_cols = ["date"] + CM_METRICS + [f"{m}-status" for m in CM_METRICS] + ["fetch_utc"]
    cm_rows = {}
    for r in cm_raw:
        d = r["time"][:10]
        if d >= CUTOFF:
            continue
        row = cm_rows.setdefault(d, {"date": d, "fetch_utc": FETCH_UTC})
        for m in CM_METRICS:
            row[m] = r.get(m, "")
            row[f"{m}-status"] = r.get(f"{m}-status", "")
    cm_list = [cm_rows[d] for d in sorted(cm_rows)]
    write_csv(OUT / "cm_btc_flows_daily.csv", cm_cols, cm_list)

    # DefiLlama: total circulating stablecoin USD per day (sum over pegs).
    dl_raw = dl_fetch()
    dl_list = []
    for r in dl_raw:
        d = dt.datetime.fromtimestamp(int(r["date"]), dt.timezone.utc).strftime("%Y-%m-%d")
        if d >= CUTOFF:
            continue
        total = sum(float(v) for v in (r.get("totalCirculatingUSD") or {}).values())
        dl_list.append({"date": d, "total_circulating_usd": f"{total:.2f}", "fetch_utc": FETCH_UTC})
    dl_list.sort(key=lambda x: x["date"])
    write_csv(OUT / "defillama_stablecoin_supply_daily.csv",
              ["date", "total_circulating_usd", "fetch_utc"], dl_list)

    with (OUT / "fetch_log.json").open("w", encoding="utf-8") as f:
        json.dump({"fetch_utc": FETCH_UTC, "user_agent": UA, "cutoff_exclusive": CUTOFF,
                   "cm_status_keys_seen": status_keys, "requests": LOG}, f, indent=1)

    # Manifest: every file under OUT except the manifest itself.
    lines = []
    for p in sorted(x for x in OUT.rglob("*") if x.is_file() and x.name != "MANIFEST.sha256"):
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        lines.append(f"{h}  {p.relative_to(OUT).as_posix()}")
    (OUT / "MANIFEST.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"CM rows={len(cm_list)} {cm_list[0]['date']}..{cm_list[-1]['date']} "
          f"DL rows={len(dl_list)} {dl_list[0]['date']}..{dl_list[-1]['date']} "
          f"max_date_ok={max(cm_list[-1]['date'], dl_list[-1]['date']) < CUTOFF} files={len(lines)}")


if __name__ == "__main__":
    main()
