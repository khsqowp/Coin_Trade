import csv, json, math, os, statistics
from datetime import date
from pathlib import Path

CUTOFF = "20181026"
TD = Path(os.environ["TRADING_DATA_DIR"])
D = TD / "external/french/raw_zip_v24_20261224"
OUT = TD / "cache/v24_20261224"
PRIOR = D / "extracted_10_Portfolios_Prior_1_0_Daily_CSV/10_Portfolios_Prior_1_0_Daily.csv"
FACT = D / "extracted_F-F_Research_Data_Factors_daily_CSV/F-F_Research_Data_Factors_daily.csv"
MISS_LIMIT = -99.0


def read_block(path, header_start):
    header, rows = None, {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if header is None:
                if s.startswith(header_start):
                    header = [h.strip() for h in s.split(",")]
                continue
            parts = [p.strip() for p in s.split(",")]
            if len(parts[0]) != 8 or not parts[0].isdigit():
                if rows:
                    break
                continue
            if parts[0] > CUTOFF:  # closed holdout: never parsed or kept
                continue
            rows[parts[0]] = dict(zip(header[1:], parts[1:]))
    return header, rows


def to_day(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def stats(rets, dates):
    eq, peak, mdd = 1.0, 1.0, 0.0
    for r in rets:
        eq *= 1 + r
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    years = (to_day(dates[-1]) - to_day(dates[0])).days / 365.25
    return {"cagr": eq ** (1 / years) - 1, "mdd": mdd,
            "vol": statistics.pstdev(rets) * math.sqrt(252), "years": years}


ph, prior = read_block(PRIOR, ",Lo PRIOR")
fh, fac = read_block(FACT, ",Mkt-RF")
assert ph and fh, "header not found"
series, dropped = [], 0
for d in sorted(set(prior) & set(fac)):
    p, f = prior[d], fac[d]
    raw = [p.get("Lo PRIOR"), p.get("Hi PRIOR"), f.get("Mkt-RF"), f.get("RF")]
    if any(v is None or float(v) <= MISS_LIMIT for v in raw):
        dropped += 1
        continue
    lo, hi = float(raw[0]) / 100, float(raw[1]) / 100
    rm = (float(raw[2]) + float(raw[3])) / 100
    series.append((d, lo, hi, rm))
assert series and series[-1][0] <= CUTOFF, "holdout assert failed"
dates = [s[0] for s in series]
print(f"loader ok: days={len(series)} dropped_missing={dropped} span={dates[0]}..{dates[-1]} (cutoff {CUTOFF}, max<=cutoff asserted)")

COST = 0.0010 * 0.10
SENS = 0.0020 * 0.20
variants = {
    "LO_net": lambda lo, hi, rm, c: lo - c,
    "LS_net": lambda lo, hi, rm, c: 0.5 * lo - 0.5 * hi - c,
    "MKT_bh": lambda lo, hi, rm, c: rm,
}
out, rets_by = {}, {}
for name, fn in variants.items():
    rets_by[name] = [fn(lo, hi, rm, COST) for _, lo, hi, rm in series]
rets_by["LO_sens"] = [lo - SENS for _, lo, hi, rm in series]
rets_by["LS_sens"] = [0.5 * lo - 0.5 * hi - SENS for _, lo, hi, rm in series]

n = len(series)
cuts = [0, n // 3, 2 * n // 3, n]
for name, r in rets_by.items():
    out[name] = {"full": stats(r, dates), "periods": []}
    for i in range(3):
        a, b = cuts[i], cuts[i + 1]
        out[name]["periods"].append({"span": f"{dates[a]}..{dates[b-1]}", **stats(r[a:b], dates[a:b])})

mkt = out["MKT_bh"]
lo = out["LO_net"]
gate_a = lo["full"]["cagr"] > mkt["full"]["cagr"]
per_pass = sum(lo["periods"][i]["cagr"] > mkt["periods"][i]["cagr"] for i in range(3))
verdict = "PASS_VALIDATION_REQUIRED" if (gate_a and per_pass >= 2) else "REJECT"

print(f"{'variant':10s} {'CAGR':>8s} {'MDD':>8s} {'vol':>7s}  per-period CAGR (p1,p2,p3)")
for name in ["LO_net", "LS_net", "MKT_bh", "LO_sens", "LS_sens"]:
    s = out[name]
    pc = ", ".join(f"{p['cagr']*100:.2f}" for p in s["periods"])
    print(f"{name:10s} {s['full']['cagr']*100:8.2f} {s['full']['mdd']*100:8.1f} {s['full']['vol']*100:7.2f}  {pc}")
print(f"gate_a(full net LO > mkt)={gate_a}  periods_beating_mkt={per_pass}/3  verdict={verdict}")

OUT.mkdir(parents=True, exist_ok=True)
with open(OUT / "daily_returns.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["date"] + list(rets_by))
    for i, d in enumerate(dates):
        w.writerow([d] + [f"{rets_by[k][i]:.8f}" for k in rets_by])
(OUT / "summary.json").write_text(json.dumps({"span": [dates[0], dates[-1]], "cutoff": CUTOFF,
                                              "cost_oneway": 0.0010, "turnover": 0.10,
                                              "verdict": verdict, "gate_a": gate_a,
                                              "periods_beating_mkt": per_pass, "stats": out},
                                             indent=2), encoding="utf-8")
print("wrote", OUT / "summary.json")
