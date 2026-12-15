from z59_data import path, OUT, PIN, HERE, json, hashlib
import numpy as np


def summarize(cells):
    tests = [t for c in cells for t in c['tests']]
    years = {}
    for c in cells:
        for year,(x,y) in c['annual'].items():
            years[year] = years.get(year,0.) + x
    pos = sum(max(v,0) for v in years.values())
    concentration = max(years.values())/pos if pos else 1.
    bear = [cells[i]['annual'][year][1] for i,year in [(0,'2018'),(2,'2022')]]
    return (max(t['p'] for t in tests), min(t['excess'] for t in tests),
            min(t['ds'] for t in tests), min(min(t['halves']) for t in tests),
            concentration, *bear)


def report():
    raw = path(OUT/'ledger.json').read_bytes()
    obj = json.loads(raw)
    assert obj['pin'] == PIN and len(obj['rows']) == 30
    rows = obj['rows']
    stats = {k:summarize(v) for k,v in rows.items()}
    holm = {}
    last = 0.
    for i,k in enumerate(sorted(stats,key=lambda k:stats[k][0])):
        last = max(last, min(1.,(30-i)*stats[k][0]))
        holm[k] = last
    a = np.array(list(stats.values()))
    p,e,s,h,c,b1,b2 = a.T
    good = (e>0)&(s>0)
    robust = good&(h>0)&(c<=.5)&(b1>=0)&(b2>=0)
    passed = robust&(p<=.05/5205418)&np.array([holm[k]<=.05 for k in stats])
    lines = [f"Z59 통과 {passed.sum()}/30 · 90셀 · 세 구간 9개 비교에서 모두 순수익과 샤프 우위 {good.sum()}개 · G 0건",
             "", "## 사전등록과 판정", "", f"사전등록 SHA-256 `{PIN}`",
             f"별도 장부 trading_data/z59_20261215/ledger.json SHA-256 `{hashlib.sha256(raw).hexdigest()}`.",
             f"9개 순수익 차 양수 {(e>0).sum()}개, 샤프 차 양수 {(s>0).sum()}개, 반분 18개 모두 우위 {(h>0).sum()}개. 연도 집중과 약세장을 포함한 성과 조건 동시 충족 {robust.sum()}개.",
             f"교집합 검정 최소 p {p.min():.6g}, Holm 통과 {sum(x<=.05 for x in holm.values())}개. 누적 분모별 단측 5% 기준과 통과 수는 " +
             ", ".join(f"{n:,}에서 {0.05/n:.5g} ({(p<=.05/n).sum()}개)" for n in (4327751,5205418)) + ".",
             "", "## 구간별 결과", "",
             "수익은 편도 6bp 차감 후 누적 복리다. 우위 수는 세 기준 모두에 대한 순수익과 연율 샤프 차가 양수인 규칙 수다. 소실은 유효 일봉이 사라진 횟수다.",
             "", "|구간|일수|알트 최소/중앙/최대|소실|BTC|동일가중|60/40|전략 최저~최고|우위 수|",
             "|---|---:|---|---:|---:|---:|---:|---|---:|"]
    for i,u in enumerate(obj['audit']):
        cells = [v[i] for v in rows.values()]
        nets = [v['net'] for v in cells]
        count = sum(all(t['excess']>0 and t['ds']>0 for t in v['tests']) for v in cells)
        lines.append(f"|{'ABC'[i]}|{u['days']}|{'/'.join(map(str,u['breadth']))}|{u['lost']}|" +
                     "|".join(f"{x:.2%}" for x in u['bench'])+f"|{min(nets):.2%} ~ {max(nets):.2%}|{count}|")
    lines.extend(["","## 규칙별 진단","",
        "번호 0~4는 상대 모멘텀, 상대 추세, 거래대금 지배력 하락, 20일 폭, 50일 폭을 각각 두 배 반영한다. 5는 동등 투표다. 차이는 퍼센트포인트, 집중은 양의 연도별 BTC 초과 기여 중 최대 비중이다. 양의 해가 없으면 100%로 처리했다.",
        "", "|L-번호|A 순수익|B 순수익|C 순수익|최소 차|최소 샤프 차|반분 최소 차|집중|2018 BTC 차|2022 BTC 차|p|Holm|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"])
    for k,(pv,ex,ds,half,conc,y1,y2) in stats.items():
        lines.append(f"|{k}|"+"|".join(f"{x['net']:.2%}" for x in rows[k])+
                     f"|{100*ex:.2f}|{ds:.3f}|{100*half:.2f}|{conc:.1%}|{100*y1:.2f}|{100*y2:.2f}|{pv:.5g}|{holm[k]:.5g}|")
    print("\n".join(lines))


if __name__ == "__main__":
    report()
