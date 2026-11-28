# 사전등록 — Binance Spot 고정 CMC 2018 상위 30자산 1h 객체 matrix

등록 시각: 2026-11-26
작업 유형: 성과를 보지 않는 공개 객체 메타데이터 조사. 가격/수익 분석, 전략 시험, 시도횟수 분모 변경이 아니다.

## 목적과 분리

현재 Binance USDⓈ-M 오더블록 결과는 현물과 다른 상품이며, Binance USDⓈ-M은 2018년에 존재하지 않았다. 이 사전등록은 별도 Binance Spot 자료 경로의 월별 캔들 객체만 조사한다. 결과를 기존 무기한계약 R 계열과 합치거나 기존 선물 성과의 대체 증거로 사용하지 않는다.

코호트는 CoinMarketCap 2018-01-01 historical snapshot 화면의 최초 30자산이다. 이전 `PREREG_GATE_SPOT_CMC201801_TOP30_OBJECT_MATRIX_20261126.md`에 기재된 순번·이름·티커 그대로 고정하며, 해당 파일의 rank 21–30 표기 한계를 유지한다. 가격, 시가총액 숫자, 이후 생존 또는 테스트 결과로 자산을 바꾸지 않는다. 원 출처: https://coinmarketcap.com/historical/20180101/

## 고정 Binance 시장기호 규칙

- 기초자산은 CMC 스냅샷의 자산 정체성으로 고정한다. 각 자산의 최초 기본 기호는 CMC ticker를 사용하고, quote는 USDT로 고정한다. pair 문자열은 `<Binance base symbol>USDT`다. 다른 quote pair, 역방향 pair, 다른 거래소, 유사 자산으로 대체하지 않는다.
- CMC `MIOTA`는 Binance가 2017-09-30 IOTA/BTC와 IOTA/ETH pair를 공식 개설한 공지를 근거로, exchange base `IOTA`로 미리 고정한다. 이 mapping은 객체 목록 확인 전에 정했다: https://www.binance.com/en/support/announcement/detail/115001827791
- CMC `BCC`는 snapshot상 BitConnect다. Binance의 BCC symbol이 가리키는 자산을 BitConnect라고 입증할 공식 역사자료를 이번 등록 전에 확보하지 못했다. BCH로 대체하지 않고 BCC 행을 `identity_unresolved`로 고정한다. 객체 주소가 응답하더라도 해당 자산의 커버리지로 계산하지 않는다.
- CMC `USDT`는 USDTUSDT self-pair가 없으므로 `no_instrument_under_fixed_quote`로 고정한다. BTCUSDT를 USDT 자산 가격으로 뒤집거나 다른 pair를 대리로 쓰지 않는다.
- 사전등록된 자산기호와 source identity가 불명확한 행은 결측으로 남긴다. 데이터를 조회한 뒤 alias·quote 우선순위·코호트를 변경하지 않는다.

## 측정할 객체와 통과 조건

- 각 요청 가능 기호의 Binance 공식 Spot 월별 klines `1h` 객체 directory에서 2018-01~2018-12와 2022-01~2022-12의 ZIP key 및 SHA-256 sidecar key 이름을 확인한다. 공식 index URL prefix 형식: `https://data.binance.vision/?prefix=data/spot/monthly/klines/<PAIR>/1h/`.
- 자산별 최대 관측치는 24개 가격 ZIP key(양 연도 12개월씩)와 24개 checksum key다. 각 월 ZIP과 같은 월 checksum 파일명이 모두 명시될 때 해당 월 key 쌍만 `listed`로 센다. index 접근 오류, 빈 응답, parsing 불확실성은 `unverified`로 남긴다. 검색·브라우저 요약에 파일이 나타나지 않은 경우 404 또는 부재로 간주하지 않는다.
- 단 하나의 코호트 합격 자산도 예외 없이 2018년 12/12와 2022년 12/12를 모두 갖고, identity를 확인할 수 있어야 한다. 전체 30자산 분모를 고정하며 unresolved/non-tradable 자산은 실패로 남긴다. 30/30을 충족하지 않으면 30자산 데이터 게이트는 닫힌다.
- 객체 존재는 캔들 행, checksum 값/파일 바이트, 완전성, 연속성, 당시 거래 가능 여부, 상폐·상장시점, 재사용권, 비용/체결 품질을 입증하지 않는다. 월 ZIP을 받거나 본문·행을 열지 않는다.

## 시도 및 안전 경계

- 이 작업은 고정된 30개 대상에 대한 한 번의 데이터-source screen이다. HTTP directory metadata만 확인하며 거래소 API, 계정, 키, 인증, 로그인, 캡차, 유료벽 우회는 사용하지 않는다.
- 원본 가격 행, 월 ZIP, checksum 본문, 2026-06-01 이후 가격, `TRAIN_TRIALS.csv` 행은 열지 않는다. ledger에는 쓰지 않는다.
- 파일·임시자료는 Coin_Trade 내부만 사용한다. 모든 명령에서 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정한다. 폐기 경로는 접근하거나 조회하지 않는다.
- 사전등록 이후 객체 목록을 보고 pair/quote/alias를 바꾸거나 누락을 대체하지 않는다. 네트워크 오류는 missing으로 바꾸지 않는다.

