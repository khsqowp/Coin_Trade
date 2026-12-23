#!/usr/bin/env python3
"""V5 phase 1 collector: Deribit BTC option trade prints on a fixed weekly sample.

Rule (fixed here, before any analysis): every Friday 2019-01-04..2026-11-27 (cutoff 2026-12-01),
window 08:00-12:00 UTC. Expiries: weekly = 08:00 UTC of (Friday + 7 d); monthly = last-Friday
08:00 UTC expiry nearest to Friday + 30 d (searched +21..+60 d). Strikes: within +-10% of the
window's median index_price. Collects prints only; no return, P&L, IV-vs-RV or other outcome.
Resumable: weeks.jsonl records each finished Friday. Backs off on 429/403/418/5xx and aborts
after retries (rerun later resumes).
"""
import collections, csv, datetime as dt, gzip, hashlib, json, os, re, statistics, sys, time
import urllib.error, urllib.parse, urllib.request

BASE = "https://history.deribit.com/api/v2/public"
UA = "research-client/1.0"
OUT = "/home/noroot/CODE/Coin_Trade/trading_data/external/crypto/deribit_options"
UTC = dt.timezone.utc
FIRST_FRI = dt.date(2019, 1, 4)
LAST_FRI = dt.date(2026, 11, 27)
CUTOFF = dt.datetime(2026, 12, 1, tzinfo=UTC)
BAND = 0.10
PAUSE = 0.25
MONTHS = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
                                       "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}
NAME_RE = re.compile(r"^BTC-(\d{1,2})([A-Z]{3})(\d{2})-(\d+)-([CP])$")
COLS = ["sample_friday", "role", "trade_id", "trade_seq", "timestamp_ms", "instrument_name",
        "expiry_utc", "strike", "option_type", "price_btc", "amount", "direction", "iv_pct",
        "index_price", "mark_price", "tick_direction", "block_trade_id", "liquidation"]


