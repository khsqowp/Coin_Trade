# 사전등록 — Binance Spot 고정 CMC 2018 상위 30자산 BASEBTC 1h 객체 matrix

등록 시각: 2026-11-27
작업 유형: 성과를 보지 않는 공개 객체 메타데이터 조사. 가격·수익 분석, 전략 시험, ledger 기록이 아니다.

## 목적 및 독립성

기존 `BASEUSDT` 객체 matrix는 2018년/2022년 양쪽에서 12/12 월 key를 가진 자산이 4개뿐이었다. 이 결과를 quote 변경으로 보완하거나 기존 결과와 합치지 않는다. 본 등록은 같은 2018-01-01 CoinMarketCap snapshot의 고정 자산 정체성을 Binance Spot BTC quote에서 별도로 조사한다. Binance USDⓈ-M 무기한계약 결과와 다른 상품·통화단위이므로 서로 대체하거나 합산하지 않는다.

고정 코호트는 기존 `PREREG_GATE_SPOT_CMC201801_TOP30_OBJECT_MATRIX_20261126.md`의 순번·이름·CMC ticker 30개를 그대로 사용한다. 결과를 본 뒤 자산, alias, pair, quote, 기간을 바꾸지 않는다.

## 고정 pair 및 분모 규칙

| 순위 | CMC 자산 / ticker | Binance Spot base | 고정 pair | coverage 분모 처리 |
|---:|---|---|---|---|
| 1 | Bitcoin / BTC | BTC | BTC/BTC | BTC는 기준자산이므로 별도 benchmark 행; 29개 후보 분모에 포함하지 않음 |
| 2 | XRP / XRP | XRP | XRPBTC | 후보 |
| 3 | Ethereum / ETH | ETH | ETHBTC | 후보 |
| 4 | Bitcoin Cash / BCH | BCH | BCHBTC | 후보 |
| 5 | Cardano / ADA | ADA | ADABTC | 후보 |
| 6 | Litecoin / LTC | LTC | LTCBTC | 후보 |
| 7 | MIOTA / MIOTA | IOTA | IOTABTC | 후보; MIOTA→IOTA 매핑은 조회 전 고정 |
| 8 | NEM / XEM | XEM | XEMBTC | 후보 |
| 9 | Stellar / XLM | XLM | XLMBTC | 후보 |
| 10 | Dash / DASH | DASH | DASHBTC | 후보 |
| 11 | Monero / XMR | XMR | XMRBTC | 후보 |
| 12 | Neo / NEO | NEO | NEOBTC | 후보 |
| 13 | EOS / EOS | EOS | EOSBTC | 후보 |
| 14 | Bitcoin Gold / BTG | BTG | BTGBTC | 후보 |
| 15 | Qtum / QTUM | QTUM | QTUMBTC | 후보 |
| 16 | Nano / NANO | NANO | NANOBTC | 후보 |
| 17 | TRON / TRX | TRX | TRXBTC | 후보 |
| 18 | Ethereum Classic / ETC | ETC | ETCBTC | 후보 |
| 19 | Lisk / LSK | LSK | LSKBTC | 후보 |
| 20 | BitConnect / BCC | BCC | BCCBTC | identity unresolved; coverage 실패로 유지 |
| 21 | ICON / ICX | ICX | ICXBTC | 후보 |
| 22 | Verge / XVG | XVG | XVGBTC | 후보 |
| 23 | BitShares / BTS | BTS | BTSBTC | 후보 |
| 24 | OmiseGO / OMG | OMG | OMGBTC | 후보 |
| 25 | Zcash / ZEC | ZEC | ZECBTC | 후보 |
| 26 | Ardor / ARDR | ARDR | ARDRBTC | 후보 |
| 27 | Stratis / STRAT | STRAT | STRATBTC | 후보 |
| 28 | Populous / PPT | PPT | PPTBTC | 후보 |
| 29 | Tether / USDT | USDT | USDTBTC | 후보; 대체 quote 금지 |
| 30 | Waves / WAVES | WAVES | WAVESBTC | 후보 |

합격 분모는 BTC benchmark를 제외한 29개 고정 CMC 자산이다. `BCC`는 Binance symbol과 BitConnect 자산 identity가 공식 근거로 확인되기 전에는 무조건 실패이며, 확인되지 않은 ticker를 다른 자산으로 대체하지 않는다. `MIOTA→IOTA` 외 alias 변경은 금지한다. pair 표기는 Binance Spot의 결합 symbol이다.

## 측정 key 및 성공 기준

