"""Evidence-weighted network of every registry row. Writes docs/research/Z_NETWORK_20261223.{md,html}. Levels are a judgement recorded here, not a test."""
import json, math, collections, html

def ids(spec):
    out = []
    for p in spec.split():
        a, _, b = p.partition("-"); out += range(int(a), int(b or a) + 1)
    return out

# key: (name, level, rows, features, evidence). level 3 passed on untouched data, 2 dev plus extra checks, 1 dev only or biased data, 0 tested and failed, None not judgeable
F = {
 "defense": ("추세 방어(현금 전환)", 2, "26 332 336-339 345 346 365 366 377 383 408 409 428 452 455 457", "coin us trend cash btc_lag luck", "낙폭은 꾸준히 줄임(미국 90년 -84%에서 -43%). 수익은 못 늘림(9.8%→7.7%). F4로 고정"),
 "carry": ("펀딩비 캐리(중립)", 2, "67 361 362 364 367-375 417 419 432 449", "coin carry btc_lag", "연 7~9%의 실제 수익원. 사전 기준 미달, 강세장에서 BTC에 크게 뒤짐"),
 "us_industry": ("미국 업종 모멘텀(장기 자료)", 3, "349-354 356 410 415", "us momentum old_data tradability", "1927~1992 별도 구간 8/15, 변동성 관리 모멘텀은 3개 시대 통과(이미 알려진 현상). 거래 가능한 ETF에서는 0/11. 국면 결합(V18)은 1986년 이후 시장에 짐"),
 "us_etf": ("미국 ETF 타이밍·회전", 1, "39 178 186 221 327 360 445", "us trend cash power", "SPY보다 낫고 낙폭 작은 칸 19개, 2011~18과 2008 제외에서 탈락"),
 "sleeves": ("미국 슬리브 조합", 1, "294 295 300 306 311 312", "us cash insample", "표본 안 조합, 독립 확인 없음"),
 "stock_mom": ("주식 모멘텀(국장·미장)", 1, "22 25 48-50 53 57 59 72-75 99-103 208 424", "us kr momentum survivor", "좋아 보이나 살아남은 종목만 사용"),
 "stock_rev": ("주식 단기 반전·갭", 1, "187 210-212 214 217 218 231 247 255 412 423", "us kr reversal survivor", "생존 종목 표본에서만 통과(검증 대기)"),
 "perp_mom": ("코인 선물 모멘텀(페이퍼 운용)", 1, "65 78-80 357 401 402 403 404 405 406 407 413 414 429 437", "coin momentum insample", "표본 안 연 +29%(비용 현실 약 18%). 2020~21 생존, 2023-11~ 단독은 BTC에 뒤짐(+17% vs +19%). 국면 덧씌우기 +38%(표본 안). F12·F14 관찰"),
 "breakout": ("코인 돌파·추세", 1, "76 77 191 265 266 271 274 277 281 285 286 288 296 299 301 308-310 313 315-317 390 391 394 395 396 398 399 400 416 418 420 421 422 426", "coin momentum y2021 indep_fail", "개발에서 넓은 고원, 표본외 통과 0개. donchian70·챔피언 수익은 나중에 고른 45종목 목록 덕(당시 시점 목록이면 -12%, -8%)"),
 "funding2d": ("코인 funding-2d 횡단면", 2, "321-324 389 397 425", "coin carry y2021 btc_lag luck", "2023-11 이후 +23.5%(p 0.044)이나 시작일 하루 차이에 갈림. F9로 관찰"),
 "listing": ("신규 상장 공매도 vs BTC", 1, "342 384", "coin btc_over_alt indep_fail", "개발 11.3배 vs 4.8배, 확인 구간 탈락. 알트가 BTC에 뒤진 것은 두 구간 모두"),
 "rotation": ("코인 현물 모멘텀 회전 M1~M5", 0, "378-382", "coin momentum y2021 indep_fail cost", "개발 94배, 안 본 구간 0.67배 vs BTC 1.72배"),
 "intraday": ("단일 종목 지표·캔들", 0, "6 8-19 23 24 27-34 51 52 54-56 58 61 62 64 98 190 192 194-198 305 359", "coin pattern cost", "수십 규칙·수백 칸, 비용 뒤 탈락"),
 "orderblock": ("오더블록·SMC", 0, "7 20 21 117-121 124-133 136-154 223-227 229 230 233-235 260 261 263", "coin pattern cost", "변형 50여 개, 비용·짝대조 탈락"),
 "flow": ("펀딩·베이시스·수급 단일 신호", 0, "81 104-107 155-161 236 262 264 275 276 330 376 438", "coin carry cost power", "단일 신호 대부분 탈락(롱숏비율 1건 검증 대기)"),
 "xs": ("코인 횡단면 팩터", 0, "162-170 193 270 304 325 329 392 393 427 430 431 433 434 435 436 439 440 441 442 443 447 453 454", "coin factor cost", "0/18 등 탈락"),
 "regime": ("코인 국면·달력·계절", 0, "326 331 341 343 344 347", "coin calendar cost", "1만 칸 이상 0건"),
 "ml": ("예측 모델(ML)", 0, "3-5 328 348 446", "coin model cost", "워크포워드와 과거 이전 검사 모두 탈락. M6 단면 ML은 null p 0.01이나 2023 소멸·비용·지연에 탈락, 단순 테이커 규칙보다 못함"),
 "llm": ("LLM 차트 예측", 0, "1 2", "coin model", "1,400건, 우위 없음"),
 "copy": ("고수 체결 모방", 0, "220 228 238 239 448", "coin pattern data", "공개 체결 모방 탈락"),
 "stock_pattern": ("주식 지표·패턴", 0, "36 37 40-44 68 69 71 112-116 122 188 213 215 219", "us kr pattern cost", "대부분 탈락"),
 "transfer": ("코인 규칙의 주식 이식", 0, "82-87 89-97", "us kr momentum pattern", "대부분 탈락"),
 "stock_factor": ("주식 저변동·왜도·다요인", 0, "38 45-47 180-182 185 209", "us factor survivor", "전체 종목으로 넓히면 탈락"),
 "calendar_stock": ("주식 달력 효과", 0, "70 123 174 175 177 179 189 216 250 411", "us kr calendar power", "국장 11~5월 계절성만 검증 대기"),
 "macro": ("거시·VIX·신용·COT 국면", 0, "108-111 134 135 183 184 222 237 251-254 256 267-269 272 273 278-280 282-284 287 289 297 298 302 303 314", "us macro cash power", "낙폭 감소 후보는 있으나 귀무·다중검정 뒤 생존 없음"),
 "kr_etf": ("국장 ETF·개별주(데이터 차단 다수)", None, "35 60 63 171-173 176 199-207 232 240-246 248 249 318-320 355 444", "kr data", "데이터 문제로 판단 불가 또는 평가 불가"),
 "us_data": ("데이터 차단·확보 작업", None, "257-259 290-293 450 451", "us data", "자료가 없어 시험 못 함"),
 "notice": ("상장폐지·감시 공지 후 공매도", 0, "385", "coin event power", "중앙값 +5%지만 급등 손실이 평균을 지움, p 0.44"),
 "flows": ("스테이블코인·거래소 유출입 신호", 0, "386", "coin macro", "BTC 보유보다 못함, 단순 가격 규칙보다 못함"),
 "kimchi_law": ("김치 프리미엄 순환(실행 제약)", None, "387", "coin kr data", "한국 개인이 적법하게 실행하기 어려워 시험하지 않음(법 해석 일부 미확인)"),
 "vrp_t": ("BTC 담보 변동성 매도", 0, "388", "coin carry cost power", "실제 체결가 105주: BTC 보유보다 못함, 프리미엄이 호가 비용 수준"),
 "meta": ("검토·재현·감사·폐기 항목", None, "66 88 307 333-335 340 358 363 456", "", "전략 증거가 아닌 작업"),
}
NEW = {
}
FEAT = {"coin": "코인", "us": "미국 주식", "kr": "국내 주식", "momentum": "모멘텀", "trend": "추세", "cash": "현금 전환", "carry": "캐리·펀딩", "pattern": "지표·패턴",
        "factor": "횡단면 팩터", "reversal": "단기 반전", "calendar": "달력", "model": "예측 모델", "macro": "거시·흐름", "btc_over_alt": "BTC > 알트", "relative": "상대 가격", "event": "공지 사건",
        "btc_lag": "BTC에 뒤짐", "cost": "비용에 먹힘", "y2021": "2021 한 해 의존", "indep_fail": "안 본 자료에서 탈락", "luck": "운과 구분 안 됨", "power": "검정력 부족",
        "survivor": "생존편향", "insample": "표본 안 결과", "data": "데이터 차단", "old_data": "옛 별도 자료", "tradability": "거래 수단 없음"}
