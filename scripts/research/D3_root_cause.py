import json, re, sys, collections
ROOT = "/home/noroot/CODE/Coin_Trade/"
ROWS = [json.loads(l) for l in open(ROOT + "docs/research/registry.jsonl") if l.strip()]
TARGET = {"REJECT", "NOT_EVALUABLE", "BLOCKED", "NULL"}
# ordered rules: first match wins (lower-cased combined text)
RULES = [
    ("oracle failure", r"oracle|오라클"),
    ("leakage/defect", r"leak|look-?ahead|룩어헤드|누설|defect|결함|버그|\bbug|causality|인과성|잘못된 정의|\binvalid\b|무효"),
    ("data unavailable", r"data unavail|데이터 (없|부재|불가|미보유)|not available|unavailable|missing data|결측|no data|수집 (불가|실패)|데이터 (게이트|차단)|데이터권리|\bpit\b|blocked"),
    ("power too low", r"\bpower\b|\bmde\b|검정력|underpowered|표본 ?부족|sample too small|too few|표본<|<30|최소 ?\d+건|소규모|극소셀"),
    ("overfit/denominator", r"overfit|과적합|denominator|분모|multiplicity|다중|holm|bonferroni|selection bias|탐색 과다|m_cum|\d+셀|\d+개 셋업|\d+조합|격자|cells"),
    ("cost > edge", r"cost|비용|수수료|\bfee|slippage|슬리피지|turnover|회전율|spread|스프레드|whipsaw|휩쏘"),
    ("regime/sample concentration", r"2008|regime|레짐|concentrat|집중|ex-?20\d\d|ex 20|\bhalf|반쪽|single (window|crash|episode)|crash only|상승장|기간 의존|sub-?period|subperiod|구간 의존|한 구간|우연"),
    ("other: process/gate stop", r"prereg|사전등록|lane|closed|frozen|freeze|보류|미완|미독|not read|미실행|결과 없음|중단|no real data"),
    ("other: null/below-bar", r".*"),
]
def text(r):
    return " ".join(str(r.get(k) or "") for k in ("verdict","phase","title","method","scope","headline_metric","bar","note")).lower()
def classify(r):
    t = text(r)
    for cls, pat in RULES:
        if re.search(pat, t):
            return cls
    return "other: null/below-bar"
SEL = [r for r in ROWS if r["verdict"] in TARGET]
for r in SEL:
    r["_cls"] = classify(r)
if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "table"
    if mode == "rows":
        for r in SEL:
            if r["_cls"] == sys.argv[2]:
                print(r["id"], r["track"], r["verdict"], r["title"][:60], "|", (r["note"] or "")[:80])
    else:
        c = collections.Counter((r["_cls"], r["track"]) for r in SEL)
        for cl, _ in RULES:
            print(f"{cl:30s} coin={c[(cl,'coin')]:3d} stock={c[(cl,'stock')]:3d}")
        print("total", len(SEL), dict(collections.Counter(r["track"] for r in SEL)))
