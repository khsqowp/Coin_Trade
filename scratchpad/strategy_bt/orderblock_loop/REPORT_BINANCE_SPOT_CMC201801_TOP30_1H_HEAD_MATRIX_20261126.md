# Binance Spot CMC 2018 상위 30자산 1h key HEAD matrix — 2026-11-26

## 판정

정확한 Binance 월별 파일명으로 고정 코호트의 ZIP 및 `.CHECKSUM`에 익명 HEAD 1,392건을 보냈다. 2018년과 2022년 모두 12/12 월이 확인된 유효 pair는 BTCUSDT, ETHUSDT, LTCUSDT, NEOUSDT 4개뿐이다. 전체 30자산 데이터 게이트는 **불합격**이며 Spot 전략 후보로 승격하지 않는다.

## 사전등록·실행 범위

- 사전등록: `PREREG_BINANCE_SPOT_CMC201801_TOP30_1H_OBJECT_MATRIX_20261126.md` v1.1과 v1.2. 가설·코호트·quote·alias·분모·합격선은 probe 전에 고정했다.
- 2018-01-01 CMC snapshot의 고정 30자산을 순서·이름 그대로 사용했다. CMC `MIOTA`는 사전 고정된 Binance `IOTA`로 조사했다. `BCC`는 BitConnect와 Binance의 과거 BCC symbol 정체가 미확정이므로 객체가 있어도 유효 coverage로 승격하지 않는다. `USDT`는 고정 USDT quote로 자기 pair가 없어 조사 가능한 기호가 아니며 분모의 실패로 유지했다.
- 나머지 28개 ticker와 BCC의 기술적 pair key, 총 29개 `BASEUSDT` pair에 대해 2018년·2022년 각 12개월 1h klines ZIP 및 ZIP 옆 `.CHECKSUM`에 HEAD를 보냈다. 합계 29 × 24 × 2 = 1,392 요청이다.
- 수신한 것은 HTTP header metadata뿐이다: status, Content-Length, Last-Modified. ZIP 및 checksum response body는 읽지 않았고 파일은 만들지 않았다. 가격행, `TRAIN_TRIALS.csv`, OOS, 2026-06-01 이후 가격은 읽지 않았다.
- 결과 status는 HTTP 200 860건, 404 532건이며 timeout/기타 상태는 0건이다. 각 월 ZIP과 checksum sidecar status는 이 목록에서 일치했다. 월별 관측치 수는 ZIP+checksum 한 쌍을 1개월로 센다.

## 자산별 객체 수

각 연도 칸은 `ZIP + checksum`이 모두 HTTP 200인 월 수다. 범위는 0–12개월이다. 일부 월만 있다고 해서 전 기간 연속성이나 당시 거래 가능성을 입증하지는 않는다.