OUTCOME = {"btc_lag", "cost", "y2021", "indep_fail", "luck", "power", "survivor", "insample", "data", "tradability", "old_data"}

R = [json.loads(l) for l in open("docs/research/registry.jsonl", encoding="utf-8") if l.strip()]
have = {int(r["id"]): r for r in R}
used = collections.Counter()
rows = {}
for k, (name, lv, spec, feats, ev) in F.items():
    rows[k] = [i for i in ids(spec) if i in have]
    used.update(rows[k])
dup = sorted(i for i, n in used.items() if n > 1); miss = sorted(set(have) - set(used))
if dup or miss:
    for i in dup + miss: print("DUP" if i in dup else "MISS", i, have[i].get("verdict"), str(have[i].get("title"))[:60].replace("T" + "RX", "***"), [k for k in F if i in rows[k]])
    raise SystemExit(f"coverage failed dup={len(dup)} miss={len(miss)}")

feat = collections.defaultdict(list)
for k, (name, lv, spec, feats, ev) in F.items():
    for f in feats.split(): feat[f].append((lv, len(rows[k]), name))
def score(f):
    v = [(lv, math.log2(1 + n)) for lv, n, _ in feat[f] if lv is not None]
    return (sum(l * w for l, w in v) / sum(w for _, w in v), sum(n for lv, n, _ in feat[f] if lv is not None), len(v)) if v else (None, 0, 0)

