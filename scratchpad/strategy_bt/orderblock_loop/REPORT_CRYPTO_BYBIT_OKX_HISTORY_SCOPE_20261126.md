# Bybit·OKX 공식 과거자료 범위 및 권리 게이트

기준일: 2026-11-26
목표: crypto orderblock 연구에 사용할 수 있는 추가 공식 자료원의 시점 범위, 이용 조건, 고정 2018/2022 코호트 적합성을 평가한다.
판정 범위: 문서·웹페이지 검토만. 데이터 파일 다운로드, API 호출, 가입, 가격 행 열람, 장부 접근은 하지 않았다.

## 결론

Bybit와 OKX는 공식 과거자료 경로를 제공하지만, 현재 확인된 설명으로는 고정된 2018년 전체 및 2022년 동일 코호트 요건을 충족하지 않는다. OKX는 개인의 전략 개발을 포함하는 명시적 개인 이용권을 게시했지만 공식 다운로드 페이지의 OHLC 기록은 2023년 7월부터다. Bybit는 CSV의 과거 OHLCV·체결 자료를 백테스트·연구용으로 제공한다고 밝히지만, 공식 페이지의 가시 콘텐츠에서 심볼별 시작일과 전체 coverage를 확인할 수 없었고, Bybit 자체 서비스 공개일은 2018-12-01이어서 2018년 전기간 데이터는 제공할 수 없다.

## Bybit

- 공식 데이터 페이지는 공개 OHLCV 및 체결 이력 CSV를 “backtesting, research, and quantitative model development” 용도로 안내하고 데이터 유형으로 order book snapshots, K-line, trades, funding rate를 제시한다. [Bybit API 문서의 Historical Market Data 안내](https://bybit-exchange.github.io/docs/), [Bybit 데이터 페이지](https://www.bybit.com/en/derivative-activity/history-data), [Bybit 안내문](https://www.bybit.com/en/learn/bybit-guide/how-to-create-and-set-up-a-bybit-api-key)
- 공개 거래 기록 문서는 과거 공개 체결자료를 웹에서 내려받을 수 있다고 설명한다. 다만 이 문서가 고정 30자산의 2018/2022 전기간 계약별 파일, mark price, funding, L2 완전성을 보장한다고 말하지 않는다. [공식 Recent Public Trades 문서](https://bybit-exchange.github.io/docs/v5/market/recent-trade)
- Bybit는 2018-12-01 플랫폼 공식 출시와 BTC perpetual 최초 상품을 자사 공개물에서 안내했다. 따라서 2018년 전체 데이터와 2018년 1~11월의 Bybit 체결은 구조적으로 불가능하다. 2018년 12월 이후 일부 구간이 존재하더라도 2018 약세장 전체 조건을 충족하지 못한다. [Bybit 공식 출시 공지](https://medium.com/bybit/a-cryptocurrency-trading-platform-built-for-fairness-and-transparency-2c9bc7f85549)
- 페이지의 백테스트·연구 목적 안내는 긍정적인 권리 단서다. 다만 전체 약관과 raw-data 재사용·장기 보관 조건의 상호작용, 심볼별 역사 범위는 이 검토에서 확정하지 않았다. 따라서 대량 다운로드를 승인한 것으로 해석하지 않는다.

## OKX

- 공식 다운로드 포털은 체결 이력 2021-09 이후, OHLC 2023-07 이후, perpetual funding 2022-03 이후, L2 2023-03 이후라고 표시한다. 따라서 2018 약세장 데이터가 없으며 현 설명상 2022 funding 및 OHLC도 전기간을 보장하지 않는다. [OKX Historical Market Data](https://www.okx.com/historical-data)
- OKX 과거자료 이용조건은 이용권을 제한적·철회 가능·비독점·무상으로 부여하며, 개인 이용에는 “자신의 트레이딩 전략 개발”을 위한 점유·보유·사용이 포함된다고 명시한다. 재배포·재허가를 제외한 사적 연구 권리는 명시적으로 더 분명하다. 다만 자료의 정확성·완전성을 보증하지 않고, 이용권 철회/만료 시 사본을 삭제하라고 정한다. [OKX 과거자료 이용조건](https://www.okx.com/en-sg/help/historicaldata-terms-and-conditions)

## 판정과 다음 단계

1. Bybit/OKX 자료는 향후 2022 이후 또는 venue-specific 보조 분석의 조건부 후보로만 기록한다. 기존 사전등록의 venue, 2018/2022 동일 고정 코호트, 2017+ 검증 범위를 소급 변경하지 않는다.
2. 데이터를 받기 전에 각 상품별로 계약 launch/delist, 정확한 시작·종료 시각, funding/mark/체결/L2 완전성, gap 처리, 재사용/보관 약관을 공식 자료로 확정한다.
3. 위 검토가 통과하더라도 새 가설·입력 fingerprint·coverage 기준을 사전등록하고, 저장 경계·장부 writer 부재를 확인한 후에만 실험을 검토한다.

현재 crypto orderblock G 후보는 0/2다. 이 검토는 새로운 후보 전략이나 수익 증거를 만들지 않았다.
