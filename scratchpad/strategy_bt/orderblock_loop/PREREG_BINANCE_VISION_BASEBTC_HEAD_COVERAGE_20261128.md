# 사전등록 — Binance Vision BASEBTC 고정 2018·2022 ZIP/checksum HEAD coverage

작성일: 2026-11-28 (Asia/Seoul)
상태: **단일 공식 URL HEAD probe 후, coverage 조회 전에 고정. 전략 테스트가 아니다.**

## 목적

기존 Binance Spot BASEBTC 사전등록의 고정 CMC 2018 상위 30자산 목록에서 BTC benchmark 제외 29개 pair의 2018·2022 월별 `1h` ZIP 및 sibling checksum key 존재를, 공식 README가 지원하는 개별 URL 경로를 이용해 metadata-only `HEAD`로 확인한다.

## 데이터 권리와 수단

- 개인 비생산 전략 연구·과거 백테스트 목적은 2026-08-26 Vision Dataset Terms v1.0 제4.1조에 명시된 허용 용도다. 무료 데이터 접근은 제2.3조, source constraints는 제7조에 따른다. 근거는 [개인 연구 사용권 보고서](REPORT_BINANCE_VISION_PERSONAL_RESEARCH_TERMS_20261128.md)에 고정했다.
- 읽을 수 있는 출처·경로는 공식 `https://data.binance.vision/` HTTPS file URLs뿐이다. 공식 저장소가 안내하는 URL 규칙을 사용한다. S3 직접 listing, `data-api` 등 다른 endpoint, mirror, VPN/proxy, 인증·속도 제한 우회는 금지한다.
- 각 요청은 공개 URL에 대한 HEAD만 보낸다. 응답 body를 받지 않으며, API key·계정·쿠키·별도 인증을 사용하지 않는다.

## 고정 코호트·대상

- 고정 pair 순서는 아래 29개다. 자산 정체성·alias는 [BASEBTC parent preregistration](PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md)을 따른다.
- `XRPBTC, ETHBTC, BCHBTC, ADABTC, LTCBTC, IOTABTC, XEMBTC, XLMBTC, DASHBTC, XMRBTC, NEOBTC, EOSBTC, BTGBTC, QTUMBTC, NANOBTC, TRXBTC, ETCBTC, LSKBTC, BCCBTC, ICXBTC, XVGBTC, BTSBTC, OMGBTC, ZECBTC, ARDRBTC, STRATBTC, PPTBTC, USDTBTC, WAVESBTC`.
- BTC benchmark는 분모에서 제외한다. BCC identity는 기존 preregistration대로 미확인 실패로 고정한다. 기존 source pass line은 29개 중 최소 25개 identity-confirmed 자산 각각에 대해 2018·2022 두 해 모두 ZIP 12/12 및 checksum 12/12다.
- 각 symbol/year/month의 정확한 ZIP 이름은 `<PAIR>-1h-<YYYY>-<MM>.zip`, checksum 이름은 `<PAIR>-1h-<YYYY>-<MM>.zip.CHECKSUM`이다.

## 고정 조회 알고리즘

1. 이전 [단일 XRPBTC HEAD probe](REPORT_BINANCE_VISION_SINGLE_OBJECT_HEAD_PROBE_20261128.md)의 2018-01 ZIP HTTP 200을 그대로 재사용한다. 그 URL은 다시 요청하지 않는다. 해당 월 checksum URL은 한 번 조회한다.
2. 코호트 순서대로 pair를 처리한다. 각 pair에 대해 2018년 1–12월, 이어서 2022년 1–12월 순서로 월별 ZIP과 checksum URL을 각각 한 번 요청한다.
3. 성공한 `200`을 해당 key의 존재로 표시한다. 월별 ZIP 또는 checksum 중 하나라도 `404`면 그 pair는 실패로 확정하고 해당 pair의 나머지 달 요청을 생략한 뒤 다음 pair로 넘어간다. 이는 12/12를 더는 달성할 수 없는 pair의 불필요한 요청을 막는다.
4. `BCCBTC`는 identity 미확정으로 분모상 실패 처리하고 네트워크 요청하지 않는다.
5. 25개 identity-confirmed pair가 각각 양 연도 12/12 ZIP+checksum을 달성하면 전체 조회를 멈추고 pass로 기록한다. 한 해라도 네 개의 identity-confirmed 실패 pair가 확정돼 25개 pass가 수학적으로 불가능해지면 조회를 멈추고 fail로 기록한다.
6. `403`, `405`, `3xx`, `429`, `5xx`, TLS/DNS/timeout, 비정상 또는 모호한 결과가 나오면 그 시점에서 전체 배치를 멈추고 아직 필요한 모든 값은 `unverified`로 둔다. 404만 해당 단일 key의 명시적 부재 증거로 처리한다.

## 접속 속도·저장 경로

- 요청은 한 개씩 순차 처리하고 요청 시작 간격은 최소 1.0초다. 동시성 1, 재시도 0이다. `429`, `5xx` 또는 응답 불명확성이 나오면 자동 backoff 후 재시도하지 않고 즉시 멈춘다.
- curl 전역 설정을 무시하고 결과 body를 `/dev/null`로 보낸다. 헤더 중 HTTP 상태와 content-type만 기록하며 cookies, cache, log, temp file을 만들지 않는다. 실제 실행 전에 명령과 경로를 다시 확인한다.
- 관련 실행은 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정한다. report 외 신규 파일·데이터는 만들지 않는다.

## 금지되는 판정

- HEAD coverage는 ZIP/checksum key 존재의 metadata 확인만 한다. ZIP 본문·checksum 본문·가격행·연속성·행 수·해시 검증은 입증하지 않는다.
- 이 조사만으로 전략 가설의 점수화, TRAIN/TEST 실행, ledger 기록, G 후보 승격을 하지 않는다.
- BASEBTC, 주기, cohort, 기간, 25/29 문턱을 완화하거나 다른 venue/quote 결과와 합치지 않는다.