def log(msg):
    line = f"{dt.datetime.now(UTC).isoformat(timespec='seconds')} {msg}"
    print(line, flush=True)
    with open(os.path.join(OUT, "collect_log.txt"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def get(method, **params):
    url = f"{BASE}/{method}?{urllib.parse.urlencode(params)}"
    for attempt in range(5):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = json.load(r)
            if body.get("error"):
                raise RuntimeError(f"API error on {method}: {body['error']}")
            time.sleep(PAUSE)
            return body["result"]
        except urllib.error.HTTPError as e:
            log(f"HTTP {e.code} on {method} (attempt {attempt + 1})")
            if e.code not in (429, 403, 418) and e.code < 500:
                raise
            time.sleep(min(600, 15 * 2 ** attempt))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            log(f"network error on {method} (attempt {attempt + 1}): {e!r}")
            time.sleep(min(600, 15 * 2 ** attempt))
    raise RuntimeError(f"giving up on {method} after backoff; rerun later (resumable)")


def ms(d):
    return int(d.timestamp() * 1000)


def parse(name):
    m = NAME_RE.match(name)
    if not m:
        return None
    day, mon, yy, strike, typ = m.groups()
    exp = dt.datetime(2000 + int(yy), MONTHS[mon], int(day), 8, tzinfo=UTC)
    return exp, float(strike), typ


def is_last_friday(d):
    return d.weekday() == 4 and (d + dt.timedelta(days=7)).month != d.month


def fetch_window(start, end):
    seen, s, e = {}, ms(start), ms(end)
    while True:
        res = get("get_last_trades_by_currency_and_time", currency="BTC", kind="option",
                  start_timestamp=s, end_timestamp=e, count=1000, sorting="asc")
        trades = res["trades"]
        for t in trades:
            seen.setdefault(t["trade_id"], t)
        if not res["has_more"] or not trades:
            break
        last = trades[-1]["timestamp"]
        if last <= s:
            log(f"warning: more than 1000 prints at one millisecond ({last}); stepping 1 ms")
            last = s + 1
        s = last
    return list(seen.values())


def do_week(fri, listed):
    ws = dt.datetime.combine(fri, dt.time(8), UTC)
    trades = [t for t in fetch_window(ws, ws + dt.timedelta(hours=4))
              if t["timestamp"] < ms(CUTOFF)]
    meta = {"friday": fri.isoformat(), "raw_prints": len(trades), "file": ""}
    if not trades:
        return meta
    idx = statistics.median(t["index_price"] for t in trades)
    weekly = ws + dt.timedelta(days=7)
    monthly = min((ws + dt.timedelta(days=k) for k in range(21, 61)
                   if is_last_friday((ws + dt.timedelta(days=k)).date())),
                  key=lambda x: abs((x - ws).days - 30))
    keep = []
    for t in trades:
        p = parse(t["instrument_name"])
        if not p:
            continue
        exp, strike, typ = p
        if exp not in (weekly, monthly) or abs(strike / idx - 1) > BAND:
            continue
        keep.append((t, "weekly" if exp == weekly else "monthly", exp, strike, typ))
    listed_in_band = {}
    for exp in (weekly, monthly):
        listed_in_band[exp] = sum(1 for k in listed.get(exp, []) if abs(k / idx - 1) <= BAND)
    meta.update(index_median=idx, weekly_expiry=weekly.isoformat(), monthly_expiry=monthly.isoformat(),
                listed_weekly_in_band=listed_in_band[weekly], listed_monthly_in_band=listed_in_band[monthly],
                kept_prints=len(keep),
                kept_weekly=sum(1 for k in keep if k[1] == "weekly"),
                kept_monthly=sum(1 for k in keep if k[1] == "monthly"))
    if keep:
        rel = os.path.join("trades", fri.strftime("%Y"), f"trades_{fri.isoformat()}.csv.gz")
        os.makedirs(os.path.dirname(os.path.join(OUT, rel)), exist_ok=True)
        with gzip.open(os.path.join(OUT, rel), "wt", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(COLS)
            for t, role, exp, strike, typ in keep:
                w.writerow([fri.isoformat(), role, t["trade_id"], t.get("trade_seq", ""), t["timestamp"],
                            t["instrument_name"], exp.isoformat(), strike, typ, t["price"], t["amount"],
                            t.get("direction", ""), t.get("iv", ""), t["index_price"], t.get("mark_price", ""),
                            t.get("tick_direction", ""), t.get("block_trade_id", ""), t.get("liquidation", "")])
        meta["file"] = rel
    return meta


def summarize(rows):
    years = collections.OrderedDict()
    for r in rows:
        y = years.setdefault(r["friday"][:4], collections.Counter())
        y["weeks"] += 1
        y["weeks_with_prints"] += r["raw_prints"] > 0
        y["weeks_with_kept"] += r.get("kept_prints", 0) > 0
        y["raw_prints"] += r["raw_prints"]
        y["kept_weekly"] += r.get("kept_weekly", 0)
        y["kept_monthly"] += r.get("kept_monthly", 0)
    with open(os.path.join(OUT, "coverage_by_year.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["year", "fridays", "fridays_with_prints", "fridays_with_kept", "raw_prints", "kept_weekly", "kept_monthly"])
        for y, c in years.items():
            w.writerow([y, c["weeks"], c["weeks_with_prints"], c["weeks_with_kept"], c["raw_prints"], c["kept_weekly"], c["kept_monthly"]])
    runs, start, prev = [], None, None
    for r in rows:
        if r["raw_prints"] == 0:
            d = dt.date.fromisoformat(r["friday"])
            if start is None:
                start = d
            prev = d
        elif start is not None:
            runs.append((start, prev))
            start = None
    if start is not None:
        runs.append((start, prev))
    with open(os.path.join(OUT, "coverage_gaps.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["gap_first_friday", "gap_last_friday", "empty_fridays"])
        for a, b in runs:
            w.writerow([a.isoformat(), b.isoformat(), (b - a).days // 7 + 1])
    return years, runs


def write_manifest():
    lines = []
    for root, _, files in os.walk(OUT):
        for fn in sorted(files):
            if fn == "MANIFEST.sha256":
                continue
            p = os.path.join(root, fn)
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            lines.append(f"{h.hexdigest()}  {os.path.relpath(p, OUT)}")
    with open(os.path.join(OUT, "MANIFEST.sha256"), "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(lines, key=lambda s: s.split("  ")[1])) + "\n")
    return len(lines)


def main():
    os.makedirs(OUT, exist_ok=True)
    raw = os.path.join(OUT, "raw", "instruments_btc_option_expired.json.gz")
    if not os.path.exists(raw):
        instr = get("get_instruments", currency="BTC", kind="option", expired="true")
        os.makedirs(os.path.dirname(raw), exist_ok=True)
        with gzip.open(raw, "wt", encoding="utf-8") as f:
            json.dump(instr, f)
    else:
        with gzip.open(raw, "rt", encoding="utf-8") as f:
            instr = json.load(f)
    listed = collections.defaultdict(list)
    for i in instr:
        p = parse(i["instrument_name"])
        if p:
            listed[p[0]].append(p[1])
    log(f"instruments listed (expired=true): {len(instr)}")

    wk = os.path.join(OUT, "weeks.jsonl")
    done = {}
    if os.path.exists(wk):
        with open(wk, encoding="utf-8") as f:
            done = {r["friday"]: r for r in map(json.loads, f)}
    fri, n = FIRST_FRI, 0
    with open(wk, "a", encoding="utf-8") as f:
        while fri <= LAST_FRI:
            if fri.isoformat() not in done:
                meta = do_week(fri, listed)
                meta["status"] = "ok"
                f.write(json.dumps(meta) + "\n")
                f.flush()
                done[meta["friday"]] = meta
                n += 1
                if n % 25 == 0:
                    log(f"progress: {fri.isoformat()} done={len(done)}")
            fri += dt.timedelta(days=7)
    rows = sorted(done.values(), key=lambda r: r["friday"])
    years, runs = summarize(rows)
    for y, c in years.items():
        log(f"{y}: fridays={c['weeks']} with_prints={c['weeks_with_prints']} kept_weekly={c['kept_weekly']} kept_monthly={c['kept_monthly']}")
    log(f"gap runs (no prints): {len(runs)}")
    log(f"manifest files: {write_manifest()}")


if __name__ == "__main__":
    sys.exit(main())
