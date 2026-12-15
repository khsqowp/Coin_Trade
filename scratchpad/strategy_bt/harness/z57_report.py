"""Read the sealed local results only. No market data or reruns."""
import json
from hashlib import sha256
from z57_run import checked, PIN, DEN

raw = checked("cache/z57_20261215/ledger.json").read_bytes()
data = json.loads(raw)
s, rows = data["stats"], data["rows"]
cells = [t for group in rows.values() for t in group.values()]
assert data["pin"] == PIN and tuple(data["den"]) == DEN
assert len(s) == len(rows) == 36 and len(cells) == len({v["id"] for v in cells}) == 108
assert data["ledger"]["cells_counted_in_denominator"] == 108
assert all(t["state"] == "SCREENED" for t in cells)
assert all(v["p"] == max(t["p"] for t in rows[k].values()) for k, v in s.items())
both = sum(v["net"] and v["risk"] for v in s.values())
print(f'# Z57 달력 규칙 36개 중 확증 {sum(v["pass"] for v in s.values())}개 · 세 구간 순초과와 샤프 동시 우위 {both}개 · 108셀 · G 0건')
print()
print("세 구간 모두에서 각 조건을 충족한 개수는 순누적 우위 %d개, 샤프 우위 %d개, 각 구간 전후반 우위 %d개다." %
      tuple(sum(v[k] for v in s.values()) for k in ("net", "risk", "halves")))
print("연도 집중 상한 충족은 %d개다. 조건별 집계는 서로 겹친다." % sum(v["share"] <= .5 for v in s.values()))
print()
print("|Holm 분모|최소 보정 p|5% 통과|\n|---:|---:|---:|")
for i, n in enumerate(DEN):
    p = [v["holm"][i] for v in s.values()]
    print(f"|{n:,}|{min(p):.6g}|{sum(x <= .05 for x in p)}|")
print("""
36은 가설 가족, 다음 두 행은 지정 누적 분모, 마지막 두 행은 각 분모에 108셀을 더한 값이다. 기존 시도의 개별 p값은 읽지 않았다. 누적 행은 Z57의 순위에 전체 분모를 적용한 보수적 보정이다.

## 기간과 기준 수익

|자산|A / B / C 관측일 수|상시보유 순수익 A / B / C (%)|
|---|---|---|""")
for sym in ("BTC", "ETH", "EW", "SPY", "QQQ"):
    vals = rows[sym+"/mon"].values()
    print("|"+sym+"|"+" / ".join(str(t["n"]) for t in vals)+"|"+" / ".join(f'{100*t["ref"]:.2f}' for t in vals)+"|")
for sym in ("BTC", "SPY"):
    print("\n"+sym+" 기준 구간은 "+" / ".join(t["start"]+"~"+t["end"] for t in rows[sym+"/mon"].values())+"이다.")
print("\n시각 규칙의 공통 시가 누락에 따른 미진입 / 종가 대체 횟수는 "+
      ", ".join(f'{k} {v["missed"]}/{v["fallback"]}' for k,v in rows["BTC/clock"].items())+"이다.")
print("""
## 전수 결과

각 세 숫자는 A / B / C 순서다. 초과는 누적 순수익 차이(%p), ΔS는 연율 샤프 차이다. 반분은 구간마다 앞·뒤의 로그 초과 부호다. 0은 비양수로 처리한다. 집중은 양의 연도 로그 초과 중 최대 비중이며 양의 연도가 없으면 100%로 처리했다. 연도 열은 로그 초과 ×100이며 미국 2018년은 10월 26일까지다. p는 세 구간 중 가장 큰 단측 p다.

|자산/신호|초과|ΔS|반분|집중|2018 / 2022|p|Holm 36|
|---|---|---|---|---|---|---:|---:|""")
for key, v in s.items():
    vals = rows[key].values()
    e = "/".join(f'{100*t["excess"]:+.2f}' for t in vals)
    ds = "/".join("NA" if t["ds"] is None else f'{t["ds"]:+.2f}' for t in vals)
    halves = "/".join("".join("+" if x > 0 else "-" for x in t["half"]) for t in vals)
    years = "/".join(f'{100*v["years"][k]:+.2f}' if k in v["years"] else "—" for k in ("2018","2022"))
    print(f'|{key}|{e}|{ds}|{halves}|{v["share"]:.1%}|{years}|{v["p"]:.5g}|{v["holm"][0]:.5g}|')
print(f"""
## 검증 근거

- [사전등록](z57_prereg.md) 커밋 9c6049f, SHA-256 `{PIN}`.
- 별도 TrialLedger `trading_data/cache/z57_20261215/ledger.json` SHA-256 `{sha256(raw).hexdigest()}`. 입력 {len(data["hashes"])}개 해시, 고유 SCREENED 108건, 일별 성과에서 집계한 구간·반분·연도·보정값을 보존했다. 공유 장부에는 쓰지 않았다.
- Z42의 추세·순위, Z47/52/54의 가격 신호, Z30의 주기 오프셋을 반복 탐색하지 않았다. 신호는 전 관측일 달력으로 고정했고 clock은 전분에 예약했다. 월요일 신호는 다음 거래일 시가부터 적용한다. 과거 전체 연구와 중복이 전혀 없는지는 확인 안 됨.
- Z50 현물 일봉, Binance 현물 분봉, Lane T 조정 ETF 패널을 사용했다. 비용은 편도 6/5bp다. 동일가중은 매일 재조정한다. 가격 상승으로 달라진 보유 비중에도 매매비용을 반영했다.
- 합성 단위 시험 6개 통과, 비용 제거·당일 체결·부호 반전 3/3 탐지. 실제 구간별 산출은 1회다. 원시 가격과 별도 장부는 Git 추적에서 제외했다.

## 한계

기간이 겹치지 않아도 독립성은 보장되지 않는다. BTC·ETH·EW와 SPY·QQQ는 각각 수익이 겹친다. 코인 B는 1년 미만으로 연말 신호가 없고 샤프가 정의되지 않는다. 반감기 날짜는 일 단위이며 현물 08시 주변 효과로 정산 인과관계를 식별할 수 없다. 미국 만기는 표준 달력 대리값이다. HAC 정규 근사는 짧거나 거래가 드문 구간에서 불안정하다. 2022년 미국 자료, 홀드아웃, 추가 스트레스·무작위 귀무·실시간 검증은 이번 범위에서 확인하지 않았다. 비용 지출 0, 승인 생성·주문·AWS 실행 없음.

LANE_DONE Z57""")
