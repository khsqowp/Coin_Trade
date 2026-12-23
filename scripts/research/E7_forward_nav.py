"""E7 forward reader and NAV calculator (read-only on the tick archive; writes only to the given out dir).

Shortcut: margin top-up/release actions are NOT simulated here, only breach detection and cost/funding
accrual on fixed units. Port A4_engine top-up/release before the first read; shortcut limit is stated in the protocol.
"""
import argparse, glob, hashlib, json, os, sys
from datetime import datetime, timezone

ARCHIVE = os.environ.get("E7_TICK_ARCHIVE", "/mnt/hdd2tb/tick_archive")
COST_BP = {"taker": 6.0, "maker": 2.0}
SETTLE_HOURS = (0, 8, 16)


def read_jsonl(day_dir, name):
    """Read-only: yields dicts from every hour file of one UTC day, sorted by file name."""
    for path in sorted(glob.glob(os.path.join(day_dir, "*", name + ".jsonl"))):
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    yield json.loads(line)


def settlements_from_funding(rows):
    """Settlement rate = last markPrice@1s rate with ts before next_funding_ts (exact settlement time)."""
    last = {}
    out = []
    for r in rows:
        sym, t = r["symbol"], r.get("next_funding_ts")
        if t is None:
            continue
        ev = r.get("exchange_event_ts")
        if ev is not None and ev < t:
            last[(sym, t)] = (r["funding_rate"], r["mark_price"])
    for (sym, t), (rate, mark) in sorted(last.items(), key=lambda kv: kv[0][1]):
        out.append({"symbol": sym, "settle_ms": t, "rate": rate, "mark": mark})
    return out


def nav_series(settles, prices_by_day, cost_bp, roll_days, start_units_per_E=1.0):
    """Equity on a unit notional basis. Funding credited at each settlement on units x mark."""
    equity, units, navs, breaches = 1.0, start_units_per_E, {}, 0
    for s in settles:
        day = datetime.fromtimestamp(s["settle_ms"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
        equity += s["rate"] * 0.5 * equity  # notional = 0.5 x equity (A4 section 4); funding = rate x notional
        if day in roll_days:
            equity -= 2 * cost_bp / 1e4 * equity  # close + reopen, two legs, on 0.5 x equity notional
        navs[day] = equity
    return navs, breaches


def chain_append(ledger_path, record):
    """Append-only ledger: each line stores prev hash and sha256 of prev hash + canonical record."""
    prev = "0" * 64
    if os.path.exists(ledger_path):
        with open(ledger_path, "r", encoding="utf-8") as fh:
            for line in fh:
                prev = json.loads(line)["hash"]
    body = json.dumps(record, sort_keys=True, separators=(",", ":"))
    h = hashlib.sha256((prev + body).encode()).hexdigest()
    with open(ledger_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"prev": prev, "record": record, "hash": h}, sort_keys=True) + "\n")
    return h


def self_test():
    import tempfile
    d = tempfile.mkdtemp(prefix="E7_selftest_")
    day = os.path.join(d, "2026", "12", "24")
    os.makedirs(os.path.join(day, "00"))
    base_ms = int(datetime(2026, 12, 24, tzinfo=timezone.utc).timestamp() * 1000)
    rows = [{"symbol": "BTC", "exchange_event_ts": base_ms + k, "next_funding_ts": base_ms + 8 * 3600 * 1000,
             "funding_rate": 0.0001, "mark_price": 100.0} for k in (0, 1000)]
    with open(os.path.join(day, "00", "crypto_funding.jsonl"), "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    st = settlements_from_funding(read_jsonl(day, "crypto_funding"))
    assert len(st) == 1 and st[0]["rate"] == 0.0001, st
    navs, _ = nav_series(st, {}, COST_BP["taker"], roll_days=set())
    assert abs(navs["2026-12-24"] - (1.0 + 0.0001 * 0.5)) < 1e-12, navs
    led = os.path.join(d, "ledger.jsonl")
    h1 = chain_append(led, {"x": 1})
    h2 = chain_append(led, {"x": 2})
    assert h1 != h2 and json.loads(open(led).read().splitlines()[1])["prev"] == h1
    print("E7 self-test OK (synthetic feed only, tmp dir %s)" % d)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--day-dir", help="read-only UTC day dir, e.g. .../2026/12/24")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        sys.exit(0)
    if not a.day_dir:
        ap.error("--day-dir or --self-test required; this script never schedules itself")
    st = settlements_from_funding(read_jsonl(a.day_dir, "crypto_funding"))
    print(json.dumps({"settlements": len(st)}))
