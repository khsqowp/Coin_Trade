# US-JOINTDECLINE-V1 — 주식 ETF 동반 하락 집중과 주식·중기 국채 전환

**초안 · 분모 +0 · 가격 미열람 · codex3 미승인**

중복 점검. 고정 SPY/IWM 일별 하락 동행의 초과 빈도를 사용한다. PAIRMR의 스프레드 역전, ONID의 주야 수익 분해, CAL의 달력, XSRANK의 종목 순위, VOLSTATE의 개별 변동성/현금, XTREND의 가격 추세, HEDGECONVEX의 SPY 방향 조건부 TLT 평균수익, GOLDVOLUME의 상대 거래량, LQD/IEF 신용 가격비 및 VIX 후보를 쓰지 않는다. 연구 인덱스 Gen02/Gen11의 시장 폭·장기 방향과 달리 동일 창 내 개별 하락 기저 빈도를 차감한 동시성만 거래한다. 방향 신호와 구별하기 위해 두 개별 하락 빈도와 동시 빈도를 함께 요약한다.

## 가설과 입력

개별 하락 빈도로 설명되는 수준을 넘는 대형주·소형주 동반 하락은 위험 회피가 이어질 때 나타난다는 가설이다. 이 경우 SPY에서 IEF로 전액 전환한다. 특정 주식 수익률 방향과 무관한 효과를 입증하는 인과검정은 아니다. 반증 관문은 같은 노출·거래비용을 갖는 날짜 재배치와 비용 후 SPY 대조에 우위가 없는 경우다.

승인된 단일 TRAIN 파생 cache/orderblock/train_split/2018-10-26/us_design_etf.parquet, SHA-256 3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2, 51,226행. 같은 열린 파일에서 해시 확인 후 날짜·티커를 먼저 읽고 2018-10-26 초과 시 가격은 디코딩하지 않는다. SPY 전체 6,485 세션과 XNYS 4.13.4를 대조한다(Q8 STATUS 12-02 14:38:02). 공통 시작 2002-07-30부터 SPY/IWM/IEF의 날짜별 원시 open/close 유한 양수, 거래일별 한 행, 분배금 유한 음이 아닌 값(파생의 분배금 결측은 무분배 규약), 자본분배 0 및 분할 0/1(이 구간 사건 없음)을 실행 전에 검사하고 위반은 전체 9셀 미판정이다. 파생 분배 완전성 및 생존·미사용군 확인 범위는 TRAIN_ONLY_NOT_G. XNYS는 실제 세션 격자에만 사용한다. 실데이터 경로는 고정 파일만 허용하고 TEST·BTC·원본 입력은 받지 않는다.

## 신호·주문·회계

공통 시작을 인덱스 0으로 둔다. SPY/IWM에 대해 t일 분배금 D를 포함한 종가 수익의 부호를 원시 C[t]+D[t]<C[t−1]로 결정한다. 각각 0/1 A,B. t를 포함한 W개 세션에서 a=sum(A), b=sum(B), j=sum(A×B), 점수 (W×j−a×b)/W². W=[5,9,13], q=[.02,.04,.06], W 우선 오름차순 ID 01..09. 정수 백분율 q=[2,4,6]과 100×(W×j−a×b)>q×W²로 비교한다. 엄격 초과만 IEF, 나머지는 SPY다. 첫 수익일 1, 첫 신호 W, 평가 첫 시가 i=15. 보고용 빈도는 실거래 경로를 결정한 창들의 a/W, b/W, j/W 평균이다.

기본 경로 i=15..L−1 주문 목표는 i−1 종가, 마지막 L(2018-10-26)은 시가 청산만 한다. 첫 진입과 목표가 바뀔 때 전량 MOO 모형, 시가는 체결가 환산에만 쓴다. 지연은 i−2 종가 목표를 같은 기간에 적용한다. 2배 비용은 별도 기본 주문 경로다. 사전 QA 실패 또는 워밍업 후 SIG_SKIP이면 전체 평가 중단·전 셀 미판정, 대기 주문 없음, 확정 청산을 포함해 부분 성과를 폐기한다. 실제·모의 경로가 산술 오류나 마지막 시가 청산 실패이면 해당 경로 미판정이다.