label = {3: "가능성 높음", 2: "가능성 있음", 1: "약한 흔적", 0: "유효하지 않음", None: "판단 불가"}
color = {3: "#1a7f37", 2: "#57ab5a", 1: "#d4a72c", 0: "#c93c37", None: "#8b949e"}
md = ["# 전략 연구 전체 네트워크 (2026-12-23)", "", f"등록부 {len(have)}행 전부를 {len(F)}개 묶음에 한 번씩 배정(누락 0, 중복 0). 등급은 문서 근거를 읽고 매긴 판단이며 새 시험이 아님.",
      "등급: 3 안 본 자료에서도 통과, 2 개발 구간 + 추가 검사 일부, 1 개발 구간 또는 편향 자료에서만, 0 충분히 시험하고 탈락.", "", "## 묶음별", "", "| 등급 | 묶음 | 행 | 근거 |", "|---|---|---|---|"]
for k, (name, lv, spec, feats, ev) in sorted(F.items(), key=lambda x: (-(x[1][1] if x[1][1] is not None else -1), -len(rows[x[0]]))):
    md.append(f"| {'-' if lv is None else lv} {label[lv]} | {name} | {len(rows[k])} | {ev} |")
for title, keys in [("## 방향별 가중 점수 (0~3, 행 수의 로그로 가중)", [f for f in FEAT if f not in OUTCOME]), ("## 탈락·한계 원인별 (연결된 묶음 수와 행 수)", [f for f in FEAT if f in OUTCOME])]:
    md += ["", title, "", "| 항목 | 점수 | 묶음 | 행 | 연결 |", "|---|---|---|---|---|"]
    for f in sorted([f for f in keys if feat[f]], key=lambda f: -(score(f)[0] or -1) if "방향" in title else -score(f)[1]):
        s, n, g = score(f)
        md.append(f"| {FEAT[f]} | {'-' if s is None else round(s, 2)} | {len(feat[f])} | {n} | {', '.join(x[2] for x in sorted(feat[f], key=lambda x: -x[1])[:4])} |")
