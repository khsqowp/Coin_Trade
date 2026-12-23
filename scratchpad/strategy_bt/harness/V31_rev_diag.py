import json, math, os, statistics
from datetime import date
from pathlib import Path

CUTOFF = "20181026"
TD = Path(os.environ["TRADING_DATA_DIR"])
D = TD / "external/french/raw_zip_v24_20261224"
OUT = TD / "cache/v31_diag_20261224"
PRIOR = D / "extracted_10_Portfolios_Prior_1_0_Daily_CSV/10_Portfolios_Prior_1_0_Daily.csv"
FACT = D / "extracted_F-F_Research_Data_Factors_daily_CSV/F-F_Research_Data_Factors_daily.csv"
V24 = TD / "cache/v24_20261224/summary.json"
MISS = -99.0


def read_block(path, header_start):
    # stops at the first row after the cutoff; later rows are never read
    header, rows = None, {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if header is None:
                if line.strip().startswith(header_start):
                    header = [h.strip() for h in line.strip().split(",")]
                continue
            head = line[:8]
            if len(head) == 8 and head.isdigit() and head > CUTOFF:
                break
            s = line.strip()
            parts = [p.strip() for p in s.split(",")]
            if len(parts[0]) != 8 or not parts[0].isdigit():
                if rows:
                    break
                continue
            rows[parts[0]] = dict(zip(header[1:], parts[1:]))
    return header, rows


def dday(s):
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def cagr(rets, d0, d1):
    eq = 1.0
    for r in rets:
        eq *= 1 + r
    return eq ** (365.25 / (dday(d1) - dday(d0)).days) - 1


def corr(a, b):
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return num / den


def sgn(x):
    return (x > 0) - (x < 0)


ph, prior = read_block(PRIOR, ",Lo PRIOR")
fh, fac = read_block(FACT, ",Mkt-RF")
assert ph and fh and prior and fac, "header or rows not found"
assert max(prior) <= CUTOFF and max(fac) <= CUTOFF, "cutoff violated"
cols = [c for c in ph[1:] if c]
common = sorted(set(prior) & set(fac))
dates, lo_all, dec_all, mkt, dropped = [], [], [], [], 0
for d in common:
    p, f = prior[d], fac[d]
    try:
        dec = {c: float(p[c]) for c in cols}
        rm = float(f["Mkt-RF"]) + float(f["RF"])
    except (KeyError, ValueError):
        dropped += 1
        continue
    if rm <= MISS or any(v <= MISS for v in dec.values()):
        dropped += 1
        continue
    dates.append(d)
    dec_all.append({c: v / 100 for c, v in dec.items()})
    mkt.append(rm / 100)
lo = [x["Lo PRIOR"] for x in dec_all]
hi = [x["Hi PRIOR"] for x in dec_all]
n = len(lo)
d0, d1 = dates[0], dates[-1]
assert d1 <= CUTOFF and dates == sorted(dates)
print(f"loader: n={n} span={d0}..{d1} dropped_sentinel_or_unmatched={dropped} "
      f"only_in_prior={len(set(prior)-set(fac))} only_in_factors={len(set(fac)-set(prior))}")

v24 = json.loads(V24.read_text(encoding="utf-8"))
mkt_cagr = cagr(mkt, d0, d1)
print(f"C0 reproduce: LO_net cagr={cagr([x - 0.0001 for x in lo], d0, d1)*100:.2f}  "
      f"V24 file={v24['stats']['LO_net']['full']['cagr']*100:.2f}  market={mkt_cagr*100:.2f}")

S = [a - b for a, b in zip(lo, hi)]
same_day = [abs(s) / 2 for s in S]
lag_rev = [-sgn(S[i - 1]) * S[i] / 2 for i in range(1, n)]
lag_mom = [sgn(S[i - 1]) * S[i] / 2 for i in range(1, n)]
c_same = cagr(same_day, d0, d1)
c_rev = cagr(lag_rev, dates[1], d1)
c_mom = cagr(lag_mom, dates[1], d1)
print(f"C1 timing on Lo-Hi spread: same-day sign (look-ahead bound)={c_same*100:.1f}  "
      f"lag-1 reversal={c_rev*100:.2f}  lag-1 momentum={c_mom*100:.2f}")

ident = [c for c in cols if c != "Lo PRIOR" and all(abs(x[c] - x["Lo PRIOR"]) < 1e-12 for x in dec_all)]
lag_corr = {k: corr(lo[max(0, -k):n - max(0, k)], mkt[max(0, k):n - max(0, -k)]) for k in (-1, 0, 1)}
best_lag = max(lag_corr, key=lambda k: lag_corr[k])
print(f"C2 mix-up: identical_to_Lo={ident or 'none'}  corr(Lo,Mkt) lag-1/0/+1="
      f"{lag_corr[-1]:.3f}/{lag_corr[0]:.3f}/{lag_corr[1]:.3f} best_lag={best_lag}  "
      f"median|Lo| pct={statistics.median(abs(x) for x in lo)*100:.3f}")

ac1 = corr(lo[:-1], lo[1:])
nxt_up = [lo[i + 1] for i in range(n - 1) if lo[i] > 0.10]
nxt_dn = [lo[i + 1] for i in range(n - 1) if lo[i] < -0.10]
sums = [sum(lo[i:i + 5]) for i in range(0, n - 4, 5)]
vr5 = statistics.pvariance(sums) / (5 * statistics.pvariance(lo))
print(f"C3 bounce: ac1(Lo)={ac1:.3f}  next-day mean after Lo>+10%={statistics.fmean(nxt_up)*100:.3f}% "
      f"(n={len(nxt_up)})  after Lo<-10%={statistics.fmean(nxt_dn)*100:.3f}% (n={len(nxt_dn)})  VR5={vr5:.3f}")

logs = [math.log1p(x) for x in lo]
tot = sum(logs)
top10 = sum(sorted(logs)[-10:]) / tot
k1 = max(1, n // 100)
top1pct_abs = sorted(range(n), key=lambda i: -abs(lo[i]))[:k1]
share_abs = sum(logs[i] for i in top1pct_abs) / tot
trim = [0.0 if abs(x) > 0.20 else x for x in lo]
removed = sum(1 for x in lo if abs(x) > 0.20)
c_full = cagr(lo, d0, d1)
c_trim = cagr(trim, d0, d1)
rm_frac = 1 - (c_trim - mkt_cagr) / (c_full - mkt_cagr)
top_days = sorted(range(n), key=lambda i: -lo[i])[:3]
print(f"C4 outliers: top10 days share of log-sum={top10*100:.1f}%  top1%|r| days share={share_abs*100:.1f}%  "
      f"days|r|>20%={removed} (set to 0) cagr_trim={c_trim*100:.2f}  share of excess removed={rm_frac*100:.1f}%  "
      f"top days={[(dates[i], round(lo[i]*100, 1)) for i in top_days]}")

dec_cagr = {c: cagr([x[c] for x in dec_all], d0, d1) for c in cols}
print("C5 deciles long-only cagr: " + " ".join(f"{c.split()[0]}={v*100:.1f}" for c, v in dec_cagr.items())
      + f"  market={mkt_cagr*100:.1f}")

months, mlo, mmk = [], [], []
for i, d in enumerate(dates):
    key = d[:6]
    if not months or months[-1] != key:
        months.append(key)
        mlo.append(1.0)
        mmk.append(1.0)
    mlo[-1] *= 1 + lo[i]
    mmk[-1] *= 1 + mkt[i]
mlo = [x - 1 for x in mlo]
mmk = [x - 1 for x in mmk]
nm = len(months)


def mcagr(rs, c=0.0, t=0.0):
    eq = 1.0
    for r in rs:
        eq *= 1 + r - c * t
    return eq ** (12 / nm) - 1


m_mkt = mcagr(mmk)
grid = {(c, t): mcagr(mlo, c, t) for c in (0.001, 0.002) for t in (0.5, 1.0, 2.0)}
lo_c, hi_c = 0.0, 0.2
for _ in range(60):
    mid = (lo_c + hi_c) / 2
    if mcagr(mlo, mid, 1.0) >= m_mkt:
        lo_c = mid
    else:
        hi_c = mid
print(f"C6 monthly ({nm} months): lo buy-hold={mcagr(mlo)*100:.2f} market={m_mkt*100:.2f}  "
      + " ".join(f"c{int(c*1e4)}bp_t{t}={v*100:.2f}" for (c, t), v in grid.items())
      + f"  breakeven one-way cost at t=1.0: {lo_c*1e4:.0f}bp")
print("C7 value vs equal weighting: NOT TESTABLE (no EW or size file in raw zip)")

flags = {
    "C2_mixup": bool(ident) or best_lag != 0,
    "C3_bounce": ac1 < -0.10,
    "C4_outlier": rm_frac > 0.5,
    "C6_cost": grid[(0.002, 2.0)] < m_mkt,
}
verdict = "REJECT" if any(flags.values()) else "VALIDATION_REQUIRED"
print(f"flags={flags}  verdict={verdict}")

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "summary.json").write_text(json.dumps({
    "span": [d0, d1], "n": n, "cutoff": CUTOFF, "flags": flags, "verdict": verdict,
    "lo_cagr": c_full, "market_cagr": mkt_cagr, "same_day_cagr": c_same, "lag_rev_cagr": c_rev,
    "ac1": ac1, "vr5": vr5, "cagr_trim20": c_trim, "monthly_grid": {f"{c}_{t}": v for (c, t), v in grid.items()},
    "breakeven_oneway_cost": lo_c, "dec_cagr": dec_cagr}, indent=2), encoding="utf-8")
print("wrote", OUT / "summary.json")
