# V41 사전등록: CR2 팩터 점-시점(PIT) 재검증 (TRAIN 전용)

- 날짜: 2026-12-24. 상태 목표: `TRAIN_ONLY_NOT_G`. 레지스트리 쓰기 없음. F9·스코어러 변경 없음. 커밋 없음.
- 대상: 레지스트리 id 321 (CR2, 18 팩터 x 2 주기 x long/neutral = 72 셀). 원 실행은 고정 54종 목록.
- 선행: V33 이 funding-2d, drawdown-2d 를 PIT 로 재검증(FAILS). 본 문서는 나머지 팩터를 같은 방식으로 본다.
- 금지: 2023-11-06 이후 데이터·행을 열거, 출력, 로드하지 않는다. 패널 최대 날짜를 assert 한다.

## 1. 데이터
- `trading_data/cache/v25_train/panel.pkl`: O, C, Q, F, FO (UM 일봉, 2020-01-01 ~ 2023-11-05, 237 열).
- `trading_data/cache/v26_train/C/panel.pkl`: `F[base]` 의 `High`(고가, 52주 팩터 전용), `member`(교차 대조용).
- 로딩과 체결 회계는 `scratchpad/strategy_bt/harness/V33_funding2d.py` 의 `load`, `pit_members`, `simulate`, `stats`, `btc_hold` 를 그대로 재사용.
- 두 패널과 v26 `member` 의 최대 날짜가 2023-11-05 임을 assert 한다.
- 고가 열은 v25 일자 격자에 맞춰 정렬하고 결측은 NaN 으로 둔다(0 으로 채우지 않음).

## 2. 팩터 셀 목록
- 실행 팩터 13개 (CR2 18개 중): mom07, mom14, mom28, rev03, low_vol, low_beta, liquidity, high52w, volume_surge, idio_vol, skew, max_day, downside.
- 제외 (이미 실행): funding, drawdown (V33).
- 제외 (입력 부재): basis(현물 가격), premium(프리미엄 지수), oi_change(미결제약정). 이 세 입력은 지정된 두 패널에 없다. 다른 데이터 파일을 새로 열지 않고 보류한다.
- 주기: 2일, 7일. 방향: long(상위 1/3 동일가중), neutral(상·하위 1/3 달러 중립, BTC 베타 중립, 총 노출 1).
- 셀 수: 13 x 2 x 2 = **52 셀**. Bonferroni 분모는 52.
- 점수 정의는 `CR2_factors.factors` 와 동일 (잔차화 `CR2_factors.residual`, 포트폴리오 `CR2_factors.portfolio`, 베타 28일, 변동성 21일, 유동성 21일 중앙값, 가용 규칙 동일).

## 3. 유니버스
- PIT: 신호일마다 최근 30일 거래대금 중앙값 상위 45개. BTCUSDT 제외. 제외 규칙은 `ROT_orderlevel.why_excluded`. 상폐 코인은 상장 기간 동안 포함.
- 가용: 종가 존재, 최근 7일 중 6일 이상 거래대금 존재, PIT 멤버.
- 고정 목록 비교는 이번 실행에서 하지 않는다.

## 4. 기간
- 신호 시작 2020-03-01. 체결일이 2023-11-05 이하인 신호만 사용.
- H1 = 2020-03-01 ~ 2021-12-31, H2 = 2022-01-01 ~ 2023-11-05 (수익 발생일 기준).

## 5. 체결과 비용
- 체결: 원래 방식 = 신호 t 종가, t+1 시가 체결 (fill 1d). 한 날 늦게 = t+2 시가 (fill 2d).
- 비용: 편도 6bp 와 12bp. 펀딩은 항상 포함(V33 `simulate` 회계: 보유 수량 x 시가 x 일별 펀딩, 결측 펀딩은 0).
- 시가 없는 종목은 그날 거래하지 않는다. 상폐는 마지막 종가로 강제 청산하고 수수료를 부과한다. 마지막 날 전량 청산.
- 시나리오 4개: (6bp, 1d) 기본, (12bp, 1d), (6bp, 2d), (12bp, 2d) 스트레스.

## 6. 벤치마크
- neutral 셀: 현금 0%.
- long 셀: BTCUSDT 보유 (UM). 전체는 첫 체결일 시가 매수, 마지막 종가 매도, 편도 수수료 양방향. H1, H2 도 같은 방식으로, 각 반분 첫 체결일 시가 기준. 체결 지연 시나리오는 그 지연을 반영한다.

## 7. 판정 규칙 (사전 고정)
- SCREEN (사용자 요청 기준): 4개 시나리오 모두에서 H1 과 H2 의 누적 순수익 > 0.
- PASS: SCREEN 이고, 기본 (6bp, 1d) 에서 전체 누적 > 벤치마크 전체, 그리고 H1·H2 각각 누적 > 같은 반분 벤치마크. 추가로 스트레스 (12bp, 2d) 에서 전체 샤프 > 0.
- BONF: 기본 시나리오의 일간 수익이 평균 > 0 인 단측 검정(정규 근사 p 값)이 p < 0.05 / 52 = 0.000962 를 만족.
- 어떤 셀도 `G` 가 아니다. 레지스트리와 F9 는 건드리지 않는다.

## 8. 무look-ahead (절단) 검사
- 절단 시점 TR = 2022-06-30. 입력 전체와 절단 입력으로 팩터 점수, 가용 마스크, PIT 멤버, long·neutral 가중치를 각각 계산.
- TR 이전 모든 행이 두 계산에서 정확히 같아야 PASS (NaN 위치 포함). 하나라도 다르면 FAIL.

## 9. 산출물
- 러너: `scratchpad/strategy_bt/harness/V41_cr2_pit.py`
- 결과 JSON: `trading_data/cache/v41_train/results.json`
- 보고: `docs/research/V41_RESULT.md`
