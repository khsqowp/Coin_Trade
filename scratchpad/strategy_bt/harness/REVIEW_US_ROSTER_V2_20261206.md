# RV1 독립 적대 검토 | 미국 ETF 로스터 v2 | 2026-12-06

**최종 판정 `FIX_THEN_FREEZE`. BLOCKER 4건, MAJOR 6건, MINOR 2건.** 검토 기준본은 AGY의 `71ba38d`다. 지정된 6개 파일과 동결 ETF 엔진, M1·M2 로더, 공통 경로 가드를 대조했다. 사전등록서에 적힌 런타임 6개 해시는 현재 파일과 일치했다. 실데이터 계산은 SHA 고정 TRAIN ETF로 한정했다. 미국·코인 실홀드아웃 데이터 접근 0, 지출 0원.

## BLOCKER

1. **B1 · TRAIN 경계가 원시 읽기 전에 적용되지 않는다.** `us_roster_v2_runner.py:407–428` 및 `n1_us_roster_v2_analysis.py:187–248`가 M1과 M2 원본을 연다. `m1_data.py:72–75,86–119,120–161,180–185`는 날짜 필터로 반환 행을 제한한 뒤 원본 전체를 해시한다. TIPS 실행에 Treasury·Cboe·VX까지 연다. Parquet 필터는 반환 행 제한이며 혼합 행 그룹의 물리 읽기를 봉쇄하는 계약이 아니다. `m2_cot_data.py:87–156`는 파일명으로 연도를 고르고 Zstd 전체를 읽어 문자열로 변환한 뒤 각 행의 날짜를 검사한다. 연간 컨테이너에 절단일 이후 행이 있으면 TRAIN에서도 그 바이트가 메모리에 들어간다. 내용이 다른 이름으로 보관된 경우에도 경계는 파일명으로 증명되지 않는다. N1의 참조 CSV/JSON도 경로 가드·날짜/해시 확인 없이 읽고, CSV 비교는 길이와 NAV 값만 본다. 반면 정상 ETF 입력은 동결 엔진의 고정 SHA·크기·행 수·날짜 검사를 거친다. **동결 조건**은 물리적으로 분리된 TRAIN 전용 입력과 사전 승인된 입력 계보, 모든 참조의 경로 및 날짜 검증이다. 실원본을 열어 해당 행의 존재 여부를 확인하는 작업은 수행 범위에서 제외했다.

2. **B2 · 승인과 입력 번들의 결합이 강제되지 않는다.** `us_roster_v2_runner.py:222–286,289–345,433–445,823–838`에서 매니페스트 SHA와 승인자·시각이 선택값이다. 데이터 로더는 호출자가 토큰을 검증했다고 가정하고, 프로그램 호출 경로는 승인·사전등록 위치를 고정하지 않는다. CLI는 논리 입력 키를 바꿀 수 있고 검증 결과에 배정 파일의 역할까지 결합하지 않는다. H8도 공개 로더와 호출자 검증 구조를 공유한다. 파일명보다 데이터 접근 계층에서 승인과 고정된 역할별 객체를 강제하고, 매니페스트 SHA를 필수화해야 한다. 운영 경로의 실제 접근 시험은 수행하지 않았다.

3. **B3 · 동결 해시와 1회 사용이 운영에서 강제되지 않는다.** 러너는 문서 해시와 초안 문자열 부재를 검사하지만, 동결된 상태 및 문서가 열거한 실행 코드의 해시를 실행 전에 대조하지 않는다. 사전등록서는 해시 확인과 실행 뒤 승인 파일 삭제를 사람에게 맡긴다. 결과 파일의 덮어쓰기 방지는 다른 출력 이름 또는 동시 실행을 포함한 1회 제한을 보장하지 않는다. 문서·전이 의존 코드·입력 계약을 읽기 전에 확인하고, 1회 예약을 원자적으로 소비하며 중단 시 상태를 남겨야 한다. 지표 정의와 고정 시드도 이 경계에 포함한다.

