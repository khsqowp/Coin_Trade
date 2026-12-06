"""Leaderboard for hx_us JSON. flag = beats SPY net, MDD <= 0.8*SPY MDD, 2x-cost & delay positive, bear years >= 0."""
import json, sys
d = json.load(open(sys.argv[1])); rows = []
for fam, f in d["families"].items():
    for c in f["cells"]:
        b, x, y = c["paths"]["base"], c["paths"]["cost_2x"], c["paths"]["delay_1bar"]
        br = b["bear_relative"]; sp = b["spy"]
        flag = (b["net_return"] > sp["net_return"] and b["max_drawdown"] <= 0.8 * sp["max_drawdown"] and x["net_return"] > 0 and y["net_return"] > 0 and all(v is not None and v >= 0 for v in br.values()))
        rows.append((fam, c["id"], b["net_return"], b["max_drawdown"], x["net_return"], br.get("2008"), br.get("2018"), b["annualized_turnover"], sp["net_return"], flag))
print(f"cells {len(rows)} flagged {sum(r[-1] for r in rows)}")
for fam in dict.fromkeys(r[0] for r in rows):
    rs = [r for r in rows if r[0] == fam]
    top = sorted(rs, key=lambda r: r[2] / max(r[3], .05), reverse=True)[:3]
    print(f"{fam}: n={len(rs)} flagged={sum(r[-1] for r in rs)} medNet={sorted(r[2] for r in rs)[len(rs)//2]:.2f} medMDD={sorted(r[3] for r in rs)[len(rs)//2]:.2f}")
    for r in top: print(f"   {r[1]} net={r[2]:.2f} mdd={r[3]:.2f} net2x={r[4]:.2f} b08={r[5]:+.2f} b18={r[6]:+.3f} turn={r[7]:.1f} spy={r[8]:.2f} {"FLAG" if r[-1] else ""}")
