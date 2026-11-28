# 사전등록 — Kraken CMC 2018 상위 30 코호트 직접 USD 쌍 파일명 screen

작성일: 2026-11-28 (Asia/Seoul)
상태: **확인 전에 고정한 탐색용 데이터 경로 screen. 전략 테스트가 아니며 G pass가 아니다.**

## 목적

Binance BASEBTC coverage gate가 fail한 뒤, 이미 저장소 안에 있는 Kraken OHLCVT archive가 동일한 CMC 2018-01-01 상위 30 코호트에 충분한 직접 USD quote 쌍 이름을 제공하는지 한 번만 확인한다. 새 자료를 받거나 코호트·성과 기준을 변경하지 않는다.

## 고정 코호트와 pair 식별 규칙

- 부모 목록: [Binance BASEBTC 고정 코호트 preregistration](PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md). BTC benchmark를 뺀 29개 후보 이름과 순위를 그대로 사용한다.
- 사전 지정 alias: `BTC→XBT`, `MIOTA→IOTA`. 나머지는 CMC ticker 그대로다. `BCC`는 BitConnect identity가 미확정이므로 분모상 실패 처리한다.
- 해당 archive의 ZIP central-directory CSV filename에서 interval suffix를 제거한 pair stem을 사용한다. 직접 USD quote 규칙은 pair stem이 고정된 base alias 뒤에 정확히 `USD`로 끝나는 경우다. 예: `ADAUSD_60.csv`는 `ADAUSD`; `ADAXBT`, `ADAUSDT`, 금액 변환·추정 alias는 직접 USD pair로 세지 않는다.
- 파일명 존재만 확인한다. CSV 내용, 행·날짜·시작시각, 2018/2022 연속성은 읽거나 판정하지 않는다.

## 사전 고정 문턱과 중단 규칙

- Route lead 문턱: BTC benchmark 제외 고정 29개 중 identity-confirmed base에 해당하는 직접 USD pair 파일명이 최소 25개 있어야 다음 데이터 기간 검토 후보로 남긴다. `BCC`는 자동 실패이므로 최대 28개만 통과 가능하다.
- 25개 미만이면 Kraken 직접 USD route는 같은 고정 cohort의 대체 가격 입력 경로로 실패 처리하고, USDt나 BTC quote, 다른 exchange, 다른 CMC 날짜로 바꾸지 않는다.
- 25개 이상이어도 이는 source lead만 통과한다. 2018·2022 각 월별 자료의 실제 존재, 데이터 권리, 기준자산 대비 성과, 행 연속성 및 G gate는 후속 독립 preregistration 없이는 확인하지 않는다.

## 입력·저장 경계

- 기존 로컬 입력만 사용: `/Users/user/CODE/Coin_Trade/trading_data/external/crypto/kraken/ohlcvt_full_2026-09-30/Kraken_OHLCVT_Full.zip` 및 함께 저장된 manifest.
- ZIP central directory의 filename 목록만 검사한다. `ZipFile.open()`으로 market CSV member를 열지 않는다.
- 실행 전에 정확한 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정한다. 결과 보고서 외 새 파일은 만들지 않는다.
- 계정·키, API/HTTP 요청, 다운로드, decompression, 가격행, ledger, backtest, strategy test는 이 screen에서 금지한다.

## 근거와 한계

- Kraken official manifest는 archive product와 pair/file counts를 기술한다. 공식 support 문서는 모든 pair OHLCVT archive filenames를 안내한다.
- 이용권·데이터 보관 관련 해석과 18/29 BTC quote name screen은 [Kraken Time & Sales/OHLCVT report](REPORT_KRAKEN_TIMES_AND_SALES_ROUTE_20261128.md)에 분리 기록했다. 이 filename screen은 이용권에 관한 법률 판단이 아니다.