- Binance 공식 Spot monthly `1h` klines 경로만 허용한다. 각 고정 pair에 대해 2018-01~2018-12 및 2022-01~2022-12의 ZIP key와 같은 경로의 `<ZIP filename>.CHECKSUM` key 이름을 조사한다.
- ZIP filename 형식은 `<PAIR>-1h-<YYYY>-<MM>.zip`; sidecar는 `.zip.CHECKSUM`이다. 객체 월은 ZIP과 sidecar가 모두 명시적으로 확인된 경우에만 1개월로 센다.
- 소스 조회 전에 고정한 pass line: identity-confirmed 29개 자산 중 최소 25개가 2018년과 2022년 각각 12/12 ZIP+checksum key를 가져야 한다. BTC benchmark key는 별도 보고하며 후보 수에 포함하지 않는다. `BCC`가 unresolved인 동안에는 29개 중 하나의 실패로 남는다.
- `unverified`, 응답 오류, parsing 불확실성은 누락으로 단정하지 않고 `unverified`로 기록하며 통과 수에 넣지 않는다. 조회 뒤 threshold·분모·기간·pair를 변경하지 않는다.
- 객체 이름의 존재는 가격행·checksum 값·캔들 완전성/연속성·상장 가능 시점·상폐 처리·데이터 보관권·비용/체결 품질·전략 수익성을 입증하지 않는다.

## 안전 범위와 절차

- Binance 공식 공개 bucket의 XML `ListObjectsV2` 응답에서 `Key`, `Size`, `LastModified`, pagination token만 읽는다. prefix는 이 문서의 고정 30 pair, `1h`, 2018/2022 월별 경로로 제한한다. 기존 보고서가 exact-key 익명 HEAD fallback을 허용했으므로, XML 목록 기능이 실패할 때만 같은 30 pair의 24개월 ZIP 및 checksum key에 status/Content-Length HEAD를 사용한다.
- 객체 GET, ZIP/checksum 본문, 가격 행, Binance 거래 API, 인증·계정·키, mirror·제3자 source는 금지한다. `TRAIN_TRIALS.csv`를 읽거나 쓰지 않는다.
- 모든 새 연구 파일은 `/Users/user/CODE/Coin_Trade/` 안에만 둔다. 관련 셸 실행은 정확한 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data` 환경을 전달하고 저장소 내부 외 출력·캐시·임시 경로를 만들지 않는다. 폐기 경로는 어떤 방식으로도 확인하지 않는다.
- 이 조사는 데이터-source metadata screen 한 건이다. 합격해도 별도의 현물 전략 사전등록, 실제 파일 무결성·PIT·거래 가능성, 봉인 OOS, 비용/지연/무작위 귀무·다중검정·forward 검증 없이는 전략 또는 G 후보로 승격하지 않는다.

## 예상 기록

별도 결과 보고서에 각 pair별 2018/2022 ZIP 및 checksum 월 수, identity 상태, 조회 방법, HTTP/목록 오류, 고정 분모 대비 합격 수를 기록한다. 수집하지 않은 내용·확인하지 않은 권리는 명시적으로 미확인으로 둔다.

## 사전등록 보충 v1.1 — 공식 archive host ListObjectsV2 경로 대체 (2026-11-27, 조회 전)

- 앞선 endpoint 경로는 `PermanentRedirect` 후 bucket hostname TLS 인증서 이름 불일치로 막혔다. 인증서 검증을 우회하거나 새 endpoint host를 추측하지 않는다.
- 공식 `https://data.binance.vision/` archive host에서 S3 `ListObjectsV2` query를 시도하는 경로를 허용한다: `?list-type=2&prefix=<URL-encoded exact object-key prefix>`. 먼저 고정된 `XRPBTC` 2018 `1h` prefix 하나로 작동 여부를 확인한다. 응답이 XML key listing이면 이후 동일한 공식 host, 고정 29 pair, `1h`, 2018/2022만 대상으로 각 pair-year key prefix(`<PAIR>-1h-<YYYY>-`)를 조회할 수 있다.
- 허용하는 것은 XML `Key`, `Size`, `LastModified`, pagination token뿐이다. 이 prefix 아래의 ZIP/checksum key만 기록하며 객체 URL에 GET/HEAD를 보내지 않는다. 목록 API에서 NoSuchKey, AccessDenied, TLS 오류 또는 파싱 불확실성이 나오면 object 부재가 아니라 `unverified`로 기록하고 이 경로에서 멈춘다.
- 이 보충은 같은 Binance 공식 bucket의 key-name metadata 접근 방법만 추가한다. 고정 CMC cohort, pair, BTC benchmark 처리, 25/29 기준, 월 범위, 데이터 권리·연속성·전략 G 조건은 바꾸지 않는다.