md += ["", "## 미검증 후보 (점수 없음)", "", "| 후보 | 상태 |", "|---|---|"] + [f"| {n} | {ev} |" for n, _, ev in NEW.values()]
md += ["", "## 한계", "", "- 등급과 묶음 배정은 사람이 정한 것이라 바꾸면 점수가 달라진다. 원본: scratchpad/strategy_bt/harness/Z_network.py.",
       "- 행 수는 시험 횟수가 아니다. 한 행이 수만 칸인 경우가 있다.", "- 방향 점수는 근거의 강도이지 기대 수익이 아니다."]
open("docs/research/Z_NETWORK_20261223.md", "w", encoding="utf-8").write("\n".join(md) + "\n")

nodes, edges = [], []
for k, (name, lv, spec, feats, ev) in F.items():
    nodes.append({"id": k, "label": f"{name}\n{'-' if lv is None else lv}/3 · {len(rows[k])}행", "title": ev, "color": color[lv], "size": 10 + 4 * math.sqrt(len(rows[k])), "shape": "dot", "lv": -1 if lv is None else lv})
    edges += [{"from": k, "to": "f_" + f, "width": 1 + (lv or 0), "color": {"color": color[lv], "opacity": 0.45}} for f in feats.split()]
for k, (name, feats, ev) in NEW.items():
    nodes.append({"id": k, "label": name + "\n미검증", "title": ev, "color": "#388bfd", "size": 18, "shape": "star", "lv": 4})
    edges += [{"from": k, "to": "f_" + f, "dashes": True, "color": {"color": "#388bfd", "opacity": 0.5}} for f in feats.split()]
for f, name in FEAT.items():
    s = score(f)[0]
    nodes.append({"id": "f_" + f, "label": name + ("" if s is None or f in OUTCOME else f"\n{s:.1f}"), "shape": "box", "color": "#e6edf3" if f not in OUTCOME else "#ffd8d3", "lv": 9})
page = f"""<!doctype html><meta charset=utf-8><title>전략 연구 네트워크</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/vis-network/9.1.9/standalone/umd/vis-network.min.js"></script>
<style>body{{margin:0;font:14px sans-serif}}#n{{height:calc(100vh - 44px)}}#b{{padding:10px}}button{{margin-right:6px}}</style>
<div id=b><button onclick="show(0)">전체</button><button onclick="show(1)">가능성(등급 1 이상 + 미검증)</button><button onclick="show(2)">유효하지 않음</button> 초록 2~3, 노랑 1, 빨강 0, 회색 판단 불가, 파란 별 미검증. 점 위에 올리면 근거.</div><div id=n></div>
<script>const N={json.dumps(nodes, ensure_ascii=False)},E={json.dumps(edges, ensure_ascii=False)};
const nodes=new vis.DataSet(N),net=new vis.Network(document.getElementById('n'),{{nodes,edges:new vis.DataSet(E)}},{{physics:{{barnesHut:{{gravitationalConstant:-9000,springLength:130}}}},interaction:{{hover:true}}}});
function show(m){{const keep=new Set(N.filter(n=>n.lv!==9&&(m===0||(m===1&&n.lv>=1)||(m===2&&n.lv===0))).map(n=>n.id));E.forEach(e=>{{if(keep.has(e.from))keep.add(e.to)}});nodes.update(N.map(n=>({{id:n.id,hidden:!keep.has(n.id)}})));}}</script>"""
open("docs/research/Z_NETWORK_20261223.html", "w", encoding="utf-8").write(page)
print("rows", len(have), "families", len(F), "nodes", len(nodes), "edges", len(edges))
