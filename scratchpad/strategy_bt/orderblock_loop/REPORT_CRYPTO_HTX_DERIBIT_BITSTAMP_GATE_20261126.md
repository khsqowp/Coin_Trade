# HTX·Deribit·Bitstamp 공식 과거자료 게이트

기준일: 2026-11-26
범위: 공식 거래소 API·데이터 문서·상품 공지·약관만 검토. 파일 다운로드, API 호출, 계정/키 생성, 가격 행 및 장부 열람은 하지 않았다.

## 결론

이 세 곳 중 기존 고정 2018년 CMC top-30 파생 cohort와 2022년 동일 cohort, 개인 로컬 연구, 상폐·PIT 연속성을 함께 입증한 자료원은 없다. Deribit은 역사 체결·상품 자료를 2016년부터 공개하고 개인 연구 이용을 명시하지만, 2018년 8월 BTC perpetual 출시가 자료로 확인될 뿐 고정 30자산 파생 코호트가 입증되지 않았다. 현행 약관은 개인 사용을 허용하면서 자동/체계적 데이터 수집을 제한하므로 대량 history endpoint 사용 범위도 확정되지 않았다.

## Deribit

- 공식 역사 안내는 2016년 거래·상품 정보를 위한 전용 `history.deribit.com` public endpoints를 설명하고, 과거 상품 포함 조회에는 `include_old=true`, 호출당 최대 10,000건을 적는다. 문서는 용도로 통계·정량 분석·백테스트를 열거한다. [Deribit Institutional Setup Guide, historical data section](https://statics.deribit.com/files/DeribitInstitutionalSetupGuide.pdf)
- 현행 Deribit Exchange Membership Terms(2026-08-13 버전)는 시장자료와 파생자료를 개인 용도로만 사용할 수 있다고 하며, 개인 목적을 넘는 집계·처리·게시에는 사전 서면 승인을 요구한다. 같은 약관은 시스템에서 체계적/자동화 데이터 수집을 금지한다. 공식 historical endpoint가 존재하는 점과 bulk backtest 입력을 수집하려는 사용의 상호 적용 범위는 공개 문서만으로 해소되지 않는다. [현행 약관](https://support.deribit.com/hc/en-us/articles/25944532191645-Deribit-Exchange-Membership-Terms-Deribit-FZE)
- Deribit은 2018-08-14 BTC perpetual을 베타로 출시했고 당시 공지는 다른 코인의 perpetual은 이후 출시 예정이라고 설명한다. 따라서 2018년 고정 30자산 perpetual 코호트 자료로 인정할 근거가 없다. [Deribit Perpetual 출시 공지](https://insights.deribit.com/exchange-updates/introducing-the-deribit-perpetual/)
- 자료원은 강한 **BTC 단일 자산** 탐색 후보이지만 기존 30-symbol G 기준에는 부적격이다. cohort/상품 기준을 뒤늦게 BTC 하나로 바꾸지 않는다.

## HTX (Huobi)

- Huobi DM은 2018년 11월 파생상품 시장을 시작했으며, 공식 공지는 당시 DM 거래 시작을 적는다. [Huobi DM 출시](https://square.htx.com/huobi-derivative-market-launches-at-new-york-event/)
- Perpetual swap은 2020년 4월 BTC perpetual로 출시됐다. 2020년 7월 공식 자료는 perpetual 제품을 20개 token으로 확장했다고 기록한다. 따라서 2018 파생 cohort가 기존 USDT perpetual/continuous contract execution model과 일치한다고 볼 수 없다. [Perpetual 출시](https://square.htx.com/huobi-launches-perpetual-swaps-to-help-traders-exploit-market-volatility/), [2020 token 확장](https://square.htx.com/huobi-futures-will-add-defi-token-knc-after-listing-7-tokens-to-its-suite-of-perpetual-swaps/)
- 공식 API 문서는 캔들 자료를 제공하지만 고정 2018·2022 동일 30종목의 완전한 공개 archive, 과거 상폐 시장 보존, 로컬 연구용 보관권을 명시적으로 확인하지 못했다. API 문서만으로 full-history를 가정하지 않는다. [HTX DM API](https://huobiapi.github.io/docs/dm/v1/en/)

## Bitstamp

- 공식 API는 시작·끝 시각으로 spot OHLC 데이터를 질의할 수 있지만 요청당 최대 1,000건이며, 전체 상폐 market/PIT membership 또는 완전한 대량 historical archive를 보장한다고 확인되지 않았다. [Bitstamp API](https://www.bitstamp.net/api/)
- Bitstamp crypto perpetual은 2026년에 general launch됐으므로 2018/2022 파생자료 대안이 아니다. 현물 OHLC API에 대해서도 개인 로컬 장기 보관·전수 backtest 사용권은 공개한 해당 문서에서 확인되지 않았다. [Perpetual general launch](https://blog.bitstamp.net/post/bitstamp-by-robinhood-announces-general-launch-for-crypto-perpetual-futures-for-institutional-and-retail-investors/)

## 다음 단계 및 판정

1. 현재 30-asset fixed G를 유지하면 Deribit은 제외한다. 단일 BTC 전략 별도 연구를 하려면 기존 G 결과와 혼합하지 않고 새 목표/사전등록을 먼저 승인해야 하며, 자동 수집 제한이 해소되기 전에는 history endpoint를 호출하지 않는다.
2. HTX/Bitstamp는 공식 문서가 2018·2022 full fixed cohort, delisted/PIT completeness, 개인 bulk retention을 입증하지 못하므로 다운로드/API 단계로 넘어가지 않는다.
3. 2018 상품이 없거나 늦게 나온 시장의 2018 data gap을 다른 venue나 spot candle로 소급 채워 동일 거래소 성과처럼 취급하지 않는다.

Crypto orderblock G 후보는 0/2다. 이 검토는 전략 성과를 산출하지 않았다.
