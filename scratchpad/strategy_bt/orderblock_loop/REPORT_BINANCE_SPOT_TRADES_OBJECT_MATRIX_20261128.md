# Binance Spot raw trades 고정 29개 월별 객체 메타데이터 결과

실행일: 2026-11-28 (Asia/Seoul)
판정: **실패 — 20/29, 기준 25/29 미달. 전략시험을 시작하지 않았다.**

## 사전등록 및 범위

- 사전등록: [PREREG_BINANCE_SPOT_TRADES_OBJECT_MATRIX_20261128.md](PREREG_BINANCE_SPOT_TRADES_OBJECT_MATRIX_20261128.md).
- 고정 분모는 CMC 2018 상위 30개에서 BTC benchmark를 제외한 29개다. 자산 이름·분모·기간을 바꾸지 않았다.
- Binance 공개 S3 객체 목록 metadata만 조회했다. 저장소에 등록된 regional Public Data endpoint와 사전등록 quote 우선순위만 썼다. 조회 대상은 2018년과 2022년 fixed pair의 월별 raw `trades` ZIP 및 checksum sidecar key다.
- ZIP/체결 본문, checksum 본문, 가격 또는 trade row는 내려받거나 읽지 않았다. 외부 API, 인증, 계정, 별도 데이터 파일 생성도 없었다.
- 기존의 네 자산 2018 raw-trade 재구성 범위는 이 고정 29개·양 연도 객체 목록과 다른 범위이므로 다시 조회하지 않았다.

## 결과

- 두 연도 모두 12개월 ZIP과 checksum key가 확인된 자산: **20/29**.
- BTC quote: **19개**. ETH quote: **XVG 1개**.
- 고정 identity가 확인됐으나 사전등록 quote 탐색 범위에서 양 연도 완전 목록이 충족되지 않은 자산: **8개** — BCH, XEM, BTG, NANO, ARDR, STRAT, PPT, USDT.
- BCC는 ticker 정체성이 고정되지 않아 조회 없이 실패 처리했다. 확인되지 않은 자산 수는 0이다.
- 따라서 기준 **25/29에 5개 미달**이며 `SOURCE_SCREEN_FAIL`이다.

이 결과는 공개 archive key와 checksum sidecar의 이름·월 개수만 센 source screen이다. 객체 내용의 무결성, 실제 캔들/체결 연속성, 권리, PIT, 최종 상폐 가치, 전략 수익성을 검증하지 않는다. `klines` 19/29, `aggTrades` 20/29, raw `trades` 20/29는 각각 별도 원천 판정이며 서로 더해 분모를 채우지 않았다.

## 다음 단계

같은 데이터의 세 가지 Binance Spot 형식은 각각 25/29 미달이고, 이미 수행된 Binance·Kraken timestamp 합산 screen도 [REPORT_SPOT_BINANCE_KRAKEN_MONTH_COVERAGE_20261128.md](REPORT_SPOT_BINANCE_KRAKEN_MONTH_COVERAGE_20261128.md)에서 22/29로 미달이다. 그러므로 이 경로에서 실험을 열지 않는다. 다음 조사는 미확인된 독립 공개 원천만 대상으로 하고, 고정 29개·양 연도·25/29 문턱과 사용권 요건을 그대로 유지한다.

## 검증 한계

공식 Binance Public Data 문서는 Spot archive의 월별 파일과 checksum 관행을 설명하며, Public Data 저장소는 해당 형식의 예시를 제공한다. 이 문서 확인은 실제 archive 내용·무결성·사용 허가를 대체하지 않는다: [Binance Public Data README](https://github.com/binance/binance-public-data/blob/master/README.md), [Binance Public Data issue #193](https://github.com/binance/binance-public-data/issues/193).
