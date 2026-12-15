import json
from z58_run import OUT, checked, HERE, PER, PIN, date, sha256


def fmt(x):
    return '—' if x is None else f'{100*x:+.2f}'


def join(seq):
    return ' / '.join(map(str,seq))


def report():
    blob = checked(OUT/'corrected.json').read_bytes()
    data = json.loads(blob)
    stats,cells = data['stats'],data['cells']
    assert data['pin']==PIN and data['total'] in (75,90)
    count = lambda field: sum(x[field] for k,x in stats.items() if not k.startswith('short'))
    assert min(x['holm']['25'] for x in stats.values())>.05
    lines = []
    add = lines.append
    add(f"# Z58 신규 상장 25개 중 Holm 통과 0개 · 현물 20개 중 표본 충족 {count('enough')}개 · 유효 75셀 · 누적 {data['total']}셀 · G 0건")
    add(f"""
현물 20개 중 세 구간·세 기준에 모두 평균 순초과 양수 {count('pos')}개, 위험조정 우위 {count('risk')}개,
전후반 모두 우위 {count('halves')}개다. 조건은 각각 독립 집계했다. 숏 5개는 참고 전용이다.
달력 0/36, 추세·모멘텀·펀딩·저변동·ML·페어·방어혼합 전부 0이었던 이전 계열과 달리
거래쌍이 처음 관측된 날짜를 기준으로 한 번만 진입하는 이벤트 연구다.

## 자료와 한계

[Binance 공개 아카이브](https://data.binance.vision/)의 로컬 Z50 현물 패널, 기존 현물 분봉과 상폐 월별 압축본을 결합했다.
최초 관측 {len(data['listing'])}쌍. UTC 기준 구간별 최초 관측 수는 BTC와 자료 첫날을 제외했다.
""")
    for label,(a,b) in zip('ABC',PER):
        n = sum(a<=date.fromisoformat(v[0])<=b and v[0]!=str(PER[0][0]) and s!='BTCUSDT'
                for s,v in data['listing'].items())
        add(f'- {label} {a}~{b} · {n}건')
    add("""
USDT 거래쌍 첫 관측은 공식 상장일의 대용치다. 보유 목록 밖 종목, 누락된 초기 월, 종목명 변경,
법정화폐·스테이블 거래쌍과 생존자 선택 영향이 있다. 전수 복원이나 독립 표본을 보장하지 않는다.
A 패널은 30일 이상 자료가 있는 종목으로 구성됐다. 별도 상폐 자료가 이 편향을 완전히 해소하지 못한다.
신규 다운로드·지출·공유 장부 쓰기·홀드아웃 평가·승인·실거래는 없었다.

## 이벤트별 순성과

D 첫날 종료 후 long은 D+1, avoid는 첫날 30% 이상 급등 시 제외, wait3·wait7은 D+4·D+8 시가 진입.
숫자는 보유 일수다. short는 상장일 중 UM 거래 관측 후 D+1 선물 매도다. 펀딩·강제청산 미반영으로 판정에서 제외했다.
현물은 매수·매도 각각 6bp, 숏은 양쪽 거래대금 각각 6bp다. 미진입은 현금이며 평균은 체결 건 기준이다.
비교 순서는 BTC 현물, BTC·ETH 동일가중, BTC·현금 반반이다. 같은 기간 매수보유하며 현금 수익은 0이다.
초과는 평균 수익률 차이(%p), 위험조정은 이벤트 평균/표본표준편차다. 중복 보유를 합친 계좌 수익률이 아니다.
구간 내 청산 불가 일정은 제외했다. 진입 시가가 없으면 미체결, 청산 시가가 없으면 전손이다.
구간 한 곳이라도 15건 미만이면 판정 불가다. —는 관측 또는 계산 불가다.

|규칙|A/B/C 건수|A/B/C 순수익 %|A 초과|B 초과|C 초과|최대 연도 집중 % (기준별)|판정|
|---|---|---|---|---|---|---|---|""")
    for k,cs in cells.items():
        x = stats[k]
        verdict = '판정 불가' if not x['enough'] else ('참고' if k.startswith('short') else '미통과')
        add('|'+ '|'.join([k,join(c['n'] for c in cs),join(fmt(c.get('mean')) for c in cs),
            *(join(fmt(v['excess']) for v in c['bench']) or '—' for c in cs),
            join(fmt(r) for r in x['shares']),verdict])+'|')
    add(f"""
청산가 부재 전손은 전체 셀 중복 합산 {sum(c['loss'] for cs in cells.values() for c in cs)}건이다.
BCC·DAI·VEN·BKRW 네 거래쌍에서 발생했다. 실제 전손이 확인된 것은 아니며 장기 보유 수익률을 낮추는 가정이다.
숏은 A 0건, B 1건, C 5건으로 전부 판정 불가다. 현물 다음 날 진입은 다섯 만기 모두 세 구간 평균이 음수였다.
연도 집중은 상장연도별 순초과 합 중 양수인 해들의 합에서 최대 연도가 차지하는 비율이다. 상한은 60%다.
반분은 각 구간의 달력 중점으로 나눴다. 월별 초과합 단측 부호검정의 구간·기준 최대 p를 썼다.
월 경계 중복 보유에 따른 종속성은 남는다. 표본 미달과 숏은 판정 p를 1로 고정했다.

|Holm 분모|최소 보정 p|5% 통과|
|---:|---:|---:|""")
    for den in next(iter(stats.values()))['holm']:
        add(f"|{int(den):,}|{min(x['holm'][den] for x in stats.values()):.6g}|0|")
    add(f"""
누적 두 분모와 각각 {data['total']}셀 추가 분모는 과거 개별 p를 읽지 않고 이번 가족 순위만 적용한 보수적 값이다.
사전등록 SHA-256 `{PIN}`
원 연구 첫 실행은 상장일 자정에 UM 시가가 있어야 한다고 잘못 제한했다. 첫 75셀은 ledger.json에 보존했다.
상장일 중 거래가 관측되면 인정하도록 수정하고 숏 15셀만 재계산했다. 원 연구 중복 포함 90셀이다. 수정 코드로 처음부터 실행하면 75셀이다.
별도 장부 `trading_data/cache/z58_20261215/corrected.json` SHA-256 `{sha256(blob).hexdigest()}`.
입력 {len(data['inputs'])}개 해시, 최초 관측일, 셀별 사건과 연도 합을 저장했다.
합성 단위 시험 6개 통과, 비용 제거·당일 체결·부호 반전 3개 검출. 새 심사·외부 검증은 실시하지 않았다.

## 위험조정과 반분 상세

|규칙|구간|전략 비율|기준 비율 3개|전반 초과 %p|후반 초과 %p|
|---|---|---:|---|---|---|""")
    ratio = lambda x:'—' if x is None else f'{x:.3f}'
    for k,cs in cells.items():
        for label,c in zip('ABC',cs):
            vals = [join(fmt(v['halves'][i]) for v in c['bench']) or '—' for i in range(2)]
            add('|'+ '|'.join([k,label,ratio(c.get('ratio')),join(ratio(v['ratio']) for v in c['bench']) or '—',*vals])+'|')
    add('\nLANE_DONE Z58')
    (HERE/'REPORT_Z58_20261215.md').write_text('\n'.join(lines).replace('  \n','\n')+'\n')


if __name__=='__main__':
    report()
