# 사전등록 — Binance Vision 공식 파일 URL 단일 HEAD 동작 확인

작성일: 2026-11-28 (Asia/Seoul)
상태: **조회 전 고정. 전략 실험이 아니며 단일 기술 메타데이터 probe다.**

## 목적

Binance Public Data 저장소가 안내하는 공식 공개 파일 URL에 대해 요청 본문을 받지 않는 HTTP `HEAD` 한 번이 응답하는지 확인한다. 성공해도 고정 코호트 월별 coverage를 증명하지 않으며, 이는 다음 단계 방법 판정만 한다.

## 고정 probe

- 공식 출처: `https://data.binance.vision/` 및 그 아래 공식 `data/spot/monthly/klines/` 경로.
- 고정 pair: `XRPBTC` (기존 BASEBTC CMC 2018 코호트 순위 2).
- 고정 구간·간격: 2018-01, `1h`.
- URL: `https://data.binance.vision/data/spot/monthly/klines/XRPBTC/1h/XRPBTC-1h-2018-01.zip`.
- 허용 요청: HTTP `HEAD` 정확히 1회. `GET`, `Range GET`, checksum URL, 리다이렉트 대상의 별도 수동 요청, 다른 symbol/year/host 요청 금지.
- 저장: 응답 본문은 요청하지 않는다. 헤더와 상태코드만 콘솔에 출력하며 파일·캐시·쿠키·임시파일을 만들지 않는다.
- 네트워크 빈도: 한 번만 요청하고 재시도하지 않는다. 인증, 계정, 키, 비공식 endpoint, S3 직접목록, 프록시·VPN, 제한 우회는 금지한다.

## 고정 판정

- `200` 또는 `206`과 명시된 정상 헤더: 공식 archive URL이 HEAD를 받아들이는 것으로만 기록한다. ZIP object key의 실제 존재 여부, 완전성, 다운로드 권리 외 조건, 데이터 행은 별도로 검증되지 않는다.
- `404`: 이 단일 월별 object path에서만 부재 응답으로 기록한다. 다른 달·심볼을 추론하지 않는다.
- `403`, `405`, `3xx`를 자동 추적해야 하는 상태, 네트워크 오류, 응답 파싱 오류: `unverified`로 기록하고 즉시 중단한다.
- 어떤 결과도 25/29 코호트 기준이나 2018/2022 coverage gate를 통과시키지 않는다.

## 실행 사전조건 및 저장 경계

- 사용 목적은 Vision Dataset Terms v1.0 제4.1조에 명시된 개인 비생산 과거 백테스트 연구 범위로 한정한다. 약관 제4.2조의 실거래 독점 실행·상업 주문·제3자 신호는 금지한다.
- 관련 실행은 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정한다. 이 단일 HEAD probe는 로컬 파일을 만들지 않는다.
- 관련 파일·로그·후속 연구 기록은 `/Users/user/CODE/Coin_Trade/` 아래에만 둔다. 폐기 경로는 어떤 조회·I/O에도 사용하지 않는다.
- 현재 단계에서는 가격행, ZIP 본문, checksum 본문, 장부를 읽거나 쓰지 않는다.

## 결과 기록 양식

실행 뒤 별도 보고서에 UTC 시각, 요청 횟수(1 또는 0), HTTP 상태 또는 네트워크 오류 유형, 응답의 무해한 메타데이터, 경로 준수 여부를 적는다. URL의 고정값이나 판정 기준을 바꾸지 않는다.

## 근거

- Binance 공식 README는 공개 archive URL 구조와 `curl`/`wget` 다운로드 방법 및 sibling `.CHECKSUM` 파일을 안내한다: [binance/binance-public-data](https://github.com/binance/binance-public-data).
- 사용권 근거와 범위는 [REPORT_BINANCE_VISION_PERSONAL_RESEARCH_TERMS_20261128.md](REPORT_BINANCE_VISION_PERSONAL_RESEARCH_TERMS_20261128.md)에 기록했다.
- 부모 데이터 gate: [PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md](PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md). 이 probe는 그 코호트나 25/29 기준을 바꾸지 않는다.