## 예상 판정

보고서는 각 고정 자산별 2018·2022 월 key 수, sidecar key 수, identity/quote 상태, 응답 미확인 항목을 보여준다. 30/30 object matrix가 통과하더라도 전략 실행 허가나 G 후보 승격은 아니다. 현물 전용의 별도 사전등록, 원본 checksum과 캔들 행 무결성, PIT 상장·상폐 범위, 거래 비용·실행, 2026-06-01 이전 봉인 OOS, 다중검정 보정과 나머지 G gate가 별도로 필요하다.

## 사전등록 보충 v1.1 — 공식 객체명과 요청 절차 (2026-11-26)

- Binance 공식 `binance-public-data` README의 예시와 downloader가 월간 Spot kline key 형식을 `{SYMBOL}-{INTERVAL}-{YYYY}-{MM}.zip`으로 명시한다. 따라서 매월 ZIP key는 예컨대 `BTCUSDT-1h-2018-01.zip`이다. 이전에 다른 파일명 템플릿을 사용한 네트워크 probe는 이 등록의 유효 관측치가 아니며, 부재·존재 어느 쪽의 증거로도 세지 않는다. 공식 README: https://github.com/binance/binance-public-data/blob/master/README.md
- checksum sidecar는 ZIP과 같은 경로의 `<ZIP filename>.CHECKSUM`이다. 등록된 단위는 ZIP key와 해당 sidecar key가 모두 보일 때만 월 1건이다. checksum 본문과 ZIP 본문은 계속 열지 않는다.
- 다음 메타데이터 확인은 고정 30자산·2018/2022·1h 범위만 대상으로 한다. 우선 공식 공개 index prefix에서 key 이름만 읽는다. index 열람이 제공되지 않으면 사전에 정한 key별 익명 HEAD 응답코드와 Content-Length만 기록한다. GET 본문을 받거나 ZIP/checksum 내용을 읽지 않는다. HTTP 응답을 못 받으면 `unverified` 그대로 둔다.
- 이 보충은 key 형식과 응답 필드만 명확히 하며 자산목록, quote/alias, 합격 기준, 총 30개 분모를 바꾸지 않는다. key 확인 결과를 보기 전에 기록했다.

## 사전등록 보충 v1.2 — 공식 bucket 목록 API fallback (2026-11-26)

- `data.binance.vision`은 Binance 공식 문서가 가리키는 공개 archive host다. web index parser가 URL을 거부할 경우, 동일 host/bucket의 익명 S3 ListObjectsV2 목록 요청을 메타데이터 fallback으로 허용한다: `https://s3.amazonaws.com/data.binance.vision/?list-type=2&prefix=<URL-encoded exact key prefix>`.
- 허용 응답 필드는 `Key`, `Size`, `LastModified`, pagination token뿐이다. XML list response만 처리한다. `Contents` 객체 URL에 GET/HEAD를 보내지 않으며 response body는 XML metadata 외로 추적하지 않는다. Prefix는 기존 사전고정 30 pair, `1h`, 2018 또는 2022 파일명 시작범위에 한정한다.
- bucket endpoint에서 인증·서명·계정·키를 요구하거나 접근에 실패하면 `unverified`로 남긴다. 다른 bucket, mirror, third-party dataset으로 바꾸지 않는다.
- 이번 fallback은 접근 endpoint만 보충한다. cohort, quote, success threshold, 시장 상품, 데이터 사용권, 전략 G 요건을 바꾸지 않는다.

## 사후 결과 메모 — 2026-11-26

- 고정 29개 technical pair × 24개월 × ZIP/checksum 두 key에 익명 HEAD 1,392건을 보냈다. 상태는 HTTP 200 860건, HTTP 404 532건이며 timeout/기타는 0건이다. 응답 본문은 읽지 않았다.
- 2018년 12/12 object-pair가 있는 것은 BTCUSDT, ETHUSDT, LTCUSDT, NEOUSDT 4개다. 2022년 12/12는 24개 technical pair다. 두 연도 모두 12/12인 것은 동일한 4개뿐이다.
- 전체 고정 30자산 분모 기준 30/30 합격선을 충족하지 못해 source gate는 불합격이다. `BCC` technical symbol의 identity unresolved와 `USDT` self-pair 미존재는 실패로 유지한다. 자산을 빼거나 바꾸지 않는다.
- 자산별 월별 key counts와 모든 제한은 `REPORT_BINANCE_SPOT_CMC201801_TOP30_1H_HEAD_MATRIX_20261126.md`에 보존했다. 이 메타데이터 결과는 Spot 전략 실행, 기존 UM 결과의 대체, G 통과를 허용하지 않는다.
