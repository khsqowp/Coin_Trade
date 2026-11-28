# 사전등록 — CMC 2018 고정 코호트 Binance·Gate 현물 4h source gate

상태: **메타데이터 조회 전 고정**. 이 등록은 가격·전략 결과를 열지 않고, 기존 고정 코호트에 대해 서로 다른 거래소의 공개 현물 archive를 자산별 단일 venue로 결합할 때 source key 기준 25/29 문턱이 가능한지 판정한다. 기존 Binance USD-M perpetual 또는 Binance 단일-quote 사전등록을 수정·대체하지 않는다.

## 1. 가설과 기존 결과

- 가설: 기존 Binance Spot BASEBTC와 Gate Spot BTC-quote 월별 자료를 각 자산에 대해 한 거래소로 고정 배정하면, 2018년과 2022년 모두 12/12월 파일이 존재하는 자산이 고정 분모 29개 중 최소 25개에 도달할 수 있다.
- 고정 코호트·alias·분모는 `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`의 CMC 2018 상위 30 snapshot을 그대로 따른다. BTC는 별도 benchmark이고 분모에서 제외한다. BCC identity 미확정은 실패 유지, MIOTA→IOTA만 허용된 alias이며, USDT는 기존 고정 pair USDTBTC로 평가한다.
- 기초 증거는 기존 Binance BASEBTC 보고서의 11개 완전 pair, 4개 월간 404, 13개 미조회 pair와 Gate BTC-quote 4h metadata matrix다. 이 등록은 이 기존 관측을 재요청하지 않는다.
- 이 결합은 별도 현물 lane이다. R44 등 Binance USD-M perpetual 결과에 Gate/Binance Spot 자료를 소급 대체하거나 합치지 않는다.

## 2. 고정 데이터 경로 및 매핑 규칙

- Gate 경로는 공식 Spot BTC-quote `candlesticks_4h` 월별 archive다. 기존 Gate CMC2018 matrix에서 같은 pair가 2018년 및 2022년 각 12/12로 확인된 경우만 Gate source-complete로 센다.
- Binance 경로는 공식 Spot BTC-quote 1h monthly kline ZIP과 동일 경로 `.zip.CHECKSUM` sidecar다. 기존 Binance 1h HEAD 보고서의 완전 확인 pair·404 결과는 그대로 재사용한다.
- 한 자산의 venue는 같은 자산의 2018년과 2022년 두 해 모두에서 완전한 venue 하나로 고정한다. 우선순위는 **Gate complete → Binance complete**다. 월별로 거래소를 바꾸거나 두 venue의 가격행을 이어 붙이지 않는다.
- Gate 4h 봉과 Binance 1h 입력은 source availability만 비교한다. Binance 1h 봉은 전략 단계에서만 UTC 4시간 경계로 집계할 수 있으며, 네 개의 완전한 1h 봉이 없으면 해당 4h 봉을 만들지 않는다. 이 등록에서는 집계·가격행 열람을 하지 않는다.
- Gate에서 두 해 모두 complete가 아닌 자산 중 Binance 미조회·미실패 후보는 다음 7개로 고정한다: `XVGBTC`, `ARDRBTC`, `ICXBTC`, `STRATBTC`, `PPTBTC`, `TRXBTC`, `USDTBTC`. 기존 보고서에서 확인된 404 pair `BCHBTC`, `XEMBTC`, `BTGBTC`, `NANOBTC`는 다시 요청하지 않는다. 이미 full 확인된 pair도 다시 요청하지 않는다.

## 3. 한 번의 metadata-only 측정과 판정

- Binance의 고정 7개 pair 각각에 대해 2018-01~2018-12 및 2022-01~2022-12의 1h ZIP과 `.zip.CHECKSUM` HTTP HEAD metadata만 확인한다. 본문 GET·파일 다운로드는 금지한다. Gate pair-month key는 기존 사전등록 결과를 재사용하고 다시 요청하지 않는다.
- ZIP과 checksum sidecar가 두 해 각각 12/12로 확인된 경우만 Binance source-complete로 센다. HTTP 404면 해당 pair를 그 venue에서 fail로 확정하고 나머지 월 요청을 중단한다. DNS·timeout·기타 오류는 `unverified`이며 통과 수에 넣지 않는다. 요청은 재시도하지 않는다.
- 고정 7개 중 Binance-complete pair 수를 `B_new`, 기존 Gate-complete 자산 수와 Binance-complete 고유 자산을 중복 제거한 결합 수를 `N_union`으로 보고한다. Gate의 기존 검증 완전 pair 18개와 Binance의 기존 검증 완전 pair 중 신규 자산 1개(XLM)로 시작하는 기준 수는 `19/29`다. 조회 후 다른 key나 source를 추가해 분모를 바꾸지 않는다.
- **PASS:** `N_union >= 25`이고 각 포함 자산의 2018/2022 데이터가 각각 한 venue에서 12/12월 모두 확인됨.
- **FAIL:** `N_union < 25` 또는 필요한 결과가 unverified라 완전성을 증명할 수 없음. 파일명만으로 가격행 무결성·연속성·PIT·법적 장기 보관권·전략 수익성을 통과했다고 말하지 않는다.
- 7개 중 2개가 Binance에서 확정 실패하면 남은 최대 가능 수가 25 미만인지 먼저 계산하고, 25 도달이 불가능한 경우 fail-fast로 이후 요청을 중단한다.

## 4. 경계·권리·후속 게이트

- Binance Vision 공식 Terms는 개인 비상업·비생산 역사 백테스트를 허용하는 사용 범위를 둔다. Gate 공식 역사자료 안내는 정량 전략의 backtest 데이터로 역사자료 다운로드를 제공한다고 설명한다. Gate 자료의 장기 로컬 보관 권리는 이 문서의 source gate PASS만으로 확정하지 않으며 별도 항목으로 남긴다. [Binance Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md), [Gate 역사자료 backtest 안내](https://www.gate.com/help/annlist/others/21688/Gate.io-Makes-all-Historical-Data-Downloads-Available-Transactions-Depth-Contract-Snapshots-for-Quantitative-Backtesting)
- 이 screen은 2017+ 장기 학습 입력, 2026-06-01 이후 TEST, 독립 untouched universe, OHLC·가격행 연속성, listing/delisting·PIT, 체결비용, benchmark, OOS, 통계적 다중검정 또는 forward를 판정하지 않는다.
- PASS가 나와도 즉시 가격자료를 열지 않는다. 먼저 Gate 저장·반복 연구 권리와 선택 자산들의 전체 기간 coverage를 확인하고, 그 다음 R14와 다른 **4h-only spot orderblock** 전략을 별도 고정 사전등록한다. 별도 사전등록·코드·비용·표본·통계·benchmark 및 전체 G 게이트가 없는 결과는 후보가 아니다.
- 이 조회에 한해 허용되는 외부 요청은 7개 고정 pair의 unauthenticated HEAD metadata뿐이다. 계정, API key, API endpoint, authenticated request, 외부 연락, 가격 다운로드, 장부 행 접근·기록, 백테스트, 실행 테스트는 이 등록의 범위가 아니다.
