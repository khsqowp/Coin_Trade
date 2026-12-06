"""Leaderboard for hx_coin JSON.

FLAG = base OK, net>0, MDD<=0.35, PF>=1.4, trades>=30, 2x-cost net>0, delay net>0,
       2022_btc_relative>=0 (and 2018_relative>=0 if spot), flatness_pass.
LOW_CORR = |corr_i37| < 0.5 and |corr_i06| < 0.5.
"""
from __future__ import annotations

import json
import sys


def _fmt(v, fmt=".2f"):
    return "  n/a" if v is None else format(v, fmt)


def is_flag(c: dict) -> bool:
    b, x, y = c["base"], c["cost_2x"], c["delay_1bar"]
    if b["status"] != "OK" or x["status"] != "OK" or y["status"] != "OK":
        return False
    if b["net_return"] is None or b["net_return"] <= 0:
        return False
    if b["mdd"] is None or b["mdd"] > 0.35:
        return False
    if b["pf"] is None or b["pf"] < 1.40:
        return False
    if (b["trades"] or 0) < 30:
        return False
    if x["net_return"] is None or x["net_return"] <= 0:
        return False
    if y["net_return"] is None or y["net_return"] <= 0:
        return False
    if b["2022_btc_relative"] is None or b["2022_btc_relative"] < 0:
        return False
    if c.get("universe") == "spot":
        if b["2018_relative"] is None or b["2018_relative"] < 0:
            return False
    if not c.get("flatness_pass"):
        return False
    return True


def is_low_corr(c: dict) -> bool:
    c37, c06 = c.get("corr_i37"), c.get("corr_i06")
    return (c37 is not None and abs(c37) < 0.5) and (c06 is not None and abs(c06) < 0.5)


def main():
    d = json.load(open(sys.argv[1]))
    rows = []
    for fam, f in d["families"].items():
        for c in f["cells"]:
            b, x, y = c["base"], c["cost_2x"], c["delay_1bar"]
            fl = is_flag(c)
            lc = is_low_corr(c)
            rows.append((fam, c, fl, lc))
    n_flag = sum(r[2] for r in rows)
    n_fl_lc = sum(r[2] and r[3] for r in rows)
    print(f"cells={len(rows)} flagged={n_flag} flagged_low_corr={n_fl_lc} denom={d.get('cells_counted_in_denominator')}")
    for fam, f in d["families"].items():
        rs = [r for r in rows if r[0] == fam]
        nets = sorted(r[1]["base"]["net_return"] for r in rs if r[1]["base"]["net_return"] is not None)
        mdds = sorted(r[1]["base"]["mdd"] for r in rs if r[1]["base"]["mdd"] is not None)
        pfs = sorted(r[1]["base"]["pf"] for r in rs if r[1]["base"]["pf"] is not None)
        shs = sorted(r[1]["base"]["sharpe"] for r in rs if r[1]["base"].get("sharpe") is not None)
        c37s = sorted(r[1]["corr_i37"] for r in rs if r[1]["corr_i37"] is not None)
        c06s = sorted(r[1]["corr_i06"] for r in rs if r[1]["corr_i06"] is not None)
        med = lambda xs: xs[len(xs) // 2] if xs else None
        fl_cnt = sum(r[2] for r in rs)
        lc_cnt = sum(r[2] and r[3] for r in rs)
        print(
            f"{fam} [{f['universe']}]: n={len(rs)} flag={fl_cnt} flagLC={lc_cnt} "
            f"medNet={_fmt(med(nets))} medMDD={_fmt(med(mdds))} medPF={_fmt(med(pfs))} "
            f"medSh={_fmt(med(shs))} c37={_fmt(med(c37s))} c06={_fmt(med(c06s))}"
        )
        top = sorted(
            rs,
            key=lambda r: (
                r[2],
                (r[1]["base"]["net_return"] or -999) / max(r[1]["base"]["mdd"] or 1.0, 0.05),
            ),
            reverse=True,
        )[:3]
        for _, c, fl, lc in top:
            b, x, y = c["base"], c["cost_2x"], c["delay_1bar"]
            tag = "FLAG+LC" if (fl and lc) else ("FLAG" if fl else ("LC" if lc else ""))
            b18 = f" b18={b['2018_relative']:+.2f}" if b.get("2018_relative") is not None else ""
            print(
                f"   {c['id']} ({c['axis_a']},{c['axis_b']}) "
                f"net={_fmt(b['net_return'])} mdd={_fmt(b['mdd'])} pf={_fmt(b['pf'])} "
                f"tr={b['trades']} sh={_fmt(b.get('sharpe'))} "
                f"2x={_fmt(x['net_return'])} dly={_fmt(y['net_return'])} "
                f"b22={_fmt(b['2022_btc_relative'], '+.2f')}{b18} "
                f"flt={_fmt(c['flatness'])} edge={'E' if c['edge'] else 'I'} "
                f"c37={_fmt(c['corr_i37'])} c06={_fmt(c['corr_i06'])} {tag}"
            )


if __name__ == "__main__":
    main()
