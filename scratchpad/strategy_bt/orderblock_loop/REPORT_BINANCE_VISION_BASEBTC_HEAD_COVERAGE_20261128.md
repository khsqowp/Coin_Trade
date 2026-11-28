# Binance Vision BASEBTC 고정 코호트 ZIP/checksum HEAD coverage 결과

실행일: 2026-11-28 (Asia/Seoul)
상태: **source gate FAIL; 전략 테스트 미실행.**

## 판정 요약

기존 25/29 기준은 달성 불가능해졌다. identity가 확인된 29개 후보 중 11개 pair에서만 두 해 12개월 ZIP/checksum URL이 전부 HTTP 200이었고, 4개 pair에서 고정 월별 ZIP의 HTTP 404를 관측했다. BCC는 사전등록된 identity 미확정 실패다. 나머지 13개 pair는 결과를 보지 않은 상태로 남겨 추가 요청 없이 중단했다. 가능한 최대 통과 수는 `11 + 13 = 24`, 기준은 25이므로 source gate는 fail이다.

## 사전등록된 검사 및 실행량

- 실행 규칙: [BASEBTC coverage HEAD 사전등록](PREREG_BINANCE_VISION_BASEBTC_HEAD_COVERAGE_20261128.md).
- 2018-01 `XRPBTC` ZIP의 선행 단일 probe HTTP 200을 재사용했고 URL을 중복 요청하지 않았다.
- 전체 고정 순서에서 수행한 신규 HTTP HEAD 요청: 575회. 앞선 sentinel probe 1회를 포함한 전체 고유 HEAD 실행 수: 576회.
- 요청은 순차 처리, 시작 간격 최소 1초, 재시도 0회, 응답 본문 저장 0건이다. 제한 우회·로그인·키·S3 direct listing·다른 host를 쓰지 않았다.
- `200`은 개별 ZIP/checksum key의 존재 증거로만 기록했다. checksum 본문, ZIP, 가격행은 열지 않았다.

## 결과

### 24개 ZIP/checksum key가 모두 200

`XRPBTC`, `ETHBTC`, `ADABTC`, `LTCBTC`, `IOTABTC`, `XLMBTC`, `DASHBTC`, `XMRBTC`, `NEOBTC`, `EOSBTC`, `QTUMBTC` — 총 11개.

### 월별 ZIP 404로 고정 pair 실패

- `BCHBTC`: 2018-01 ZIP 404.
- `XEMBTC`: 2018-01 ZIP 404.
- `BTGBTC`: 2022-11 ZIP 404.
- `NANOBTC`: 2018-01 ZIP 404.

404를 관측한 월의 checksum 및 해당 pair의 이후 월은 fail-fast preregistration에 따라 조회하지 않았다.

### 조회하지 않은 값

`TRXBTC`, `ETCBTC`, `LSKBTC`, `ICXBTC`, `XVGBTC`, `BTSBTC`, `OMGBTC`, `ZECBTC`, `ARDRBTC`, `STRATBTC`, `PPTBTC`, `USDTBTC`, `WAVESBTC`는 조회하지 않았다. BCC identity는 기존 preregistration대로 미확정 실패로 처리하고 URL을 요청하지 않았다.

## 이 결과가 입증하는 것과 입증하지 않는 것

- 이 endpoint에서는 단일 URL과 batch의 개별 파일 key에 대한 metadata-only HEAD 요청이 응답했다.
- 고정 BASEBTC 코호트의 공개 URL 이름만으로는 기존 source gate의 25/29 threshold에 도달할 수 없다.
- 11개 pair의 200 응답은 ZIP/checksum 파일 본문 무결성, 가격 행 연속성, point-in-time 상장·폐지 처리 또는 전략 성과를 증명하지 않는다.
- 이 fail은 해당 고정 quote·시장·코호트 preregistration에만 적용한다. 사후에 quote, 거래소, 코호트 또는 기간을 바꿔 이 결과를 합격으로 바꾸지 않는다.

## 저장·시험 기록

- 요청 결과는 콘솔에서 관찰했고 연구 보고서만 `/Users/user/CODE/Coin_Trade/`에 기록했다.
- 응답 본문·가격 데이터 파일 다운로드, API 키/계정 생성, ledger 읽기/쓰기, 백테스트, 전략 코드 테스트: 수행하지 않았다.
- 다음 연구는 새로운 독립 데이터·시장 정의의 사전등록과 열린 source gate 없이 시작하지 않는다.