4. **B4 · 홀드아웃 전체 구간을 검증한다는 계약을 코드가 강제하지 않는다.** `us_roster_v2_runner.py:450–474`는 입력이 주장하는 최종 날짜까지 XNYS 연속성을 검사한다. `h8_roster_metrics.py:62–77,112–138,251–275`는 2020을 최소 10세션, 2022를 연도 키의 존재로 확인한다. 따라서 이후 연도 전체를 생략하거나 2022년 부분 연도를 제출해도 그 자체로 거부되지 않는다. FRED·COT에는 ETF 평가 종료일까지의 커버리지 확인도 없다. 적격 최종일과 예외 정책을 결과 열람 전에 동결하고, 필수 달력 구간과 거시·COT 빈티지 커버리지를 판정 전에 검사해야 한다.

## MAJOR

1. **M1 · COT 공표일과 주문 시점에 남은 PIT 구멍.** 평시 화요일 관측은 금요일까지 차단하고 금요일 종가 신호가 다음 거래일 시가에 체결된다. CFTC의 일반 공표 시각은 동부 15:30이다. 로더는 날짜만 비교하므로 공표일과 조기 폐장일이 겹칠 때 공표 전 종가에서 신호를 사용할 수 있다. 조기 폐장이 당일 확정되는 경우 외에도, `m2_cot_data.py:251–271`은 다음 실제 세션을 보고 이번 세션이 주 마지막인지 결정하므로 예고 없는 미래 휴장에 신호 날짜가 의존할 수 있다. 2013년 보정은 코드에 있으나 공지 6745-13은 10월 25일과 주간 계획까지만 지지한다. 나머지 정확한 날짜·시간은 확인 안 됨. 2018~19 지연에 인용한 7866-19는 다른 사안이며 관련 공지는 7864-19다. 공지 일정과 실제 공표를 구분하고 최초 공표 시각을 XNYS 폐장 시각과 대조해야 한다. [CFTC 공표 규약](https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm), [2013년 6745-13](https://www.cftc.gov/PressRoom/PressReleases/6745-13), [2019년 7864-19](https://www.cftc.gov/PressRoom/PressReleases/7864-19), [7866-19](https://www.cftc.gov/PressRoom/PressReleases/7866-19)

2. **M2 · FRED 두 세션 지연은 구현됐으며 최초 빈티지는 별도 증거가 필요하다.** `us_roster_v2_runner.py:363–384,546–561`은 뒤로만 최근 관측을 매칭하고 두 세션 밀어 42세션 변화량을 계산한다. 미래값 변조와 지연 제거 시험에서 이 경계를 확인했다. 관측일 지연은 배포 지연·정정·과거값 재계산을 검증하지 않는다. 초안은 ALFRED 대조를 통과 후 절차로 두지만, 첫 빈티지가 달라지면 홀드아웃 자체의 신호가 달라진다. 빈티지와 조정가격의 사용 가능 시점을 데이터 적격 조건으로 먼저 명시해야 한다.

3. **M3 · Holm 산식은 맞지만 귀무와 규칙 적용 범위가 부족하다.** `h8_roster_metrics.py:141–194`의 정렬 후 `(M-rank)×p` 누적 최대는 7개 유효 p값에 대한 표준 Holm이다. 7개는 새 홀드아웃 가설이며 TRAIN 탐색 3,572와 구분한다. 3,572는 문서 산술과 코드 라벨을 대조했고 장부 독립 대사는 확인 안 됨. 가능한 비영점 회전이 1,000개 미만일 때 복원 추출한 1,000회는 서로 다른 1,000개 귀무가 아니다. 가능한 오프셋 전수 순위와 최소 분해능을 보고하는 편이 명확하다. 스케줄 행을 회전하면 특히 불규칙한 합집합 일정에서 시간가중 노출과 가격 드리프트 회전율이 바뀔 수 있다. 타이밍 효과 분리의 가정을 명시하고, 프로젝트가 요구하는 무작위 진입 200회와 2018년 SPY 상대평가의 적용·판정 방식을 명시해야 한다. 유효하지 않은 p값과 유효 가설 수 7 미충족 시 중단 조건도 고정해야 한다.

4. **M4 · 사전등록 시점과 관문 정의가 구분되어야 한다.** 8개 주요 수치 조건은 H8에서 가져왔고 현재 스냅샷의 비교 연산과 일치한다. 두 EW 조합은 독립 홀드아웃 전에는 고정할 수 있으나 초안 자체가 N1 결과를 선택 근거로 든다. M231을 N1 실행 전에 확정했다는 주장에는 독립적인 선행 타임스탬프가 확인되지 않았다. 현 Git 이력에서는 분석과 초안이 같은 커밋에 있다. N1 TRAIN 선택과 향후 홀드아웃 동결의 날짜를 명확히 구분해야 한다. 관문 7의 최우수 연도 후보는 코드상 200세션 이상이 우선이고, 적격 연도가 없을 때 부분 연도까지 후보가 된다. 문서에 동률 처리, 부분 연도 취급, 최상 연도 제외 후 수익률 연결을 명시해야 한다.

5. **M5 · 주 엔진은 일치하며 비교·진단 체결 모델에 차이가 있다.** 주 평가와 TRAIN은 같은 `lane_t_us_etf.simulate` 및 `SCENARIOS`를 쓴다. 기본 10bp·다음 시가, 스트레스 20bp 및 지연 다음다음 시가, 마지막 세션 시가 청산을 확인했다. 하지만 `us_roster_runner.py:504–522`의 60/40과 `us_roster_v2_runner.py:688–714` 비상계는 달력 월간과 달리 21세션 간격이다. 비상계는 첫 체결일에 슬리브의 첫 매수 비용 및 시가→종가 수익이 들어간 NAV 비율을 건너뛰고, 월간 리밸런싱에도 시가가 아닌 일별 NAV 비율을 사용한다. 따라서 문서의 ‘개별 수수료 전부’와 ‘보수적’은 입증되지 않았다. 비상계는 관문 밖 진단이지만 비교 기준 60/40은 관문에 직접 영향을 준다.

6. **M6 · 돌연변이 시험의 검출 범위가 제한된다.** 아래 실험에서 기본 인과성·8개 관문 시험 2/2 통과. FRED 2→0 지연은 인과성 시험이 검출했다. DX 부호 반전은 169개 목표 행을 바꾸었지만 인과성 시험을 통과했다. 0비용은 B01X NAV를 최대 1.0555171823 바꾸었지만 인과성·관문 단위시험을 통과했다. 인과성 테스트의 목적상 해당 두 변형을 구분할 독립 기대값 시험이 필요하다. 기존 `test_1`은 고정 참조 수치 비교를 포함하므로 두 변형을 잡을 수 있는 구조다. 전체 TRAIN 로더가 필요한 `test_1`의 돌연변이 결과는 확인 안 됨. 합성 홀드아웃 통합시험은 30회 귀무와 2023년 말 종료를 허용하므로 운영 해시·정해진 종료일·1,000회·1회 소비를 증명하지 않는다.

## MINOR

1. **m1 · LOWDUR 수식 표기 누락.** 사전등록 표의 분모에 구현의 `sqrt(315)`가 빠졌다. `us_roster_runner.py:417–427`의 정규화를 표와 기계 판독 명세에 적어야 한다.
2. **m2 · 경로·오류 시험 보강.** 정적 경로 검증은 정확한 환경변수, 루트 밖 절대경로 및 `..`, 기존 하위 심볼릭링크를 거부하고 파일 끝에서도 `O_NOFOLLOW`를 건다. 상위 디렉터리가 검사와 열기 사이에 교체되는 경우까지 같은 경계를 보장하지 않는다. 토큰·모든 입력·출력의 경로를 동일 기준으로 검증하고, 승인 실패를 구분 가능한 오류로 정규화할 필요가 있다. 읽기 전에 거부하는지를 확인하는 테스트에는 실데이터 대신 감시 객체를 사용한다.

## 독립 TRAIN 재계산

동결 입력 검증과 가격 정렬만 공용 로더에서 가져왔다. 두 신호는 NumPy 슬라이스로 별도 계산하고, 매수·리밸런싱의 매매대금 방정식은 이분법으로 풀었다. 기준 엔진은 고정점 반복을 쓴다. 두 슬리브의 목표 배열은 완전히 일치했고, 3,510세션의 경로를 시작 전 현금과 마지막 시가 청산까지 비교했다.

| 슬리브 | 시나리오 | 독립 최종 NAV | 일별 최대 절대차 vs 동결 엔진 |
|---|---|---:|---:|
| B01X_18 | 기본 | 4.662112194336213 | 2.81e-13 |
| B01X_18 | 비용 2배 | 3.827200344198052 | 2.18e-13 |
| B01X_18 | 1봉 지연 | 4.545176321959334 | 2.52e-13 |
| LOWDUR_315 | 기본 | 5.012142127341169 | 1.16e-13 |
| LOWDUR_315 | 비용 2배 | 4.821917449704037 | 9.06e-14 |
| LOWDUR_315 | 1봉 지연 | 4.850846998332568 | 1.15e-13 |

동결 엔진과 `simulate_fast`의 최대 일별 차이는 6개 경로 모두 8.89e-16 이하였다. M1·M2 실자료 및 전체 N1 패리티는 B1의 입력 경계 때문에 확인 안 됨. B01X와 LOWDUR를 선택한 이유는 두 전략이 해시 고정 ETF 입력만으로 재현 가능하기 때문이다.

## 재현 명령

다음은 해시 고정 TRAIN ETF 1개 입력과 메모리 합성 FRED/COT만 사용한다. 전체 테스트의 클래스 초기화를 생략하고 지정된 메서드 두 개를 직접 실행한다. 코드 돌연변이는 메모리에서만 적용한다. 토큰 파일이나 홀드아웃 번들을 열지 않는다.

```bash
cd /home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data
export PYTHONDONTWRITEBYTECODE=1
export TMPDIR=/home/noroot/CODE/Coin_Trade/trading_data
export XDG_CACHE_HOME=/home/noroot/CODE/Coin_Trade/trading_data/cache
.venv/bin/python -B - <<'PY'
import sys, unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
sys.path.insert(0,"scratchpad/strategy_bt/harness")
import test_n1_us_roster_v2_runner as T
R=T.R
o,c,*_=R.H8.load_train_panel()
assert c.index.max()==pd.Timestamp("2018-10-26")
def nav(o,c,days,weights,fee,lag):
    orders=dict(zip(days+lag,weights))
    out=np.ones(len(c))
    shares=np.zeros(c.shape[1])
    for t in range(min(orders),len(c)-1):
        if t in orders:
            w=orders[t]
            old=shares*o[t]
            lo,hi=0.,old.sum() if old.any() else 1.
            capital=hi
            for _ in range(52):
                mid=(lo+hi)/2
                if mid+fee*np.abs(mid*w-old).sum()>capital:
                    hi=mid
                else:
                    lo=mid
            shares=((lo+hi)/2)*w/o[t]
        out[t]=(shares*c[t]).sum()
    out[-1]=(shares*o[-1]).sum()*(1-fee)
    return out
a,b=o.to_numpy(),c.to_numpy()
def alloc(**weights):
    return [weights.get(sym,0.) for sym in c.columns]
for name in ("B01X_18","LOWDUR_315"):
    days=np.arange(253 if name=="B01X_18" else 385,len(c)-2,5 if name=="B01X_18" else 10)
    w=[]
    spy=c.SPY.to_numpy()
    credit=np.log(c.LQD.to_numpy()/c.IEF.to_numpy())
    for d in days:
        if name=="B01X_18":
            r=spy[d-125:d+1]/spy[d-126:d]-1
            z=r[-15:].std(ddof=1)/r.std(ddof=1)
            w.append(alloc(IEF=.4,TLT=.4,GLD=.2) if z>=1.15 else alloc(SPY=.6,QQQ=.4) if z<=1/1.15 else alloc(SPY=.5,IEF=.3,GLD=.2))
        else:
            z=(credit[d]-credit[d-315])/(np.diff(credit[d-63:d+1]).std(ddof=1)*np.sqrt(315))
            w.append(alloc(SPY=.6,QQQ=.4) if z>=.30 else alloc(IEF=.8,GLD=.2) if z<=-.30 else alloc(SPY=.6,IEF=.3,GLD=.1))
    wt=np.array(w)
    targets=getattr(R.H8,"targets_"+name.lower())(c,days)
    assert np.array_equal(wt,targets)
    for fee,lag in ((.001,1),(.002,1),(.001,2)):
        got=nav(a,b,days,wt,fee,lag)
        ref=R.L.simulate(a,b,days,targets,fee,lag)[0]
        fast=R.M.simulate_fast(a,b,days,targets,fee,lag)[0]
        err=np.max(np.abs(got-ref))
        print(name,len(c),len(days),fee,lag,got[-1],err,np.max(np.abs(ref-fast)),flush=True)
        assert err<1e-10
dates=c.index
fred=pd.DataFrame({"T10YIE":2+np.sin(np.arange(len(c))/20),"DFII10":1+np.cos(np.arange(len(c))/30)},index=dates)
weekly=pd.date_range("2001-01-02","2018-10-23",freq="W-TUE")
cot={k:pd.DataFrame({"as_of_date":weekly,"release_date":weekly+pd.Timedelta(days=3),"spec_net":np.sin(np.arange(len(weekly))/7+i)}) for i,k in enumerate(R.COT_REQUIRED_CONTRACTS)}
C=T.TestN1UsRosterV2Runner
t4="test_4_strict_causality_all_seven_roster_items_etf_fred_cot"
t7="test_7_gate_falsifiability_every_single_gate"
def check(method):
    result=unittest.TestResult()
    C(method).run(result)
    print(method,result.testsRun,len(result.failures),len(result.errors),flush=True)
    if result.errors:
        print(result.errors[0][1])
    return bool(result.failures),bool(result.errors)
with patch.object(C,"setUpClass",lambda:None),patch.object(R,"load_train_inputs",return_value=(o,c,fred,cot,{},{})):
    assert check(t4)==(False,False)
    assert check(t7)==(False,False)
    with patch.object(R,"FRED_PIT_LAG_SESSIONS",0):
        assert check(t4)==(True,False)
    orig=R.targets_m231_13
    def sign(cot,*args,**kw):
        changed=dict(cot)
        changed["DX"]=cot["DX"].assign(spec_net=-cot["DX"].spec_net)
        return orig(changed,*args,**kw)
    with patch.object(R,"targets_m231_13",sign):
        assert check(t4)==(False,False)
    original=R.L.simulate
    def free(o,c,d,w,fee,lag):
        return original(o,c,d,w,0.,lag)
    with patch.object(R.L,"simulate",free):
        assert check(t4)==(False,False)
        assert check(t7)==(False,False)

d=np.arange(253,len(c)-2,5)
w=R.H8.targets_b01x_18(c,d)
normal=R.L.simulate(a,b,d,w,.001,1)[0]
free=R.L.simulate(a,b,d,w,0.,1)[0]
print("zero_fee_max_NAV_difference",np.max(np.abs(normal-free)))
schedules,_=R.build_roster_v2_schedules(c,fred,cot,"train")
d,w=schedules["M231_13"]
bad=sign(cot,dates,d,R.TRAIN_CUTOFF)
print("DX sign target rows changed",np.count_nonzero(np.any(w!=bad,axis=1)))

PY
```

운영 승인과 데이터 경계는 다음 소스 범위에서 정적으로 대조했다. 이 명령은 코드만 읽는다.

```bash
cd /home/noroot/CODE/Coin_Trade
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data
cd scratchpad/strategy_bt/harness
sed -n '222,345p;407,453p;823,947p' us_roster_v2_runner.py
sed -n '72,162p;180,185p' m1_data.py
sed -n '68,156p;251,271p' m2_cot_data.py
sed -n '125,162p;336,383p' ../aws_sprint/lane_t_us_etf.py
sha256sum us_roster_v2_runner.py h8_roster_metrics.py us_roster_runner.py \
  ../aws_sprint/lane_t_us_etf.py m1_data.py m2_cot_data.py
```