배당락일 환산은 전방 C*[0]=1, O*[i]=C*[i−1]×(O[i]+D[i])/C[i−1], C*[i]=O*[i]×C[i]/O[i]인 로컬 어댑터 계약을 쓴다. O*는 당일 종가에서 역산하지 않으며 주문 선택에는 사용하지 않는다. 귀속은 배당락 시가 포지션을 경계로, 이전 종가 보유자에게 귀속하는 총수익 지수 관례를 쓴다. 입력 업체 수정/분배 누락 가능성은 보고한다. 진입 자본 E, 진입 지수 P, 편도 c=0.001(2배 0.002). 청산 수익 O*/P−1−2c, 청산 자본 E×(1+수익), 전환 재진입은 이 자본으로 한다. 종가 NAV=E×(C*/P−c), 첫 시가 직전 NAV=1, 마지막은 청산 자본. 동일 시가 전환 양쪽 비용 반영. NAV 비양수·비유한은 경로 미판정. 벤치마크는 동일 경계 SPY 단일 보유, 기본 비용 적용.

## 귀무와 승자

귀무 둘 모두 누적 순수익의 선형 보간 95백분위를 엄격 초과해야 한다. 각 설정×귀무별 Python random.Random(20261204) 초기화. 실제 기본 i=15..L−1 목표의 전체 튜플을 비교한다. 무작위 진입은 각 자산의 연속구간 길이 목록을 독립 균등 셔플해 실제 첫 자산부터 번갈아 이어붙인다. 매 시도 원본 길이 목록의 사본을 SPY, IEF 순서로 셔플한다. 순환이동은 오른쪽 20..N−20 정수 오프셋을 균등 셔플하고 앞에서부터 한 번씩 사용한다. N은 목표 배열 길이다. 가설의 시점 효과만 남기기 위해 모든 귀무는 같은 엔진으로 재체결하고, 절단점이 바뀌어 자산별 완료 왕복 수 또는 비용 매수·매도 부과 횟수 중 하나라도 달라지면 거부한다. 양 귀무에서 자산별 보유 세션 수·최대 동시 포지션도 실제와 정확히 일치해야 한다. 달러 비용은 자본 규모에 따라 달라지며 이 검정에서 동일한 것은 bp와 부과 횟수다. 원본·이미 평가한 튜플·미판정·보존 불일치는 모두 시도 수에 넣고 유효 수에서는 제외한다. 무작위 유효 200/최대 400, 순환이동 유효 1000/최대 2000 또는 오프셋 소진 중 먼저 도달한 시점에 끝낸다. 유효 수 미달은 귀무 미판정. 조건부 경험 꼬리 순위 (1+초과 또는 동률 수)/(1+유효 수)는 설명용이며 이 해상도로 누적 Bonferroni를 입증하지 못한다.

기본 경로 9개 모두 유한 순수익일 때 전체를 기본 순수익 내림차순, ID 오름차순으로 정렬해 한 셀을 고른다. 기본 경로 하나라도 미판정이면 가족 승자 없음. 지표·스트레스·귀무 미판정은 해당 관문만 실패한다. 이 셀이 미판정/미달/가장자리면 승격 없음, 다음 순위로 교체하지 않는다. 중앙의 직교 이웃 4개 중 3개가 승자 수익의 절반 이상이어야 한다. 개별 지표나 귀무의 미판정은 이웃의 유효 기본수익 비교에 영향이 없다.

승자 관문은 완료 200건 이상, PF≥1.30, 평균 완료 순수익≥30bp, 양·음수 거래 모두 존재, 같은 완료 표본의 Wilson 95% 하한(0은 비승)>평균손실/(평균손실+평균이익), 평균 총노출≥80%, SPY 기본비용 누적 이상과 MDD 미만, 2008/2018 각 SPY 이상, 최대 단일 연도 양의 NAV 변화/전체 순이익<50%, 비용 2배·1봉 지연 각각 누적 순수익>0, 양 귀무 통과다. Wilson은 서술용 G 미승인 통계이고 중첩 보유 없음에도 거래의 시계열 독립을 단정하지 않는다. 수익 집중 분모가 0 이하인 경우 및 Sharpe(표본 표준편차 0) 등 개별 계산 불가는 미판정으로 보고한다. Sharpe와 상관은 보고 지표다. 일간 수익률 NAV[t]/NAV[t−1]−1을 마지막 시가 포함 세션 날짜에 귀속하고 부분 연도 및 반기별 수익은 일간 복리, 이익 집중 금액은 해당 구간 말과 시작 직전 NAV의 차이. CAGR 지수 252/평가 세션수, Sharpe 무위험 0·표본 표준편차·sqrt(252), MDD는 최초 NAV 포함 고점 대비 최대 양의 손실. 2018은 10-26까지, 2022 미판정. 적격 독립 비교 후보가 없으면 후보 간 상관 미판정. 거래 수와 귀무 유효 수의 충족은 가설 검증 전 확인 안 됨.

