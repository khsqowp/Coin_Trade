"""D4 descriptive root-cause pass over registry non-pass rows (post-hoc, no new trials).

Hand-coded: the 138 rows D3 left unclassified (evidence = recorded headline/note numbers).
Carried: the 165 rows D3 already classified (class mapped from D3, not re-read).
Writes docs/research/D4_rows.csv.
"""
import csv, json, re, sys
sys.path.insert(0, "scripts/research")
import D3_root_cause as D3

S = "stock"; C = "coin"
# id: (family, class, evidence)  -- stock first
HAND = {
 37: ("F2","D","KR 5/5 failed zero-close integrity gate; US best later CAGR 11.10 vs SPY 14.84"),
 38: ("F6","B","later CAGR 7.06 vs SPY 14.84 (-7.8pt); IS SPY won 9.49 vs 5.22"),
 40: ("F6","B","CAGR and Sharpe below SPY all windows; MDD -61.67 vs -55.42"),
 42: ("F2","X-neg","all windows negative (-0.88/-1.57/-2.14%) while SPY positive"),
 43: ("F5","B","below SPY in all windows; MDD -72%"),
 47: ("F6","L","universe mixes ETFs (US selections 95.6% ETF); US CAGR 3.00 vs B&H 16.60"),
 48: ("F9","B","MDD 24.19 vs 34.17 but CAGR 14.36 vs 22.42 (return paid for DD)"),
 49: ("F9","B","CAGR 18.30 vs 22.42 base; MDD 30.94 vs 34.17; 3 bar items missed"),
 50: ("F2","DD","KR CAGR +1.9pt vs B&H but MDD 55.4 vs 38.1; US CAGR 9.52 vs SPY 13.90"),
 53: ("F3","B","KR CAGR 6.82, US 9.07, both below B&H; RSI2 variant 54.55% CI spans 0"),
 57: ("F5","P","KR mean +0.79% per event, CI spans 0; no portfolio CAGR/MDD computed"),
 70: ("F5","B","0/4 candidate-market pairs beat B&H in base or stress"),
 72: ("F2","B","0/3 beat B&H CAGR 50.71% / Sharpe 1.54 (survivor cohort)"),
 86: ("F2","M","top-CAGR combos MDD 22-40%; post-selection and survivorship bias"),
 89: ("F4","X-neg","median CAGR -10.5% US / -9.6% KR; OOS median -9.6% / -8.2%"),
 112: ("F1","D","delisting price gap 71.86%; top table 57 trades PF 1.49"),
 114: ("F3","X-neg","best EV -14.56bp; 0/4 cells positive"),
 115: ("F3","C","14/16 cells positive but PF>=1.3 met 0/16 (thin edge vs cost)"),
 116: ("F3","X-neg","8/16 cells positive; PF>=1.3 met 0/16"),
 122: ("F1","D","delisting price gap 71.86%; top table 22-23 trades"),
 134: ("F9","D","CFTC product id and public timing unverified; synthetic failed"),
 135: ("F9","D","VIX contract expiry and settlement time unverified; synthetic failed"),
 170: ("F2","M","0 pass after batch correction"),
 171: ("F7","M","18/24 configs positive but Sharpe <= 0.53 and cluster p >= 0.0017"),
 172: ("F7","X-neg","negative and bankrupt"),
 173: ("F7","X-neg","negative and bankrupt"),
 174: ("F5","M","0 pass after batch correction"),
 175: ("F5","M","0 pass after batch correction"),
 176: ("F7","M","PF 3.18, p 0.002 on 101 trades; failed bar not stated in row"),
 177: ("F5","X-neg","negative and bankrupt"),
 178: ("F6","M","mechanical screen selected only L04/L05; 0 report candidates"),
 179: ("F5","M","same batch screen; 0 report candidates"),
 180: ("F6","B","all negative vs hold baseline"),
 182: ("F6","B","all negative vs hold baseline (1 mechanical pick)"),
 183: ("F3","M","batch screen: 0 report candidates"),
 184: ("F3","M","batch screen: 0 report candidates"),
 185: ("F6","M","batch screen: 0 report candidates"),
 186: ("F5","M","batch screen: 0 report candidates"),
 187: ("F3","M","batch screen: 0 report candidates"),
 188: ("F2","M","batch screen: 0 report candidates"),
 189: ("F5","M","batch screen: 0 report candidates"),
 199: ("F2","D","KR panel not corp-action adjusted; results untrusted (negative family)"),
 200: ("F2","D","KR panel not corp-action adjusted; results untrusted (negative family)"),
 201: ("F3","D","positive 140/144 but KR panel not corp-action adjusted; untrusted"),
 202: ("F5","D","KR panel not corp-action adjusted; results untrusted"),
 203: ("F2","D","KR panel not corp-action adjusted; results untrusted"),
 204: ("F2","D","KR panel not corp-action adjusted; results untrusted"),
 205: ("F2","D","positive 24/24 but KR panel not corp-action adjusted; untrusted"),
 206: ("F6","D","positive 32/32 but KR panel not corp-action adjusted; untrusted"),
 207: ("F6","D","positive 47/48 but KR panel not corp-action adjusted; untrusted"),
 210: ("F3","L","TRAIN selection 0/36; survivor-centric 194-name universe"),
 216: ("F5","L","TRAIN selection 0/24; survivor-centric universe"),
 217: ("F2","L","TRAIN selection 0/72; survivor-centric universe"),
 231: ("F6","X-proc","rejected at pre-review (cumulative attempts, correlation); not evaluated"),
 232: ("F7","X-proc","rejected at pre-review; not evaluated"),
 2: ("F10","X-neg","hit 48.4-50.8% below always-up baseline 52-56%"),
 3: ("F10","X-neg","1m AUC 0.536; 5/30/60m at or below always-down"),
 7: ("F1","X-bar","0 Stage C cells pass; best hit 23%"),
 8: ("F3","X-bar","0/48 pass; best hit 32.4%"),
 10: ("F1","X-bar","0 pass; top-net cells hit 20-32%"),
 13: ("F5","X-bar","0/48 pass; best hit 24.25%; top-net cells MDD 99%"),
 15: ("F3","X-bar","0/48 pass; best hit 20.65%"),
 16: ("F3","X-bar","0/92 cells pass; best hit 31.6%"),
 17: ("F3","X-bar","0/48 pass; best hit 33.2%"),
 18: ("F3","X-neg","0/96 pass; stop-first 63-75% (direction wrong)"),
 21: ("F1","X-neg","track A hit 17.8%; track B 27-33% vs ~33% 2R breakeven"),
 23: ("F5","X-neg","avg net -0.10% at 15m boundary; target hit 47-49%"),
 27: ("F3","X-bar","best cell net-positive share 45.7% (no EV recorded)"),
 28: ("F2","P","best net-positive 50.6% but coverage 4.5% < 10% gate (n=164)"),
 30: ("F3","X-neg","all avg net PnL negative; net-positive share 40-42%"),
 31: ("F2","X-neg","all avg net PnL negative; net-positive share 31-38%"),
 51: ("F3","P","best net-positive 52.45% (XRP 2h); mean CI spans 0"),
 52: ("F3","P","best net-positive 55.48% (BNB 4h); CI spans 0; 1m avg -0.10/-0.30%"),
 54: ("F3","P","best SOL 6h n=230 net-positive 54.35%; mean CI spans 0"),
 58: ("F3","X-neg","7-day block mean CI below 0; target hit 13.9-22.9%"),
 62: ("F2","B","target hit 47.67% vs always-long 48.95%; both avg net -0.14%"),
 66: ("F10","X-proc","excluded: abandoned by user decision; not a hypothesis test"),
 67: ("F8","X-neg","cycle win rate 0.8%; removed from live"),
 121: ("F1","X-bar","963 trades, net EV +6.15bp, PF 1.023 (thin)"),
 126: ("F1","X-bar","displacement long net EV +48.08bp, PF 1.174; M2 42.68%"),
 127: ("F8","X-bar","non-overlap M2 30.30% (110/363)"),
 128: ("F1","X-neg","net EV -20.88bp; PF 0.826"),
 129: ("F1","X-neg","net EV -15.66bp; PF 0.870"),
 130: ("F1","X-neg","net EV -17.71bp; PF 0.854"),
 131: ("F1","M","0/72 cells meet M2+PF+EV+Sharpe"),
 133: ("F1","C","net EV -10.46bp (gross about +1.5bp at 12bp cost)"),
 136: ("F1","X-neg","net EV -32.68bp; PF 0.805"),
 137: ("F1","O","0 completed matches in 56,447 events (diagnostic failure)"),
 138: ("F1","L","R19 aggregation error; R20 recovered 206 BOS, 0 pass caliper"),
 139: ("F1","P","net EV +50.55bp, PF 1.548, but N=196 < 200 and M2 63.27% < 80%"),
 140: ("F1","X-bar","M2 62.75%, PF 1.069, 153 trades"),
 141: ("F1","X-bar","net EV +13.18bp, PF 1.110; M2 44.56%"),
 142: ("F1","X-neg","net EV -26.60bp; PF 0.648"),
 143: ("F1","P","net EV +81.26bp but N=106 < 200; M2 62.26%"),
 145: ("F1","X-neg","net EV -23.67bp"),
 146: ("F1","X-neg","net EV -19.79bp"),
 147: ("F1","X-neg","net EV -23.94bp"),
 148: ("F1","X-neg","net EV -16.76bp"),
 149: ("F1","C","net EV -4.65bp (gross about +7bp)"),
 150: ("F1","C","net EV +0.73bp, PF 1.007 (gross about +12.7bp)"),
 151: ("F1","X-neg","net EV -18.51bp"),
 152: ("F1","C","net EV -4.87bp (gross about +7bp)"),
 153: ("F1","X-neg","net EV -17.79bp"),
 154: ("F1","X-neg","net EV -23.81bp"),
 155: ("F8","M","median net +6.2bp; core pass 0 after batch correction"),
 157: ("F8","X-neg","median net EV negative; core pass 0"),
 158: ("F8","X-neg","median net EV negative; core pass 0"),
 159: ("F8","X-neg","median net EV negative; core pass 0"),
 160: ("F8","X-neg","median net EV negative; core pass 0"),
 161: ("F8","X-neg","median net EV negative; core pass 0"),
 162: ("F6","X-neg","median net EV -24bp over 60 configs"),
 163: ("F6","M","median net EV +33bp over 60 configs; 0 pass correction"),
 164: ("F6","M","median net EV +36bp over 40 configs; 0 pass correction"),
 166: ("F6","C","median net EV -0.7bp (gross about +11bp) over 30 configs"),
 167: ("F2","M","median net EV +12bp over 30 configs; 0 pass"),
 168: ("F2","M","median net EV +5bp over 24 configs; 0 pass"),
 169: ("F5","X-neg","median net EV -6bp over 24 configs"),
 190: ("F2","M","100 configs; core pass 0"),
 191: ("F2","M","60 configs; core pass 0"),
 192: ("F2","M","60 configs; core pass 0"),
 193: ("F6","L","independent reproduction failed; 1-bar delay collapses result"),
 194: ("F2","M","50 configs; core pass 0"),
 195: ("F3","M","50 configs; core pass 0"),
 196: ("F3","M","50 configs; core pass 0"),
 197: ("F8","M","40 configs; core pass 0"),
 198: ("F5","M","30 configs; core pass 0"),
 220: ("F8","C","net EV -9.20bp, PF 0.787 (gross about +2.8bp)"),
 223: ("F1","X-neg","net EV -32.83bp; PF 0.737"),
 224: ("F1","X-bar","net EV +9.67bp, PF 1.093, M2 66%; below fixed selection line"),
 225: ("F1","X-neg","net EV -22.75bp"),
 226: ("F1","C","net EV -0.23bp (gross about +12bp)"),
 227: ("F1","X-neg","net EV -21.72bp"),
 228: ("F8","X-neg","OOS net EV -23.93bp; PF 0.312"),
 229: ("F1","X-neg","net EV -20.92bp"),
 230: ("F1","X-neg","net EV -17.94bp"),
 235: ("F1","X-proc","proposal rejected as duplicate structure; not evaluated"),
 238: ("F3","X-neg","late 24 trades; net EV -79.21bp; PF 0.557"),
 360: ("F2","R","D3 tag oracle is a keyword misfire; 19/64 cells beat SPY CAGR only in 2003-08..2010-12; 2011-18 negative in all cells"),
 358: ("F10","EXCL","annotation row, not a result"),
}
D3MAP = {"overfit/denominator":"M","data unavailable":"D","cost > edge":"C","leakage/defect":"L",
         "power too low":"P","oracle failure":"O","regime/sample concentration":"R",
         "other: process/gate stop":"X-proc"}
