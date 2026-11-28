# 사전등록 — Gate Spot ADA_BTC 2018·2022 4h 원자료 콘텐츠 QA

등록 시점: 2026-11-26, 월 객체 metadata probe 완료 후
유형: 단일 pair의 source/data-integrity 진단. 전략 성과시험이 아니며 30자산 G 통과나 후보 증거로 세지 않는다.

## 가설 및 목적

Gate가 공식 안내에서 퀀트 backtest 자료로 제공한 ADA_BTC spot 4h 월별 캔들 파일에는 2018년과 2022년의 연간 시계열을 점검할 수 있는 유효·정렬된 OHLCV 행이 들어 있다. 목적은 데이터 형식·시간범위·봉 간격을 검증하는 것이다.

## 고정 입력

- 거래소/시장/pair/timeframe: Gate spot / `ADA_BTC` / 4h.
- 연도·월: 2018-01~2018-12, 2022-01~2022-12의 24개 파일만.
- 파일 URL: `https://download.gatedata.org/spot/candlesticks_4h/{YYYYMM}/ADA_BTC-{YYYYMM}.csv.gz`.
- 월별 HEAD 결과가 모두 HTTP 200인 고정 URL 집합을 그대로 쓴다. URL·pair·연도는 결과를 본 뒤 바꾸지 않는다.
- 가격 자료는 2018/2022 내부의 봉인 이전 날짜다. 2026-06-01 이후 행은 이 입력에 포함되지 않는다.

## 저장·권리 범위

Gate의 공식 2021 archive announcement는 과거 데이터를 퀀트 전략 backtest를 돕기 위해 다운로드 가능하게 했다고 밝힌다. 이번 작업은 사용자 본인의 비상업·비공개 전략 연구와 원자료 QA에만 한정하고, 재배포·공개·상업 이용은 하지 않는다. 약관의 최종 법적 해석은 하지 않으며, 공식 archive의 이 목적 문구가 적용되지 않는다는 증거가 나오면 사용을 중단한다.

모든 원본·중간 파일은 `/Users/user/CODE/Coin_Trade/trading_data/external/crypto/gate/spot_ada_btc_4h_2018_2022_qa/`에 저장한다. 실행마다 정확한 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정한다. 데이터 파일이 Git 추적 대상이 아닌지 다운로드 전 확인한다. 작업 전 디스크 여유는 47GiB였고, 작업 후 40GiB 미만이면 즉시 중단한다.

## 사전 고정 검증 항목과 실패 기준

각 파일에 대해 HTTP 성공, 압축 무결성, CSV schema, row count, 첫·마지막 timestamp, 중복/역순 timestamp, 중복 월 경계, 고가·저가의 OHLC 관계, 4h 간격 누락을 측정한다. 본문 가격·수익률·전략 신호는 보고서에 표시하지 않는다.

- 요청 실패, 압축/CSV 손상, 필수 OHLCV 열 부재, 잘못된 날짜 또는 timestamp 중복은 해당 월의 QA 실패다.
- 4시간 cadence에서 간격이 4시간보다 긴 경우는 빠진 봉으로 계수한다. 공백을 임의 보간하지 않는다. 모든 결측은 원자료 검토 결과에 따라 설명되기 전까지 데이터 연속성 미통과로 분류한다.
- 전체 24개 월 성공은 ADA_BTC 한 pair의 두 해 파일 존재 및 형식 검증일 뿐이다. 30개 고정 코호트, 과거 상장/폐지, 종결대가, 로컬 보관 권리의 완전한 입증이 아니며 전략 G에 통과하지 않는다.
- 원본압축 파일은 sha256으로 고정하고, QA 요약과 manifest는 canonical data directory에만 둔다. 연구 요약은 `REPORT_GATEIO_SPOT_2018_BACKTEST_SOURCE_LEAD_20261126.md`에 추가한다.

## 금지 범위

다른 symbol·연도 조회, 새 파라미터 탐색, 비용·전략 최적화, 2026-06-01 이후 자료 접근, API/계정/key 생성, 장부 접근, public sharing, 저장소 밖 파일 생성은 이 QA의 범위가 아니다.