분모는 기존 잠정 N=6218(레인 A 2라운드 보고 기준, 역사 중복 대사 확인 안 됨). 현재 +0, 고정 또는 독립 사전검토 반려 시 9개 설정 각각 1회 가산, 고정 후 코드 반려·실행 중단·미판정과 장부 편입으로 재가산 없음. 효과가 나타나도 TRAIN_ONLY_NOT_G 및 codex3 미승인, 동결 후보 제출·TEST·포워드 없음. 고정 뒤 합성은 미래 정보 변경 불변, 시가 전환, 지연, SIG_SKIP/실패, 컷오프·입력 경로, 귀무 동일성/절단/유효 부족, 비용/벤치마크 및 선택을 검증한다. 고정본과 실행 의존 코드 묶음 해시로 독립 검토 후 독점 마커·잠금 장부를 거쳐 TRAIN 1회만 수행한다.

```prereg-json
{
  "FILL": {
    "signal": "close_t",
    "fill": "open_t+1",
    "open_use": "price_only",
    "accounting_only": true,
    "delay_fill": "open_t+2"
  },
  "SIG_SKIP": {
    "missing": "invalidate_cell",
    "pending": "discard_path",
    "mandatory_exit": "discard_path",
    "warmup": "exclude"
  },
  "NULL_VALID": {
    "rng": "random.Random",
    "duplicates": "reject",
    "identity": "reject",
    "invalid": "reject_and_count_attempt",
    "shortfall": "unscored",
    "statistic": "net_total_return",
    "percentile": "linear_p95_strict"
  },
  "NULL_MATCH": {
    "scope": "realized_after_execution",
    "completed": "exact_by_asset",
    "charged_legs": "exact_by_asset",
    "holding_days": "exact_by_asset",
    "max_positions": "exact",
    "boundary": "reject_mismatch"
  },
  "WINNER": {
    "base_unscored": "no_family_winner",
    "metric_unscored": "fail_winner_gate_only",
    "null_unscored": "fail_winner_gate_only",
    "rank": "net_total_return_then_id",
    "order": "rank_then_gate_no_fallback",
    "edge": "reject",
    "neighbor_unscored": "fail_neighbor"
  },
  "SAMPLE": {
    "end_fail": "invalidate_path",
    "trade_sample": "completed_only",
    "wilson_sample": "same_as_break_even",
    "period": "daily_nav_chain"
  },
  "COUNT": {
    "draft": 0,
    "rejected": "all_settings",
    "frozen": "all_settings",
    "runtime_unscored": "all_settings",
    "dedup": "family_setting_id"
  },
  "INPUT": {
    "cutoff": "2018-10-26",
    "calendar": "XNYS 4.13.4",
    "schedule": "none_or_as_published",
    "failure": "invalidate_all",
    "universe_claim": "train_only_not_g"
  },
  "mechanism": "Excess joint SPY/IWM down-day frequency predicts defensive IEF advantage",
  "overlap": "See duplicate check against named families and index Gen02/Gen11",
  "signal_formula": "100*(W*j-a*b)>q*W**2 at t close; W=5,9,13 and q=2,4,6",
  "calendar_evidence": "XNYS 4.13.4, Q8 2026-12-02; no scheduled-date signal",
  "qa_evidence": "Pinned approved TRAIN derivative, exact date grid and corporate-action QA",
  "scoring": "All base paths rank first; independent metric and null gates; no fallback",
  "null_construction": "Independent per-test RNG; alternate shuffled lengths or rotate entire target; compare realized counts and exposure",
  "cost_accounting": "10bp each realized side; forward total-return NAV and completed trades",
  "grid": [
    "US-JOINTDECLINE-V1-01",
    "US-JOINTDECLINE-V1-02",
    "US-JOINTDECLINE-V1-03",
    "US-JOINTDECLINE-V1-04",
    "US-JOINTDECLINE-V1-05",
    "US-JOINTDECLINE-V1-06",
    "US-JOINTDECLINE-V1-07",
    "US-JOINTDECLINE-V1-08",
    "US-JOINTDECLINE-V1-09"
  ],
  "settings": 9,
  "random_valid": 200,
  "random_cap": 400,
  "circular_valid": 1000,
  "circular_cap": 2000,
  "seed": 20261204,
  "entry_bp": 10,
  "exit_bp": 10,
  "min_exposure": 0.8
}
```