KW = [("F1", r"오더블록|order|\bOB|BOS|FVG|SMC|브레이커|스윕|sweep|breaker|fvg|블록"),
      ("F4", r"페어|pair"),
      ("F9", r"오버레이|overlay|VIX|COT|매크로|macro|신용|credit|금리|allocation|배분"),
      ("F5", r"캘린더|calendar|만기|expiry|휴장|요일|월말|월초|갭|gap|오버나이트|overnight|종가|close|세션|session|시간|시각|오프닝|캔들경계|정산|연말|옵션"),
      ("F3", r"반전|revers|평균회귀|RSI|눌림|pullback|볼린저|bollinger|MAX|클라이맥스|climax|소진|엔걸핑|핀바|도지|스토캐스틱|재진입|역방향|실패|되돌림|재방문|z-score|반등"),
      ("F7", r"\bKR\b|한국|코스피|KOSPI"),
      ("F6", r"섹터|sector|팩터|factor|로테이션|rotation|ETF|저변동|low-?vol|횡단면|cross|다요인|저베타|상대강도|relative|decile|저왜도|skew"),
      ("F8", r"펀딩|funding|\bOI\b|테이커|taker|청산|liquidation|프리미엄|premium|flow|체결|순량|basis"),
      ("F2", r"모멘텀|momentum|추세|trend|돌파|breakout|이평|SMA|EMA|Donchian|Ichimoku|Vortex|FRAMA|ATR|거래량|volume|하이킨|HA|변동성|신고|레인지|range|연속|streak|스파이크|압축")]
def family_kw(title):
    for f, pat in KW:
        if re.search(pat, title, re.I):
            return f
    return "F10"
def fam_for_stock(title):
    return family_kw(title)

rows = [json.loads(l) for l in open("docs/research/registry.jsonl") if l.strip()]
byid = {r["id"]: r for r in rows}
out = []
for r in D3.SEL:
    rid = r["id"]
    if rid in HAND:
        fam, cls, ev = HAND[rid]; src = "D4 re-read (registry fields)"
    else:
        fam = family_kw(r["title"]); cls = D3MAP.get(r["_cls"], "NONE")
        ev = "carried from D3 class; not re-read"; src = "D3 carried"
    out.append([rid, r["track"], fam, cls, src, ev])
out.sort(key=lambda x: (x[1] != "stock", str(x[0]).zfill(5)))
with open("docs/research/D4_rows.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["row_id","track","family","class","source","evidence"])
    w.writerows(out)
print("rows", len(out), "hand", sum(1 for x in out if x[4].startswith("D4")))
