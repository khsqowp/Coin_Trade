# 사전등록 — Gate Spot ADA_BTC 2018 누락 4h 봉 원인 대사

등록 시점: 2026-11-26, 단일 pair candle QA 결과에서 2018년에 76개 4h slot 결손을 확인한 직후
유형: 관측된 candle gap을 거래 부재와 데이터 누락으로 분리하는 source-integrity 진단. 전략 성과시험·파라미터 선택이 아니다.

## 고정 질문 및 입력

2018년 ADA_BTC 4h 파일에서 누락된 모든 UTC 4시간 구간에 Gate 공식 `spot/deals` 원본 체결이 하나라도 존재하는가?

- Pair/기간: `ADA_BTC`, 2018-01-01 00:00:00 UTC 이상, 2019-01-01 00:00:00 UTC 미만.
- 결손대상: 앞서 고정 2018 `candlesticks_4h` 12개 파일의 timestamp 목록과 UTC 4시간 grid 차이에서 계산되는 모든 missing slot. 결과 화면에서 임의 표본을 고르지 않는다.
- 거래원천: Gate 공식 `spot/deals/YYYYMM/ADA_BTC-YYYYMM.csv.gz` 12개 월별 파일. 내용 비교는 deal timestamp만 사용하며 체결가격·수량·방향은 전략 판단에 쓰지 않고 출력하지 않는다.
- Cutoff는 2018년 전체 구간에 자동 적용되므로 2026-06-01 이후 자료 접근은 발생하지 않는다.

## 수행 절차 및 사전 고정 기준

1. 12개 deals 객체에 HEAD만 보내 `Content-Length`를 확인한다. 총 예상 다운로드가 250 MiB 이하면 진행하고, 이를 넘으면 중단 후 보고한다.
2. Gate의 공식 archive 목적은 퀀트 backtest data 제공이다. 이 처리는 사용자 본인의 비상업·비공개 연구용 무결성 확인으로 제한한다. 파일은 `/Users/user/CODE/Coin_Trade/trading_data/external/crypto/gate/spot_ada_btc_4h_2018_2022_qa/deals/` 아래에만 둔다. Git ignore와 디스크 여유 40 GiB 이상을 사전에 확인한다.
3. 다운로드 뒤 gzip·CSV 무결성을 확인하고 모든 deal timestamp를 2018년 대상 pair의 missing 4h slot에 대조한다. 원본 파일 SHA-256과 월별 레코드 수만 기록한다. 데이터 수치·가격을 표시하거나 다른 용도로 쓰지 않는다.
4. 대상 missing slot에 체결이 0건이면 `no recorded trade in interval`로, 1건 이상이면 `candle omission unexplained by no-trade`로 분류한다. 파일이 없거나 손상된 월은 원인 미확정으로 분류한다.
5. 누락이 무거래 구간으로 확인되어도 시간 연속성 게이트가 자동 통과하지 않는다. 전략에서 비거래 slot을 건너뛰는 의미와 fill semantics를 사전등록·검증하기 전에는 G 후보로 세지 않는다.

## 금지 범위

다른 pair·연도, 체결 가격/수량/side 기반의 전략 분석, 거래 비용·수익률 계산, 계정·key 생성, 외부 공개, API 호출, 장부 접근, 저장소 밖 파일 생성을 하지 않는다. 본문 비교를 넘어서는 자료 탐색은 새 사전등록이 필요하다.