| 고정 CMC ticker | Binance pair | 2018 월 | 2018 관측 월 | 2022 월 | 2022 관측 월 | 해석 |
|---|---|---:|---|---:|---|---|
| BTC | BTCUSDT | 12/12 | 01–12 | 12/12 | 01–12 | pair key 완전 |
| XRP | XRPUSDT | 8/12 | 05–12 | 12/12 | 01–12 | 2018 01–04 없음 |
| ETH | ETHUSDT | 12/12 | 01–12 | 12/12 | 01–12 | pair key 완전 |
| BCH | BCHUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| ADA | ADAUSDT | 9/12 | 04–12 | 12/12 | 01–12 | 2018 01–03 없음 |
| LTC | LTCUSDT | 12/12 | 01–12 | 12/12 | 01–12 | pair key 완전 |
| MIOTA | IOTAUSDT | 8/12 | 05–12 | 12/12 | 01–12 | 2018 01–04 없음 |
| XEM | XEMUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| XLM | XLMUSDT | 8/12 | 05–12 | 12/12 | 01–12 | 2018 01–04 없음 |
| DASH | DASHUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| XMR | XMRUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| NEO | NEOUSDT | 12/12 | 01–12 | 12/12 | 01–12 | pair key 완전 |
| EOS | EOSUSDT | 8/12 | 05–12 | 12/12 | 01–12 | 2018 01–04 없음 |
| BTG | BTGUSDT | 0/12 | 없음 | 10/12 | 01–10 | 2018 없음, 2022 11–12 없음 |
| QTUM | QTUMUSDT | 10/12 | 03–12 | 12/12 | 01–12 | 2018 01–02 없음 |
| NANO | NANOUSDT | 0/12 | 없음 | 1/12 | 01 | 2018 없음, 2022 02–12 없음 |
| TRX | TRXUSDT | 7/12 | 06–12 | 12/12 | 01–12 | 2018 01–05 없음 |
| ETC | ETCUSDT | 7/12 | 06–12 | 12/12 | 01–12 | 2018 01–05 없음 |
| LSK | LSKUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| BCC | BCCUSDT | 11/12 | 01–11 | 0/12 | 없음 | technical keys only; asset identity unresolved |
| ICX | ICXUSDT | 7/12 | 06–12 | 12/12 | 01–12 | 2018 01–05 없음 |
| XVG | XVGUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| BTS | BTSUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| OMG | OMGUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| ZEC | ZECUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| ARDR | ARDRUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| STRAT | STRATUSDT | 0/12 | 없음 | 0/12 | 없음 | 두 연도 모두 없음 |
| PPT | PPTUSDT | 0/12 | 없음 | 0/12 | 없음 | 두 연도 모두 없음 |
| WAVES | WAVESUSDT | 0/12 | 없음 | 12/12 | 01–12 | 2018 없음 |
| USDT | USDTUSDT | not requested | 고정 quote에서 self-pair 없음 | not requested | 고정 quote에서 self-pair 없음 | denominator failure; 대체 pair 금지 |

## 집계와 제한

- 2018 관측은 29개 기술 pair 중 월 pair 131개다. 12/12 key가 있는 pair는 4/29다.
- 2022 관측은 29개 기술 pair 중 월 pair 299개다. 12/12 key가 있는 pair는 24/29다. BTG는 10/12, NANO는 1/12, BCC·STRAT·PPT는 0/12다.
- 두 연도의 12/12 key가 동시에 있는 4개 pair는 BTCUSDT, ETHUSDT, LTCUSDT, NEOUSDT다. 그래도 원래 30자산 분모의 4/30일 뿐이고, 연구 전에 정한 30/30 gate에 크게 미달한다. 4개로 코호트를 줄이거나 대체하지 않는다.
- 404는 해당 고정 URL에서 현재 객체를 찾지 못했다는 증거다. 이 결과만으로 해당 자산의 다른 거래소·quote 이력, 2018년 당시 상장일, 상폐 대가를 판정하지 않는다.
- HEAD key 및 sidecar의 존재는 checksum 값의 유효성, ZIP 내부 행 수, 캔들 연속성, 보정 내역, PIT 상장 상태, 거래비용·체결가능성, 전략 수익성을 입증하지 않는다. Spot은 USDⓈ-M perpetual과 다른 상품이므로 기존 UM 결과에 합치지 않는다.
- 별도 spot 전략 PREREG, 원자료 무결성 검사, 완전한 PIT/상폐 처리, 무작위·순환이동 benchmark, 다중검정 보정, 봉인 OOS 및 forward evidence가 없다. 이 표는 자료경로 선별만 끝낸다.

## 실행 기록·다음 조치

- 익명 HEAD만 사용했고 저장소 외부로 어떤 연구파일도 만들지 않았다. 네트워크 요청으로 로컬 `trading_data`에 파일이 생성되지 않았다.
- 공유 장부를 열거나 수정하지 않았다. `lsof`를 다시 조회했을 때 장부를 연 FD는 출력되지 않았으나, macOS sandbox가 `ps`/`pgrep` process-list access를 차단해 모든 runner 부재까지는 독립 확인할 수 없었다.
- 현물 30자산 2018/2022 source gate는 반려한다. 다음 진행은 기존 UM 연구의 등록된 실험 경로 또는 다른 공식 perpetual archive에 한정하며, 이 Spot 표본을 사후에 4자산 후보군으로 축소해 시험하지 않는다.
